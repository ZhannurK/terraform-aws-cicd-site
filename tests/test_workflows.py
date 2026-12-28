"""Security rules for the workflows, checked before GitHub ever runs them."""

import re
from pathlib import Path

import pytest
import yaml

FOLDER = Path(__file__).resolve().parent.parent / ".github" / "workflows"
NAMES = ["checks.yml", "ci.yml", "deploy.yml", "destroy.yml"]


def text(name):
    return (FOLDER / name).read_text(encoding="utf-8")


def load(name):
    workflow = yaml.safe_load(text(name))
    workflow["on"] = workflow.pop(True)  # YAML 1.1 reads the key "on" as true
    return workflow


def uses_aws(job):
    return any("configure-aws-credentials" in s.get("uses", "") for s in job.get("steps", []))


@pytest.mark.parametrize("name", NAMES)
def test_actions_are_pinned_to_a_commit(name):
    uses = re.findall(r"uses:\s*(\S+)(.*)", text(name))
    assert uses
    for action, comment in uses:
        if action.startswith("./"):
            continue
        assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", action), action
        assert re.search(r"# v\d+\.\d+\.\d+", comment), f"{action} has no version comment"


@pytest.mark.parametrize("name", NAMES)
def test_no_stored_aws_keys(name):
    assert "AWS_ACCESS_KEY_ID" not in text(name)
    assert "AWS_SECRET_ACCESS_KEY" not in text(name)
    assert "secrets." not in text(name)


@pytest.mark.parametrize("name", NAMES)
def test_only_aws_jobs_can_request_an_oidc_token(name):
    workflow = load(name)
    assert workflow["permissions"] == {"contents": "read"}
    for job_name, job in workflow["jobs"].items():
        can_request = job.get("permissions", {}).get("id-token") == "write"
        assert can_request == uses_aws(job), job_name


@pytest.mark.parametrize("name", NAMES)
def test_untrusted_code_never_runs_with_privileges(name):
    assert "pull_request_target" not in load(name)["on"]


def test_plan_is_skipped_for_forks():
    condition = load("ci.yml")["jobs"]["plan"]["if"]
    assert "github.event.pull_request.head.repo.full_name == github.repository" in condition


@pytest.mark.parametrize(
    ("name", "job"), [("ci.yml", "plan"), ("deploy.yml", "plan"), ("deploy.yml", "deploy")]
)
def test_aws_jobs_wait_for_bootstrap(name, job):
    assert "vars.TF_STATE_BUCKET != ''" in load(name)["jobs"][job]["if"]


@pytest.mark.parametrize(("name", "job"), [("deploy.yml", "deploy"), ("destroy.yml", "destroy")])
def test_changes_to_aws_need_approval_and_never_overlap(name, job):
    workflow = load(name)
    environment = workflow["jobs"][job]["environment"]
    assert (environment if isinstance(environment, str) else environment["name"]) == "production"
    assert workflow["concurrency"] == {"group": "production", "cancel-in-progress": False}


def test_deploy_runs_only_after_checks_and_plan():
    jobs = load("deploy.yml")["jobs"]
    assert set(load("deploy.yml")["on"]) == {"push"}
    assert load("deploy.yml")["on"]["push"]["branches"] == ["main"]
    assert jobs["deploy"]["needs"] == ["checks", "plan"]


def test_destroy_is_manual_and_needs_the_word():
    workflow = load("destroy.yml")
    assert set(workflow["on"]) == {"workflow_dispatch"}
    assert workflow["jobs"]["destroy"]["if"] == "inputs.confirm == 'destroy'"
