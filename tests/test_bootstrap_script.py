"""Run scripts/bootstrap.sh against stub terraform, aws and curl commands."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# Plain "bash" on Windows may be the WSL launcher, which cannot see the stubs.
BASH = "C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else shutil.which("bash")

pytestmark = pytest.mark.skipif(not BASH or not Path(BASH).exists(), reason="needs bash")

STUBS = {
    "terraform": """#!/usr/bin/env bash
echo "terraform $* profile=$AWS_PROFILE create=${TF_VAR_create_oidc_provider:-} \
owner_id=${TF_VAR_github_owner_id:-} repo_id=${TF_VAR_github_repo_id:-}" >> "$STUB_LOG"
case "$*" in
  *"state list"*) echo "${STUB_STATE:-}" ;;
  *"output -raw"*) echo "value-of-${*: -1}" ;;
esac
""",
    "aws": """#!/usr/bin/env bash
case "$*" in
  *get-caller-identity*) [ -z "${STUB_BAD_KEYS:-}" ] || exit 255; echo "arn:aws:iam::000000000000:user/me" ;;
  *list-open-id-connect-providers*) echo "${STUB_PROVIDERS:-}" ;;
esac
""",
    "curl": """#!/usr/bin/env bash
[ -z "${STUB_NO_REPO:-}" ] || exit 22
echo '{"id": 456789, "owner": {"id": 123456}}'
""",
}
# Git Bash puts its own folders first in PATH, so the stubs are added from inside.
LAUNCHER = 'cd "$STUB_DIR" && PATH="$PWD:$PATH" && cd "$OLDPWD" && exec bash scripts/bootstrap.sh "$@"'
PROVIDER = "arn:aws:iam::000000000000:oidc-provider/token.actions.githubusercontent.com"


@pytest.fixture
def run(tmp_path):
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, body in STUBS.items():
        path = stubs / name
        path.write_text(body, encoding="utf-8", newline="\n")
        path.chmod(0o755)
    log = tmp_path / "calls.log"
    log.touch()

    def _run(*args, answers="me@example.com\nyes\n", **env):
        full_env = {
            **os.environ,
            "STUB_DIR": stubs.as_posix(),
            "STUB_LOG": log.as_posix(),
            **env,
        }
        full_env.pop("AWS_PROFILE", None)
        result = subprocess.run(
            [BASH, "-c", LAUNCHER, "bootstrap", *args],
            cwd=ROOT,
            env=full_env,
            input=answers.encode(),
            capture_output=True,
            timeout=60,
        )
        result.log = log.read_text(encoding="utf-8")
        result.text = (result.stdout + result.stderr).decode(errors="replace")
        return result

    return _run


def plan_call(result):
    return next(line for line in result.log.splitlines() if " plan " in line)


def test_usage_without_arguments(run):
    result = run()
    assert result.returncode == 2
    assert "Usage" in result.text


def test_applies_and_prints_github_variables(run):
    result = run("octo-org", "octo-repo")
    assert result.returncode == 0, result.text
    assert " apply " in result.log
    assert "owner_id=123456 repo_id=456789" in plan_call(result)
    assert "profile=default" in plan_call(result)
    for line in (
        "TF_STATE_BUCKET=value-of-state_bucket",
        "AWS_PLAN_ROLE_ARN=value-of-plan_role_arn",
        "AWS_DEPLOY_ROLE_ARN=value-of-deploy_role_arn",
    ):
        assert line in result.text


@pytest.mark.parametrize("answer", ["no", "", "y"])
def test_anything_but_yes_cancels(run, answer):
    result = run("octo-org", "octo-repo", answers=f"me@example.com\n{answer}\n")
    assert result.returncode == 1
    assert "Cancelled" in result.text
    assert " apply " not in result.log


def test_creates_the_provider_when_the_account_has_none(run):
    assert "create=true" in plan_call(run("octo-org", "octo-repo"))


def test_reuses_a_provider_someone_else_created(run):
    result = run("octo-org", "octo-repo", STUB_PROVIDERS=PROVIDER)
    assert "create=false" in plan_call(result)


def test_second_run_keeps_the_provider_this_stack_created(run):
    result = run(
        "octo-org",
        "octo-repo",
        STUB_PROVIDERS=PROVIDER,
        STUB_STATE="aws_iam_openid_connect_provider.github[0]",
    )
    assert "create=true" in plan_call(result)


def test_invalid_aws_keys_stop_before_terraform(run):
    result = run("octo-org", "octo-repo", STUB_BAD_KEYS="1")
    assert result.returncode == 1
    assert "aws configure" in result.text
    assert result.log == ""


def test_unknown_repository_stops_before_terraform(run):
    result = run("octo-org", "octo-repo", STUB_NO_REPO="1")
    assert result.returncode == 1
    assert "octo-org/octo-repo" in result.text
    assert result.log == ""
