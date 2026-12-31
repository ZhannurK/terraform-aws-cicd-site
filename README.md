# Static site on AWS, delivered by Terraform and GitHub Actions

A CV site where every AWS resource is code and every release goes through a pipeline.
It solves a common problem: sites uploaded by hand, from public buckets, with long-lived AWS keys in CI.

[![Deploy](https://github.com/ZhannurK/terraform-aws-cicd-site/actions/workflows/deploy.yml/badge.svg?branch=main)](https://github.com/ZhannurK/terraform-aws-cicd-site/actions/workflows/deploy.yml)

**Live site:** <https://d9bddom4xz3ns.cloudfront.net>

**See it work:** [a pull request with its Terraform plan](https://github.com/ZhannurK/terraform-aws-cicd-site/pull/1) and [the release it led to](https://github.com/ZhannurK/terraform-aws-cicd-site/actions/runs/52637498915)

## How it works

A laptop creates the foundation once. After that only GitHub Actions changes AWS,
and visitors reach only CloudFront. The site runs in two environments, dev and prod, built from the same module.

```mermaid
flowchart LR
  L[Laptop<br>bootstrap.sh, once]
  V((Visitor))
  subgraph GitHub
    R[Repository] --> A[GitHub Actions] --> E{Approval<br>for prod}
  end
  subgraph AWS
    subgraph B[infra/bootstrap]
      O[OIDC provider<br>and three IAM roles]
      ST[(Terraform state)]
      BU[Budget alerts]
    end
    subgraph D[infra/envs/dev]
      CFD[CloudFront] -->|signed requests| S3D[(Private S3 bucket)]
    end
    subgraph S[infra/envs/prod]
      CF[CloudFront] -->|signed requests| S3[(Private S3 bucket)]
    end
  end
  L --> B
  A -->|short-lived credentials| O
  A -->|reads| ST
  A -->|deploys first| D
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
    x1([Manual run,<br>choose dev or prod]) --> x2{Approval<br>for prod} --> x3[terraform destroy<br>one environment]
  end
  subgraph deploy[deploy.yml]
    direction TB
    d1([Push to main]) --> d2[Checks] & d3[terraform plan<br>for prod]
    d2 --> d4[Release to dev] --> d5{Approval}
    d3 --> d5
    d5 --> d6[Release to prod]
  end
  subgraph ci[ci.yml]
    direction TB
    c1([Pull request]) --> c2[Checks] --> c3[terraform plan<br>for dev and prod] --> c4[Plans as a comment]
  end
  classDef write fill:#f0997b,stroke:#993c1d,color:#4a1b0c
  class d4,d6,x3 write
```

A release is the same for both environments (`release.yml`): `terraform apply`, then `deploy.py` uploads the files
and clears the cache, then `smoke_test.py` checks the live site. If dev fails, prod is not touched.

A real release from the time when the project had only prod:

[![Release graph on GitHub: checks and plan passed, then deploy](docs/pipeline.png)](https://github.com/ZhannurK/terraform-aws-cicd-site/actions/runs/52637498915)

### Access

GitHub stores no AWS keys. IAM reads the `sub` claim of the job's token and decides which role it may take.

```mermaid
flowchart LR
  j1[Plan job<br>pull request or main] --> r1[Role: plan] -->|read| t1[State and<br>resource settings]
  j3[Release or destroy job<br>dev environment] --> r3[Role: deploy-dev] -->|read and write| t4[Dev state and bucket,<br>CloudFront]
  j2[Release or destroy job<br>production environment] --> r2[Role: deploy] -->|read and write| t2[Prod state and bucket,<br>CloudFront]
  cf[CloudFront<br>this distribution only] --> oac[Origin Access Control] -->|read| t3[Site files in S3]
```

## Why these services

Each service has to solve a problem that this site really has.

| Service | Problem it solves | Without it |
|---|---|---|
| S3 | Stores the files | A server to run, patch and pay for |
| CloudFront | HTTPS, security headers and a private bucket | An S3 website works only over HTTP and needs a public bucket |
| IAM with GitHub OIDC | Lets the pipeline into AWS | Long-lived AWS keys stored in GitHub |
| S3 bucket for Terraform state | Every run sees the same state | State on one laptop, so CI could not deploy |
| AWS Budgets | Sends an email when costs grow | A surprise on the monthly bill |

**Is CloudFront overkill?** For speed, yes: the whole site is about 12 KB. It is here for HTTPS and
for keeping the bucket private, and at this traffic it costs nothing.

**Is AWS overkill?** For a CV alone, yes: GitHub Pages would host it for free with far less work.
The point of this project is to show the infrastructure and the release process around the site.

### Left out on purpose

| Not used | Why | Saves |
|---|---|---|
| WAF | A static site has no forms, logins or database to attack | 5 USD a month, plus 1 USD per rule |
| Customer-managed KMS key | Files are public and already encrypted with AES256 | 1 USD a month per key |
| Versioning of the site bucket | Git keeps the history, and reverting a commit restores any version | Old copies piling up |
| DynamoDB table for locking | Terraform can lock the state with a file in S3 | One more resource |
| Access logs | Nobody would read them, and they store visitor IP addresses | Storage |
| Custom domain | The CloudFront address is enough here | A yearly domain fee |

## Environments and modules

| | dev | prod |
|---|---|---|
| Purpose | Try every change on real AWS first | The public site |
| Release | Automatic after a merge | After dev passes its smoke test and a person approves |
| Terraform state | `site-dev/terraform.tfstate` | `site/terraform.tfstate` |
| Deploy role | `deploy-dev` | `deploy` |

`infra/modules/static-site` describes the site once. Each folder in `infra/envs` calls it with its own name prefix
and keeps its own state, so the environments cannot drift apart in code.

**Are modules required for two environments?** No. There were three options:

| Option | Trade-off |
|---|---|
| Module and a folder per environment (used here) | A few repeated lines, but the folder always shows what will change |
| One folder, different variables and state keys | Less code, but one wrong flag applies dev settings to prod |
| Terraform workspaces | The current workspace is easy to miss, and all of them share one backend configuration |

**How prod moved into the module.** A new address in the code looks to Terraform like a new resource, so it would delete
the live site and create another one with a different URL. The `moved` blocks in `infra/envs/prod/moved.tf`
tell Terraform that these are the same resources.

## Decisions

| Decision | Why |
|---|---|
| GitHub OIDC instead of access keys | Credentials last for one job, so there is no key to leak |
| Three IAM roles | A pull request can only read. Each environment has its own deploy role, and the prod role works only in the approved `production` environment |
| Private bucket with Origin Access Control | Files are reachable only through CloudFront, over HTTPS and with security headers |
| State in S3 with a lock file | Runs cannot overwrite each other, and no DynamoDB table is needed |
| Actions pinned to commit SHAs | A moved tag cannot change what runs in the pipeline |
| Budget in the bootstrap stack | The alert email never reaches public CI logs |

## What was hard with Terraform

- **State needs a bucket, and the bucket needs Terraform.** A small bootstrap stack with local state
  creates the bucket once. Everything else uses remote state.
- **An AWS account can have only one GitHub OIDC provider.** `bootstrap.sh` looks for an existing one
  and reuses it. It also checks the state for a provider of its own, so a second run does not delete it.
- **The bucket and CloudFront need each other.** CloudFront needs the bucket address, and the bucket policy needs
  the CloudFront ARN. The policy is a separate resource, so Terraform can create them in order.
- **S3 answers 403, not 404, for a missing file,** because CloudFront is not allowed to list the bucket.
  CloudFront turns that answer into a normal 404 page.
- **The plan role cannot lock the state,** because a lock is a write. Plans run with `-lock=false`,
  and only the deploy job takes the lock.

## Repository

| Path | Contents |
|---|---|
| `infra/bootstrap` | State bucket, OIDC provider, IAM roles, budget. Applied from a laptop |
| `infra/modules/static-site` | The site itself: S3 bucket and CloudFront |
| `infra/envs/dev`, `infra/envs/prod` | One call of the module per environment. Applied only by the pipeline |
| `scripts/deploy.py` | Makes the bucket match `site/`, then clears the CDN cache |
| `scripts/smoke_test.py` | Checks the live site: content, redirect, headers, 404, closed bucket |
| `scripts/format_plan.py` | Prepares a plan for a comment and hides AWS account IDs |
| `scripts/bootstrap.sh` | Guided first-time setup |

## Set it up

You need Terraform 1.17, AWS CLI v2, Python 3.13 and Bash (Git Bash on Windows).

1. Create a **public** GitHub repository and push `main`.
2. Run the setup. It shows a plan and waits for `yes` before it creates anything.

   ```bash
   scripts/bootstrap.sh YOUR_GITHUB_USER YOUR_REPOSITORY
   ```

3. Add `TF_STATE_BUCKET` and `AWS_PLAN_ROLE_ARN` from the output in
   **Settings > Secrets and variables > Actions > Variables**.
4. In **Settings > Environments**, create `dev` and `production`. In both, allow deployments only from `main`
   and add the environment variable `AWS_DEPLOY_ROLE_ARN` with its own value from the output.
   In `production`, also add yourself as a required reviewer: without it, prod releases are not held for approval.
5. Open a pull request, read both plans in the comment and merge it. After dev is live, approve the release to prod.

The IAM roles expect the OIDC subject format that GitHub uses for repositories created after 15 July 2026.

## Run the checks locally

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: source .venv/Scripts/activate
pip install -r requirements-dev.txt
python -m pytest

terraform -chdir=infra/modules/static-site init -backend=false
terraform -chdir=infra/modules/static-site test
```

The tests use mocks, so they need no AWS account.

## Cost

The estimate for both environments and 1,000 visits a month is less than one cent. Prices are for `us-east-1`, checked in December 2026.

| What | Price | This project |
|---|---|---|
| CloudFront traffic | First 1 TB a month is free, then from 0.085 USD per GB | Free |
| CloudFront requests | First 10 million a month are free, then from 0.01 USD per 10,000 | Free |
| Cache invalidation | First 1,000 paths a month are free, then 0.005 USD each | One path per environment in each release |
| S3 to CloudFront traffic | Free | Free |
| S3 storage | 0.023 USD per GB a month | About 12 KB per environment, plus the state files |
| S3 uploads | 0.005 USD per 1,000 | Four files per environment in each release |
| S3 reads | 0.004 USD per 10,000 | About one per visit: the home page is always checked for a new version |
| IAM, OIDC, budget alerts | Free | Free |

**What does dev add?** Almost nothing. AWS charges for traffic, not for the number of distributions, and dev has
practically no visitors. The free CloudFront limits are shared by both environments.

**When would it start to cost money?** One visit loads three files, so the free requests cover about
3 million visits a month. By then S3 reads would cost about 1 USD, and each extra million CloudFront requests
would add about 1 USD more.

**What keeps it low:**

- no servers, so nothing is billed while nobody visits;
- CloudFront caches styles and images for an hour, so most of them never reach S3;
- `PriceClass_100` uses only the cheapest CloudFront locations. This matters only above the free tier;
- a budget alert at 80% of 5 USD a month.

**The main risk** is a flood of bot traffic. The budget only sends an email, it does not stop spending.
CloudFront also has a flat-rate Free plan with smaller limits and no overage charges, which would remove this risk.

Sources: [CloudFront](https://aws.amazon.com/cloudfront/pricing/pay-as-you-go/),
[CloudFront flat-rate plans](https://aws.amazon.com/cloudfront/pricing/),
[S3](https://aws.amazon.com/s3/pricing/), [WAF](https://aws.amazon.com/waf/pricing/),
[KMS](https://aws.amazon.com/kms/pricing/), [Budgets](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/).

## Remove it

1. Run the **Destroy** workflow for `dev` and then for `prod`. Each run removes one site with its CloudFront.
2. The state bucket is protected from deletion. To remove it too, delete the `prevent_destroy` block in
   `infra/bootstrap/main.tf`, empty the bucket and run `terraform -chdir=infra/bootstrap destroy`.
   If the account shares its GitHub OIDC provider with other projects, check that they no longer need it.

## Known limits

- Both environments share one AWS account. State and files are separate, but the CloudFront permissions cover
  every distribution in the account. Full isolation needs an account per environment.
- A release that waits for approval blocks the next one, so it has to be approved or rejected.
- The approved release runs its own `apply`, so a change made in AWS after the plan was shown is included.
- The free CloudFront address has a fixed minimum TLS version. A custom domain would allow a stricter one.
- The bootstrap state is a local file. Losing it means importing those resources by hand.

## License

[MIT](LICENSE)
