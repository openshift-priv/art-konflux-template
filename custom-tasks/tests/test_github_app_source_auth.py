"""Exercise the embedded task code without using real app credentials."""

import base64
import contextlib
import io
import json
import os
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock
from urllib import error

import yaml

TASK = yaml.safe_load(
    (Path(__file__).parents[1] / "github-app-source-auth.yaml").read_text()
)
CODE = TASK["spec"]["steps"][0]["script"].split("\n", 1)[1]


def load_module():
    module = types.ModuleType("github_app_source_auth")
    exec(compile(CODE, "<github-app-source-auth>", "exec"), module.__dict__)
    return module


class SourceAuthTests(unittest.TestCase):
    def setUp(self):
        self.auth = load_module()

    def test_jwt_signature_and_lifetime(self):
        with tempfile.TemporaryDirectory() as directory:
            key = Path(directory) / "key.pem"
            public = Path(directory) / "public.pem"
            subprocess.run(
                [
                    "openssl",
                    "genpkey",
                    "-algorithm",
                    "RSA",
                    "-pkeyopt",
                    "rsa_keygen_bits:2048",
                    "-out",
                    str(key),
                ],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["openssl", "pkey", "-in", str(key), "-pubout", "-out", str(public)],
                check=True,
                capture_output=True,
            )
            with mock.patch.object(self.auth.time, "time", return_value=1000):
                token = self.auth.sign_jwt("1234", key)
            header, payload, signature = token.split(".")
            claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
            self.assertEqual(claims, {"iat": 940, "exp": 1540, "iss": "1234"})
            sig = Path(directory) / "signature"
            sig.write_bytes(base64.urlsafe_b64decode(signature + "=="))
            checked = subprocess.run(
                [
                    "openssl",
                    "dgst",
                    "-sha256",
                    "-verify",
                    str(public),
                    "-signature",
                    str(sig),
                ],
                input=(header + "." + payload).encode(),
                capture_output=True,
            )
            self.assertEqual(checked.returncode, 0)

    def test_secret_is_immutable_owned_and_not_a_task_result(self):
        secret = self.auth.secret_manifest(
            "openshift-priv/oc", "FAKE_INSTALLATION_TOKEN", "", "task-run", "task-uid"
        )
        self.assertTrue(secret["immutable"])
        self.assertEqual(secret["metadata"]["generateName"], "github-app-source-auth-")
        self.assertEqual(secret["metadata"]["ownerReferences"][0]["uid"], "task-uid")
        credentials = base64.b64decode(secret["data"][".git-credentials"]).decode()
        self.assertEqual(
            credentials,
            "https://x-access-token:FAKE_INSTALLATION_TOKEN@github.com/openshift-priv/oc\n",
        )
        self.assertEqual(
            [result["name"] for result in TASK["spec"]["results"]], ["secret-name"]
        )

    def test_inputs_cannot_inject_paths_or_script_code(self):
        for repository in (
            "https://github.com/org/repo",
            "../org/repo",
            "org/repo?token=value",
            "org/repo\nsecret",
            "org/repo;echo",
        ):
            with (
                self.subTest(repository=repository),
                self.assertRaises(self.auth.AuthError),
            ):
                self.auth.validate_inputs(repository, "")
        with self.assertRaises(self.auth.AuthError):
            self.auth.validate_inputs("org/repo", "../secret")

    def test_http_errors_never_include_response_or_bearer(self):
        for status in (302, 401, 403, 409, 500):
            opener = mock.Mock()
            opener.open.side_effect = error.HTTPError(
                "https://api.github.com",
                status,
                "FAKE_PRIVATE_KEY",
                {},
                io.BytesIO(b"FAKE_INSTALLATION_TOKEN"),
            )
            output = io.StringIO()

            def fail_request():
                return self.auth.post_json(
                    opener,
                    "https://api.github.com/test",
                    "FAKE_JWT",
                    {},
                    "GitHub request",
                )

            with (
                mock.patch.object(self.auth, "main", side_effect=fail_request),
                contextlib.redirect_stderr(output),
            ):
                self.assertEqual(self.auth.entrypoint(), 1)
            self.assertIn(str(status), output.getvalue())
            for sensitive in (
                "FAKE_PRIVATE_KEY",
                "FAKE_INSTALLATION_TOKEN",
                "FAKE_JWT",
            ):
                self.assertNotIn(sensitive, output.getvalue())
            self.assertEqual(opener.open.call_count, 1)

    def test_redirects_are_not_followed(self):
        self.assertIsNone(
            self.auth.NoRedirect().redirect_request(
                None, None, 302, "", {}, "https://example.com"
            )
        )

    def test_signer_output_never_reaches_logs(self):
        completed = subprocess.CompletedProcess(
            [], 1, b"FAKE_PRIVATE_KEY", b"FAKE_INSTALLATION_TOKEN"
        )
        output = io.StringIO()

        def fail_signing():
            return self.auth.sign_jwt("1234", Path("/private-key.pem"))

        with (
            mock.patch.object(self.auth.subprocess, "run", return_value=completed),
            mock.patch.object(self.auth, "main", side_effect=fail_signing),
            contextlib.redirect_stderr(output),
        ):
            self.assertEqual(self.auth.entrypoint(), 1)
        self.assertNotIn("FAKE_PRIVATE_KEY", output.getvalue())
        self.assertNotIn("FAKE_INSTALLATION_TOKEN", output.getvalue())

    def test_unexpected_exception_does_not_dump_traceback_or_credentials(self):
        output = io.StringIO()
        with (
            mock.patch.object(self.auth, "main", side_effect=RuntimeError("FAKE_JWT")),
            contextlib.redirect_stderr(output),
        ):
            self.assertEqual(self.auth.entrypoint(), 1)
        self.assertNotIn("FAKE_JWT", output.getvalue())
        self.assertNotIn("Traceback", output.getvalue())

    def test_success_scopes_token_creates_secret_and_returns_only_name(self):
        posted = []

        def post(opener, url, bearer, body, stage):
            posted.append((url, bearer, body))
            if len(posted) == 1:
                return {"token": "FAKE_INSTALLATION_TOKEN"}
            return {
                "metadata": {"name": "github-app-source-auth-abcde"},
                "data": {"ignored": "FAKE_INSTALLATION_TOKEN"},
            }

        def read(path, *args, **kwargs):
            return {
                "app-id": "1234",
                "installation-id": "5678",
                "token": "FAKE_KUBE_TOKEN",
            }[path.name]

        env = {
            "REPOSITORY": "openshift-priv/oc",
            "SECRET_NAME": "",
            "TASK_NAME": "task-run",
            "TASK_UID": "task-uid",
            "TASK_NAMESPACE": "ocp-art-tenant",
            "RESULT_PATH": "/result-name",
            "KUBERNETES_SERVICE_HOST": "10.0.0.1",
        }
        output = io.StringIO()
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(Path, "read_text", read),
            mock.patch.object(Path, "write_text") as write,
            mock.patch.object(self.auth, "sign_jwt", return_value="FAKE_JWT"),
            mock.patch.object(self.auth.ssl, "create_default_context"),
            mock.patch.object(self.auth, "post_json", side_effect=post),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(output),
        ):
            self.assertEqual(self.auth.entrypoint(), 0)
        self.assertEqual(
            posted[0][2], {"repositories": ["oc"], "permissions": {"contents": "read"}}
        )
        self.assertTrue(
            posted[1][0].endswith("/api/v1/namespaces/ocp-art-tenant/secrets")
        )
        self.assertEqual(
            posted[1][2]["metadata"]["ownerReferences"][0]["name"], "task-run"
        )
        write.assert_called_once_with("github-app-source-auth-abcde")
        for sensitive in ("FAKE_JWT", "FAKE_KUBE_TOKEN", "FAKE_INSTALLATION_TOKEN"):
            self.assertNotIn(sensitive, output.getvalue())


if __name__ == "__main__":
    unittest.main()
