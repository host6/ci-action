"""Exercise the setup script with real Git credential lookup and Go settings."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash")
GIT = shutil.which("git")


class VoedgerReadTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.config = self.directory / "gitconfig"
        self.github_env = self.directory / "github-env"
        self.env = os.environ.copy()
        for key in list(self.env):
            if key.startswith("GIT_CONFIG_") or key in (
                "GOPRIVATE", "GONOPROXY", "GONOSUMDB", "VOEDGER_GIT_TOKEN", "GOWORK"
            ):
                self.env.pop(key)
        self.env.update(
            GIT_CONFIG_GLOBAL=self.config.as_posix(),
            GIT_CONFIG_NOSYSTEM="1",
            GIT_TERMINAL_PROMPT="0",
            GCM_INTERACTIVE="never",
            GOENV="off",
            GOWORK="off",
            GOTOOLCHAIN="local",
            GITHUB_ENV=self.github_env.as_posix(),
        )

    def run_command(self, command, *, env=None, input=None, check=True):
        return subprocess.run(
            command, cwd=self.directory, env=env or self.env, input=input,
            text=True, capture_output=True, check=check,
        )

    def configure(self):
        return self.run_command([BASH, (ROOT / "scripts/setup-voedger-read.sh").as_posix()])

    def credentials(self, repository, token=None):
        env = self.env.copy()
        if token is not None:
            env["VOEDGER_GIT_TOKEN"] = token
        return self.run_command(
            [GIT, "credential", "fill"], env=env,
            input=f"url=https://github.com/{repository}\n\n", check=False,
        )

    def test_exact_repository_urls_use_the_step_token(self):
        self.configure()
        for repository in ("voedger/voedger", "voedger/voedger.git"):
            with self.subTest(repository=repository):
                actual = self.credentials(repository, "test-installation-token")
                self.assertEqual(0, actual.returncode, actual.stderr)
                self.assertIn("username=x-access-token", actual.stdout)
                self.assertIn("password=test-installation-token", actual.stdout)
        self.assertNotIn("test-installation-token", self.config.read_text())
        self.assertNotIn("test-installation-token", self.github_env.read_text())

    def test_token_replacement_does_not_require_reconfiguration(self):
        self.configure()
        for token in ("first-token", "replacement-token"):
            with self.subTest(token=token):
                actual = self.credentials("voedger/voedger.git", token)
                self.assertEqual(0, actual.returncode, actual.stderr)
                self.assertIn(f"password={token}", actual.stdout)

    def test_missing_token_does_not_fall_back_to_another_credential(self):
        self.run_command([
            GIT, "config", "--global", "credential.helper",
            '!f() { printf "username=other\\npassword=unrelated-token\\n"; }; f',
        ])
        self.configure()
        for token in (None, ""):
            with self.subTest(token=token):
                actual = self.credentials("voedger/voedger", token)
                self.assertNotEqual(0, actual.returncode)
                self.assertNotIn("unrelated-token", actual.stdout)
        actual = self.credentials("untillpro/other")
        self.assertEqual(0, actual.returncode, actual.stderr)
        self.assertIn("password=unrelated-token", actual.stdout)

    def test_token_is_not_given_to_other_repositories(self):
        self.configure()
        for repository in ("untillpro/airs-bp3", "voedger/other", "voedger/voedger-other"):
            with self.subTest(repository=repository):
                actual = self.credentials(repository, "test-installation-token")
                self.assertNotEqual(0, actual.returncode)
                self.assertNotIn("test-installation-token", actual.stdout)

    def test_existing_private_patterns_and_explicit_overrides_are_preserved(self):
        self.env.update(
            GOPRIVATE="github.com/untillpro/*,github.com/heeus/*",
            GONOPROXY="internal.example/*",
            GONOSUMDB="checksums.example/*",
        )
        self.configure()
        actual = dict(line.split("=", 1) for line in self.github_env.read_text().splitlines())
        self.assertEqual(
            "github.com/untillpro/*,github.com/heeus/*,github.com/voedger/voedger",
            actual["GOPRIVATE"],
        )
        self.assertEqual("internal.example/*,github.com/voedger/voedger", actual["GONOPROXY"])
        self.assertEqual("checksums.example/*,github.com/voedger/voedger", actual["GONOSUMDB"])
        self.assertEqual("0", actual["GIT_TERMINAL_PROMPT"])

    def test_default_settings_are_inherited_by_go_without_duplicates(self):
        self.configure()
        settings = dict(line.split("=", 1) for line in self.github_env.read_text().splitlines())
        self.env.update(settings)
        for setting in ("GOPRIVATE", "GONOPROXY", "GONOSUMDB"):
            with self.subTest(setting=setting):
                actual = self.run_command(["go", "env", setting]).stdout.strip()
                self.assertEqual("github.com/untillpro/*,github.com/voedger/voedger", actual)
        self.github_env.write_text("")
        self.configure()
        actual = self.github_env.read_text()
        self.assertNotIn("github.com/voedger/voedger,github.com/voedger/voedger", actual)
        helpers = self.run_command([
            GIT, "config", "--global", "--get-all",
            "credential.https://github.com/voedger/voedger.helper",
        ]).stdout.splitlines()
        self.assertEqual(2, len(helpers))

    def test_ci_script_preserves_private_settings_and_runs_short_tests(self):
        self.env.update(
            GOPRIVATE="github.com/voedger/voedger,github.com/heeus/*",
            TOKEN="", SHORT_TEST="true", CODECOV_GO_RACE="false",
        )
        (self.directory / "go.mod").write_text("module example.com/auth-test\n\ngo 1.27\n")
        (self.directory / "auth_test.go").write_text('''package auth_test
import (
    "os"
    "testing"
)
func TestCIEnvironment(t *testing.T) {
    if !testing.Short() { t.Fatal("CI did not select short tests") }
    if os.Getenv("GOPRIVATE") != "github.com/voedger/voedger,github.com/heeus/*" {
        t.Fatal("CI overwrote the private module settings")
    }
}
''')
        actual = self.run_command([BASH, (ROOT / "scripts/ci_go.sh").as_posix()])
        self.assertIn("example.com/auth-test", actual.stdout)


if __name__ == "__main__":
    unittest.main()
