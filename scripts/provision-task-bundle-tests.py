#!/usr/bin/env python3
"""Provision matrix Components and link credential references without reading Secrets."""

import concurrent.futures
import json
import subprocess
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config/task-bundle-tests"


def oc(*args):
    return subprocess.check_output(["oc", *args, "--request-timeout=30s"], text=True)


def main():
    matrix = yaml.safe_load((CONFIG / "matrix.yaml").read_text())
    defaults = matrix["defaults"]
    namespace = defaults["namespace"]
    print(oc("apply", "-f", str(CONFIG / "cli-4.19.yaml")), end="")
    print(oc("apply", "-f", str(CONFIG / "matrix-components.yaml")), end="")
    # Read the ImageRepository's credential names, never the Secret objects.
    image_repo = json.loads(oc("get", "imagerepository", "art-konflux-template-images", "-n", namespace, "-o", "json"))
    credentials = image_repo["status"]["credentials"]
    push = credentials["push-secret"]
    pull = list(dict.fromkeys([credentials["pull-secret"], *defaults["pull-secrets"]]))
    # A pull-only credential for the output repository can override its push credential.
    # Keep that credential for Kubernetes image pulls, outside Tekton task credentials.
    patch = {
        "secrets": [
            {"name": credentials["pull-secret"], "$patch": "delete"},
            *[{"name": name} for name in [push, *defaults["pull-secrets"]]],
        ],
        "imagePullSecrets": [{"name": name} for name in pull],
    }

    def link(test):
        account = "build-pipeline-" + test["name"]
        for _ in range(60):
            result = subprocess.run(
                [
                    "oc",
                    "get",
                    "serviceaccount",
                    account,
                    "-n",
                    namespace,
                    "--ignore-not-found",
                    "-o",
                    "name",
                    "--request-timeout=30s",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            if result.stdout.strip():
                # Strategic merge preserves the controller's existing credential references.
                oc("patch", "serviceaccount", account, "-n", namespace, "--type=strategic", "-p", json.dumps(patch))
                return account
            time.sleep(2)
        raise RuntimeError(f"Build Service has not created {account}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for account in pool.map(link, [t for t in matrix["tests"] if t.get("enabled", False)]):
            print("Linked credential references:", account, flush=True)
    print("Provisioning complete. PR events start the native PaC builds.")


if __name__ == "__main__":
    main()
