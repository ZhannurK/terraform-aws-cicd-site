"""Turn `terraform plan` output into a pull request comment.

Usage:
    terraform show -no-color tfplan | python -m scripts.format_plan --title dev > comment.md
"""

import argparse
import re
import sys

ACCOUNT_ID = re.compile(r"(?<!\d)\d{12}(?!\d)")
# Longer than any fence Terraform prints, so the plan cannot close the block.
FENCE = "````"
# GitHub rejects comments over 65536 characters, and one comment holds the plans
# of both environments.
COMMENT_LIMIT = 30_000


def redact(text: str) -> str:
    """Hide AWS account IDs: the repository and its comments are public."""
    return ACCOUNT_ID.sub("<account-id>", text)


def render_comment(plan_text: str, title: str = "", limit: int = COMMENT_LIMIT) -> str:
    plan = redact(plan_text).strip()
    heading = f"Terraform plan: {title}" if title else "Terraform plan"
    header = f"### {heading}\n\n{FENCE}\n"
    footer = f"\n{FENCE}\n"
    room = limit - len(header) - len(footer)
    if len(plan) > room:
        # Keep the end: that is where the "Plan: N to add" line is.
        notice = "[truncated, see the workflow log for the full plan]\n"
        plan = notice + plan[len(plan) - (room - len(notice)) :]
    return header + plan + footer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--title", default="", help="environment name for the heading")
    args = parser.parse_args(argv)
    sys.stdout.write(render_comment(sys.stdin.read(), title=args.title))
    return 0


if __name__ == "__main__":
    sys.exit(main())
