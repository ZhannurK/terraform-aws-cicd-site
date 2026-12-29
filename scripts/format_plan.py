"""Turn `terraform plan` output into a pull request comment.

Usage:
    terraform show -no-color tfplan | python -m scripts.format_plan > comment.md
"""

import re
import sys

ACCOUNT_ID = re.compile(r"(?<!\d)\d{12}(?!\d)")
# Longer than any fence Terraform prints, so the plan cannot close the block.
FENCE = "````"
# GitHub rejects comments over 65536 characters.
COMMENT_LIMIT = 60_000


def redact(text: str) -> str:
    """Hide AWS account IDs: the repository and its comments are public."""
    return ACCOUNT_ID.sub("<account-id>", text)


def render_comment(plan_text: str, limit: int = COMMENT_LIMIT) -> str:
    plan = redact(plan_text).strip()
    header = f"### Terraform plan\n\n{FENCE}\n"
    footer = f"\n{FENCE}\n"
    room = limit - len(header) - len(footer)
    if len(plan) > room:
        # Keep the end: that is where the "Plan: N to add" line is.
        notice = "[truncated, see the workflow log for the full plan]\n"
        plan = notice + plan[len(plan) - (room - len(notice)) :]
    return header + plan + footer


def main() -> int:
    sys.stdout.write(render_comment(sys.stdin.read()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
