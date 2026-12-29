# Static site on AWS, delivered by Terraform and GitHub Actions

A CV site where every AWS resource is code and every release goes through a pipeline.
It solves a common problem: sites uploaded by hand, from public buckets, with long-lived AWS keys in CI.

[![Deploy](https://github.com/ZhannurK/terraform-aws-cicd-site/actions/workflows/deploy.yml/badge.svg?branch=main)](https://github.com/ZhannurK/terraform-aws-cicd-site/actions/workflows/deploy.yml)

**Live site:** <https://d9bddom4xz3ns.cloudfront.net>

**See it work:** [a pull request with its Terraform plan](https://github.com/ZhannurK/terraform-aws-cicd-site/pull/1) and [the release it led to](https://github.com/ZhannurK/terraform-aws-cicd-site/actions/runs/52637498915)

## How it works

A laptop creates the foundation once. After that only GitHub Actions changes AWS,
and visitors reach only CloudFront.

```mermaid
flowchart LR
  L[Laptop<br>bootstrap.sh, once]
  V((Visitor))
  subgraph GitHub
    R[Repository] --> A[GitHub Actions] --> E{production<br>approval}
  end
  subgraph AWS
    subgraph B[infra/bootstrap]
      O[OIDC provider<br>and two IAM roles]
      ST[(Terraform state)]
      BU[Budget alerts]
    end
    subgraph S[infra/site]
      CF[CloudFront] -->|signed requests| S3[(Private S3 bucket)]
    end
  end
  L --> B
  A -->|short-lived credentials| O
  A -->|reads| ST
  E -->|deploys| S
  V -->|HTTPS| CF
```

### Pipelines

`deploy.yml` and `destroy.yml` share a concurrency group, so only one of them can change AWS at a time.
Orange steps change AWS.

```mermaid
flowchart TB
  subgraph destroy[destroy.yml]
    direction TB
    x1([Manual run,<br>type destroy]) --> x2{Approval} --> x3[terraform destroy<br>infra/site only]
  end
  subgraph deploy[deploy.yml]
    direction TB
    d1([Push to main]) --> d2[Checks] & d3[terraform plan]
    d2 & d3 --> d4{Approval} --> d5[terraform apply] --> d6[deploy.py<br>upload, clear the cache] --> d7[smoke_test.py]
  end
  subgraph ci[ci.yml]
    direction TB
    c1([Pull request]) --> c2[Checks] --> c3[terraform plan] --> c4[Plan as a comment]
  end
  classDef write fill:#f0997b,stroke:#993c1d,color:#4a1b0c
  class d5,d6,x3 write
```

A real release, from the merge to the live site:

[![Release graph on GitHub: checks and plan passed, then deploy](docs/pipeline.png)](https://github.com/ZhannurK/terraform-aws-cicd-site/actions/runs/52637498915)

### Access

GitHub stores no AWS keys. IAM reads the `sub` claim of the job's token and decides which role it may take.

```mermaid
flowchart LR
  j1[Plan job<br>pull request or main] --> r1[Role: plan] -->|read| t1[State and<br>resource settings]
  j2[Deploy or destroy job<br>production environment] --> r2[Role: deploy] -->|read and write| t2[State, S3, CloudFront]
  cf[CloudFront<br>this distribution only] --> oac[Origin Access Control] -->|read| t3[Site files in S3]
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
