import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SCRIPT = TESTS.parent / "bin" / "validate-pipelines"
FAKE_CURL_DIR = TESTS / "bin"
GOCD_ACCESS_TOKEN = "gocd-token-value"
GOOGLE_OIDC_TOKEN = "oidc-token-value"
PREFLIGHT_URL = "https://deploy.getsentry.net/go/api/admin/config_repo_ops/preflight?pluginId=yaml.config.plugin&repoId=example__main"


class ValidatePipelinesTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.argv_file = self.root / "curl-argv"
        self.env = {
            "PATH": f"{FAKE_CURL_DIR}{os.pathsep}{os.environ['PATH']}",
            "GOCD_ACCESS_TOKEN": GOCD_ACCESS_TOKEN,
            "GOOGLE_OIDC_TOKEN": GOOGLE_OIDC_TOKEN,
            "FAKE_CURL_ARGV": str(self.argv_file),
            "FAKE_CURL_STDOUT": json.dumps({"valid": True, "errors": []}),
        }

    def write(self, relpath: str) -> None:
        path = self.workspace / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("format_version: 10\npipelines: {}\n")

    def run_action(self, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-uS", str(SCRIPT), "example__main"],
            cwd=self.workspace,
            env={**self.env, **env},
            capture_output=True,
            text=True,
        )

    def curl_argv(self) -> list[str]:
        return self.argv_file.read_text().split("\0")

    def test_valid_pipelines_send_one_level_of_gocd_yaml(self) -> None:
        self.write("gocd/generated-pipelines/b.yaml")
        self.write("gocd/generated-pipelines/a.yaml")
        self.write("gocd/pipelines/c.yaml")
        self.write("gocd/top-level.yaml")
        self.write("gocd/templates/nested/deep.yaml")
        self.write("gocd/pipelines/other.yml")

        proc = self.run_action()

        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        argv = self.curl_argv()
        self.assertEqual(
            argv[:9],
            [
                "-sSL",
                "--fail-with-body",
                PREFLIGHT_URL,
                "-H",
                "Accept: application/vnd.go.cd.v1+json",
                "-H",
                f"Authorization: bearer {GOCD_ACCESS_TOKEN}",
                "-H",
                f"Proxy-Authorization: Bearer {GOOGLE_OIDC_TOKEN}",
            ],
        )
        files = argv[9:]
        self.assertEqual(files[::2], ["-F"] * 3)
        self.assertEqual(
            sorted(files[1::2]),
            [
                "files[]=@gocd/generated-pipelines/a.yaml",
                "files[]=@gocd/generated-pipelines/b.yaml",
                "files[]=@gocd/pipelines/c.yaml",
            ],
        )

    def test_invalid_pipelines_print_errors(self) -> None:
        self.write("gocd/pipelines/a.yaml")

        proc = self.run_action(
            FAKE_CURL_STDOUT=json.dumps({"valid": False, "errors": ["bad stage"]})
        )

        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout, "['bad stage']\n")

    def test_curl_failure_returns_its_exit_code(self) -> None:
        self.write("gocd/pipelines/a.yaml")

        proc = self.run_action(
            FAKE_CURL_STDOUT='{"message": "forbidden"}',
            FAKE_CURL_STDERR="curl: (22) The requested URL returned error: 403",
            FAKE_CURL_EXIT="22",
        )

        self.assertEqual(proc.returncode, 22)
        self.assertIn(PREFLIGHT_URL, proc.stdout)
        self.assertIn("forbidden", proc.stdout)
        self.assertIn("error: 403", proc.stdout)

    def test_missing_inputs_fail_before_calling_gocd(self) -> None:
        self.write("gocd/pipelines/a.yaml")
        cases = {
            "GOCD_ACCESS_TOKEN": "GOCD_ACCESS_TOKEN not set.\n",
            "GOOGLE_OIDC_TOKEN": "GOOGLE_OIDC_TOKEN not set.\n",
        }
        for name, message in cases.items():
            with self.subTest(name):
                proc = self.run_action(**{name: ""})

                self.assertEqual(proc.returncode, 1)
                self.assertEqual(proc.stdout, message)
                self.assertFalse(self.argv_file.exists())

    def test_no_pipelines_fails(self) -> None:
        self.write("gocd/top-level.yaml")

        proc = self.run_action()

        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout, "No gocd pipelines found.\n")
        self.assertFalse(self.argv_file.exists())


if __name__ == "__main__":
    unittest.main()
