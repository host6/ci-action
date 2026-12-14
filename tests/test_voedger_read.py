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
                actual = self.credentials(repository, "test-personal-access-token")
                self.assertEqual(0, actual.returncode, actual.stderr)
                self.assertIn("username=x-access-token", actual.stdout)
                self.assertIn("password=test-personal-access-token", actual.stdout)
        self.assertNotIn("test-personal-access-token", self.config.read_text())
        self.assertNotIn("test-personal-access-token", self.github_env.read_text())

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
                actual = self.credentials(repository, "test-personal-access-token")
                self.assertNotEqual(0, actual.returncode)
                self.assertNotIn("test-personal-access-token", actual.stdout)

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

    def test_cherry_pick_keeps_release_credentials_out_of_voedger_reads(self):
        # Stub remote operations while keeping the script and Git configuration real.
        commands = self.directory / "commands"
        commands.mkdir()
        (commands / "git").write_text('''#!/usr/bin/env bash
set -Eeuo pipefail
case "$1" in
    config)
        if [ "$2" = --global ]; then exec "$REAL_GIT" "$@"; fi ;;
    clone)
        mkdir chp
        printf 'module example.com/cherry-pick-test\\n\\ngo 1.27\\n' > chp/go.mod ;;
    branch)
        if [ "$2" = --show-current ]; then echo rc; else echo origin/main; fi ;;
    show) echo '2026-01-01 00:00:00 +0000' ;;
    fetch|commit|push|cherry-pick|add) ;;
    *) echo "Unexpected Git command: $1" >&2; exit 1 ;;
esac
''', newline="\n")
        (commands / "go").write_text('''#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$GO_COMMANDS"
''', newline="\n")
        for path in commands.iterdir():
            path.chmod(0o755)

        for commit_list in ("", "abc123"):
            with self.subTest(commit_list=commit_list), tempfile.TemporaryDirectory(dir=self.directory) as directory:
                self.config.write_text("")
                self.configure()
                go_commands = Path(directory) / "go-commands"
                env = self.env.copy()
                env.update(
                    PATH=str(commands) + os.pathsep + env["PATH"],
                    REAL_GIT=Path(GIT).as_posix(), GO_COMMANDS=go_commands.as_posix(),
                    org="untillpro", repo="airs-bp3", branch="rc", commit_list=commit_list,
                    github_token="release-token", VOEDGER_GIT_TOKEN="voedger-read-token",
                )
                actual = subprocess.run(
                    [BASH, (ROOT / "scripts/cp.sh").as_posix()],
                    cwd=directory, env=env, text=True, capture_output=True,
                )
                self.assertEqual(0, actual.returncode, actual.stdout + actual.stderr)
                self.assertIn("mod tidy", go_commands.read_text())
                if commit_list:
                    self.assertIn("get github.com/voedger/voedger@rc", go_commands.read_text())

                actual = self.run_command([
                    GIT, "ls-remote", "--get-url", "https://github.com/voedger/voedger",
                ])
                self.assertEqual("https://github.com/voedger/voedger", actual.stdout.strip())
                actual = self.credentials("voedger/voedger", "voedger-read-token")
                self.assertEqual(0, actual.returncode, actual.stderr)
                self.assertIn("password=voedger-read-token", actual.stdout)
                actual = self.run_command([
                    GIT, "ls-remote", "--get-url", "https://github.com/untillpro/airs-bp3",
                ])
                self.assertEqual("https://release-token@github.com/untillpro/airs-bp3", actual.stdout.strip())


if __name__ == "__main__":
    unittest.main()
