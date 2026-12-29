import io

from scripts import format_plan
from scripts.format_plan import redact, render_comment


def test_redacts_account_ids():
    assert redact("arn:aws:iam::123456789012:role/x") == "arn:aws:iam::<account-id>:role/x"


def test_keeps_longer_and_shorter_numbers():
    text = "max_age = 31536000, hash 1234567890123"
    assert redact(text) == text


def test_short_plan_is_kept_whole():
    comment = render_comment("Plan: 1 to add, 0 to change, 0 to destroy.")
    assert "Plan: 1 to add" in comment
    assert "truncated" not in comment


def test_long_plan_is_truncated_and_keeps_the_summary():
    plan = "x" * 100_000 + "\nPlan: 1 to add, 0 to change, 0 to destroy."
    comment = render_comment(plan)
    assert len(comment) <= 60_000
    assert "truncated" in comment
    assert "Plan: 1 to add" in comment


def test_backticks_in_the_plan_do_not_end_the_code_block():
    comment = render_comment("before\n```\nafter")
    fence = "````"
    assert comment.count(fence) == 2
    assert comment.index(fence) < comment.index("after") < comment.rindex(fence)


def test_account_id_is_redacted_in_the_comment():
    assert "123456789012" not in render_comment("id = 123456789012")


def test_cli_reads_stdin_and_writes_stdout(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("No changes."))
    assert format_plan.main() == 0
    assert "No changes." in capsys.readouterr().out
