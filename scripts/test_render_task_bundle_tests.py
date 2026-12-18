"""Regression tests for selecting a prepared source revision."""

import runpy
import unittest
from pathlib import Path

import yaml


renderer = runpy.run_path(str(Path(__file__).with_name("render-task-bundle-tests.py")))


class SourceRevisionTest(unittest.TestCase):
    def setUp(self):
        matrix = yaml.safe_load((renderer["CONFIG"] / "matrix.yaml").read_text())
        self.defaults = matrix["defaults"]
        self.template = yaml.safe_load(renderer["TEMPLATE"].read_text())
        self.test = next(t for t in matrix["tests"] if t["name"] == "task-bundle-test-ptp-must-gather-4-14")
        self.source = self.test["source"]

    def revision(self):
        run = renderer["pipeline_run"](self.template, self.defaults, self.test)
        return next(p["value"] for p in run["spec"]["params"] if p["name"] == "revision")

    def test_default_follows_stream(self):
        self.source.pop("pin-verified-commit", None)
        self.assertEqual(self.revision(), self.source["revision"])

    def test_pinned_checkout_uses_verified_commit(self):
        self.source["pin-verified-commit"] = True
        self.assertEqual(self.revision(), self.source["verified-commit"])

    def test_pin_requires_full_sha(self):
        self.source["pin-verified-commit"] = True
        for value in ("", "deadbee", "z" * 40, None):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "verified commit"):
                self.source["verified-commit"] = value
                self.revision()

    def test_pin_requires_boolean(self):
        self.source["pin-verified-commit"] = "false"
        with self.assertRaisesRegex(ValueError, "boolean"):
            self.revision()
