#!/usr/bin/env bash
# One-time setup from a laptop: state bucket, GitHub access to AWS and a budget.
# Safe to run again. Nothing is created until you type "yes".
set -euo pipefail

if [ $# -ne 2 ]; then
  echo "Usage: scripts/bootstrap.sh GITHUB_OWNER GITHUB_REPO" >&2
  exit 2
fi

export TF_VAR_github_owner="$1"
export TF_VAR_github_repo="$2"
export AWS_PROFILE="${AWS_PROFILE:-default}"

cd "$(dirname "$0")/.."
stack="infra/bootstrap"
plan_file="tfplan-bootstrap"

fail() {
  echo "error: $*" >&2
  exit 1
}

for tool in terraform aws curl; do
  command -v "$tool" >/dev/null || fail "$tool is not installed"
done
python="$(command -v python3 || command -v python)" || fail "python is not installed"
# On Windows python3 can be a Microsoft Store placeholder that does not run.
"$python" -c "" 2>/dev/null || python="python"

echo "Checking AWS access (profile: $AWS_PROFILE)"
identity="$(aws sts get-caller-identity --query Arn --output text)" ||
  fail "AWS rejected the keys. Run: aws configure --profile $AWS_PROFILE"
echo "  $identity"

echo "Looking up the repository on GitHub"
repo_json="$(curl -fsS --max-time 30 "https://api.github.com/repos/$1/$2")" ||
  fail "cannot read $1/$2. Create it as a public repository first and check the network."
ids="$("$python" -c 'import json, sys; r = json.load(sys.stdin); print(r["owner"]["id"], r["id"])' <<<"$repo_json")"
# Windows Python ends lines with \r\n.
ids="${ids%$'\r'}"
export TF_VAR_github_owner_id="${ids% *}"
export TF_VAR_github_repo_id="${ids#* }"

terraform -chdir="$stack" init -input=false >/dev/null

# AWS allows one GitHub provider per account. Reuse a foreign one, but keep
# managing our own: switching it off on a second run would delete it.
# A reused provider is in the state too, as "data.aws_iam_...", hence the ^.
providers="$(aws iam list-open-id-connect-providers --query 'OpenIDConnectProviderList[].Arn' --output text)"
managed="$(terraform -chdir="$stack" state list 2>/dev/null |
  grep '^aws_iam_openid_connect_provider\.github' || true)"
export TF_VAR_create_oidc_provider=true
if [[ "$providers" == *token.actions.githubusercontent.com* && -z "$managed" ]]; then
  export TF_VAR_create_oidc_provider=false
  echo "Reusing the GitHub OIDC provider that is already in the account"
fi

read -r -p "Email for budget alerts: " TF_VAR_budget_email
export TF_VAR_budget_email

# The saved plan contains the email.
trap 'rm -f "$stack/$plan_file"' EXIT
terraform -chdir="$stack" plan -input=false -out="$plan_file"

read -r -p "Create these resources in AWS? Type yes to continue: " answer || true
if [ "$answer" != "yes" ]; then
  echo "Cancelled, nothing was changed."
  exit 1
fi
terraform -chdir="$stack" apply -input=false "$plan_file"

cat <<EOF

Add these as repository variables on GitHub
(Settings > Secrets and variables > Actions > Variables):

TF_STATE_BUCKET=$(terraform -chdir="$stack" output -raw state_bucket)
AWS_PLAN_ROLE_ARN=$(terraform -chdir="$stack" output -raw plan_role_arn)

Add this one as an environment variable, with its own value in each environment
(Settings > Environments > dev or production > Environment variables):

AWS_DEPLOY_ROLE_ARN
  dev:        $(terraform -chdir="$stack" output -raw dev_deploy_role_arn)
  production: $(terraform -chdir="$stack" output -raw prod_deploy_role_arn)

Keep $stack/terraform.tfstate: it is the only record of this stack and is not in git.
EOF
