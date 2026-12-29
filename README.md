# Static site on AWS, delivered by Terraform and GitHub Actions

A CV site where every AWS resource is code and every release goes through a pipeline.
It solves a common problem: sites uploaded by hand, from public buckets, with long-lived AWS keys in CI.

[[TODO: live URL and a screenshot of the pipeline]]

## How it works

```mermaid
flowchart LR
  subgraph GitHub
    PR[Pull request] --> C[Checks] --> P[terraform plan<br>as a comment]
    M[Merge to main] --> C2[Checks and plan] --> A{Approval} --> D[terraform apply<br>upload<br>smoke test]
  end
  subgraph AWS
    CF[CloudFront] -->|signed requests| S3[(Private S3 bucket)]
    ST[(Terraform state)]
  end
  P -. read-only role .-> ST
  D -. deploy role .-> CF
  D -. deploy role .-> S3
  V((Visitor)) -->|HTTPS| CF
```

## Decisions

| Decision | Why |
|---|---|
| GitHub OIDC instead of access keys | Credentials last for one job, so there is no key to leak |
| Two IAM roles | A pull request can read the setup but cannot change it. Only a job in the approved `production` environment can write |
| Private bucket with Origin Access Control | Files are reachable only through CloudFront, over HTTPS and with security headers |
| State in S3 with a lock file | Runs cannot overwrite each other, and no DynamoDB table is needed |
| Actions pinned to commit SHAs | A moved tag cannot change what runs in the pipeline |
| Budget in the bootstrap stack | The alert email never reaches public CI logs |

## Repository

| Path | Contents |
|---|---|
| `infra/bootstrap` | State bucket, OIDC provider, IAM roles, budget. Applied once from a laptop |
| `infra/site` | S3 bucket and CloudFront. Applied only by the pipeline |
| `scripts/deploy.py` | Makes the bucket match `site/`, then clears the CDN cache |
| `scripts/smoke_test.py` | Checks the live site: content, redirect, headers, 404, closed bucket |
| `scripts/format_plan.py` | Prepares the plan for a comment and hides AWS account IDs |
| `scripts/bootstrap.sh` | Guided first-time setup |

## Set it up

You need Terraform 1.17, AWS CLI v2, Python 3.13 and Bash (Git Bash on Windows).

1. Create a **public** GitHub repository and push `main`.
2. Run the setup. It shows a plan and waits for `yes` before it creates anything.

   ```bash
   scripts/bootstrap.sh YOUR_GITHUB_USER YOUR_REPOSITORY
   ```

3. Add the three printed values in **Settings > Secrets and variables > Actions > Variables**.
4. In **Settings > Environments**, create `production`, add yourself as a required reviewer
   and allow deployments only from `main`. Without this step releases are not held for approval.
5. Open a pull request, read the plan in the comment, merge it and approve the release.

The IAM roles expect the OIDC subject format that GitHub uses for repositories created after 15 July 2026.

## Run the checks locally

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: source .venv/Scripts/activate
pip install -r requirements-dev.txt
python -m pytest

terraform -chdir=infra/site init -backend=false
terraform -chdir=infra/site test
```

The tests use mocks, so they need no AWS account.

## Cost

There are no servers. S3 and CloudFront bill by storage and traffic, which for a personal page is close to zero.
The bootstrap stack sends an email when monthly spending passes 80% of 5 USD. It is an alert, not a hard limit.

## Remove it

1. Run the **Destroy** workflow and type `destroy`. This removes the site and CloudFront.
2. The state bucket is protected from deletion. To remove it too, delete the `prevent_destroy` block in
   `infra/bootstrap/main.tf`, empty the bucket and run `terraform -chdir=infra/bootstrap destroy`.
   If the account shares its GitHub OIDC provider with other projects, check that they no longer need it.

## Known limits

- The approved release runs its own `apply`, so a change made in AWS after the plan was shown is included.
- The free CloudFront address has a fixed minimum TLS version. A custom domain would allow a stricter one.
- The bootstrap state is a local file. Losing it means importing those resources by hand.

## License

[MIT](LICENSE)
