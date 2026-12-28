# AWS Static Site Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Сайт-резюме в AWS, который целиком создаётся через Terraform и выкатывается через GitHub Actions.

**Architecture:** Два независимых стека Terraform. `infra/bootstrap` один раз применяется локально и создаёт бакет для state, OIDC-доступ для GitHub и бюджет. `infra/site` применяется только из CI и создаёт закрытый S3 и CloudFront. Файлы сайта загружает `scripts/deploy.py`, результат проверяет `scripts/smoke_test.py`.

**Tech Stack:** Terraform 1.17, AWS provider 6.75, Python 3.13 (boto3, pytest, moto), Bash, GitHub Actions, tflint, checkov.

**Spec:** `docs/superpowers/specs/2026-12-27-aws-static-site-design.md`

## Global Constraints

- Terraform `~> 1.17`, provider `hashicorp/aws` `~> 6.75`, Python 3.13, регион `us-east-1`.
- `project_name = "devops-portfolio"`: префикс имён всех ресурсов и тег `Project`.
- Профиль AWS `default`. Профиль `remoteam` не использовать нигде.
- В репозитории нет ключей, state-файлов, `*.tfvars`, ID аккаунта и email.
- `.terraform.lock.hcl` коммитится с хешами для `windows_amd64` и `linux_amd64`.
- Actions закреплены полным SHA с версией в комментарии: checkout v7.0.1, setup-python v7.1.0, setup-terraform v4.0.1, configure-aws-credentials v6.3.3, setup-tflint v6.3.2.
- Сайт, README и комментарии в коде на английском.
- Факты для резюме даёт владелец. До этого в HTML стоят маркеры `[[TODO: ...]]`.
- `terraform apply` и push только после явного согласия владельца.

## Review Focus

1. OIDC-провайдер GitHub уже есть в аккаунте (допускается один на URL): bootstrap использует его, а не падает. Задача 4.
2. PR из форка не получает OIDC-токен: проверки идут, шаг `plan` пропускается, а не краснеет. Задача 5.
3. Вывод `plan` содержит ID аккаунта или длиннее лимита комментария GitHub: ID скрыт, текст обрезан с пометкой. Задача 3.
4. Папка сайта пуста или без `index.html`: деплой останавливается до любых изменений в S3. Задача 2.
5. CloudFront ещё отдаёт старую версию сразу после выкладки: проверка повторяет попытки, а не падает с первой. Задача 3.

## Структура

```
infra/bootstrap/     state-бакет, OIDC, роли, бюджет (локальный state)
infra/site/          S3, CloudFront, tests/site.tftest.hcl
site/                index.html, error.html, styles.css, favicon.svg
scripts/             bootstrap.sh, deploy.py, smoke_test.py, format_plan.py
tests/               pytest
.github/workflows/   ci.yml, deploy.yml, destroy.yml
```

---

### Task 1: Инфраструктура сайта

**Files:**
- Create: `.gitignore`, `.gitattributes`, `.tflint.hcl`, `.checkov.yaml`
- Create: `infra/site/{versions,variables,main,outputs}.tf`
- Test: `infra/site/tests/site.tftest.hcl`

**Interfaces:**
- Produces: outputs `bucket_name`, `distribution_id`, `site_url` (вида `https://dxxxx.cloudfront.net`, без `/` в конце). Backend `s3`: `key = "site/terraform.tfstate"`, `region = "us-east-1"`, `use_lockfile = true`, `encrypt = true`; имя бакета передаётся через `-backend-config`.

- [ ] **Step 1:** `git init -b main`, коммит документов в `main`, затем ветка `feature/initial-setup`. `.gitignore`: `.terraform/`, `*.tfstate*`, `*.tfvars`, `tfplan*`, `.venv/`, `__pycache__/`, `.pytest_cache/`. `.gitattributes`: `* text=auto eol=lf`.
- [ ] **Step 2: Тест** с `mock_provider "aws"`, проверки:
  - все четыре флага `aws_s3_bucket_public_access_block.site` равны `true`;
  - `default_cache_behavior[0].viewer_protocol_policy == "redirect-to-https"`;
  - `aws_cloudfront_origin_access_control.site.signing_behavior == "always"`;
  - `default_root_object == "index.html"`;
  - ошибка 403 от S3 отдаётся как `/error.html` с кодом 404.
- [ ] **Step 3:** `terraform -chdir=infra/site init -backend=false`, затем `terraform -chdir=infra/site test`. Ожидается FAIL: ресурсов нет.
- [ ] **Step 4: Ресурсы:**
  - `aws_s3_bucket.site`: `bucket_prefix = "devops-portfolio-site-"`, `force_destroy = true` (содержимое восстанавливается из git), версионирование, шифрование AES256, `BucketOwnerEnforced`.
  - Политика бакета через `jsonencode`: `s3:GetObject` для `cloudfront.amazonaws.com` с условием `AWS:SourceArn` = ARN дистрибутива; запрет при `aws:SecureTransport = false`.
  - `aws_cloudfront_distribution.site`: `PriceClass_100`, HTTP/2 и HTTP/3, IPv6, сжатие, управляемая политика `Managed-CachingOptimized`, сертификат CloudFront по умолчанию.
  - `aws_cloudfront_response_headers_policy.site`: HSTS на год, `nosniff`, `DENY` для фреймов, `strict-origin-when-cross-origin`, CSP `default-src 'none'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`.
- [ ] **Step 5:** `terraform fmt -check -recursive`, `validate`, `test`, `tflint --recursive`, `checkov -d infra`. Ожидается: всё проходит. Исключения checkov (WAF, логи, KMS, репликация, свой сертификат и подобные) вносятся в `.checkov.yaml`, у каждого причина в комментарии.
- [ ] **Step 6:** `terraform providers lock -platform=windows_amd64 -platform=linux_amd64`, коммит `feat: add S3 and CloudFront infrastructure`.

### Task 2: Сайт и скрипт деплоя

**Files:**
- Create: `site/index.html`, `site/error.html`, `site/styles.css`, `site/favicon.svg`
- Create: `scripts/__init__.py`, `scripts/deploy.py`, `requirements.txt`, `requirements-dev.txt`
- Test: `tests/test_deploy.py`, `tests/test_site.py`

**Interfaces:**
- Produces:
  - `collect_files(site_dir: Path) -> dict[str, Path]`: ключи S3 через `/`, скрытые файлы пропущены; `ValueError`, если нет `index.html`.
  - `content_type(key: str) -> str`: своя таблица расширений, потому что `mimetypes` в Windows зависит от реестра; `ValueError` для неизвестного.
  - `cache_control(key: str) -> str`: `.html` → `no-cache`, остальное → `public, max-age=3600`.
  - `deploy(s3, cloudfront, bucket: str, distribution_id: str, site_dir: Path, dry_run: bool = False) -> DeployResult`, где `DeployResult(uploaded: list[str], deleted: list[str], invalidation_id: str | None)`.
  - CLI: `python -m scripts.deploy --bucket B --distribution-id D [--site-dir site] [--dry-run]`.

- [ ] **Step 1: Тесты деплоя** (S3 через moto, CloudFront через `MagicMock`):

```python
def test_missing_index_changes_nothing(): ...
    # pytest.raises(ValueError); objects already in the bucket are still there
def test_uploads_html_last(): ...
    # result.uploaded[-1] == "index.html"; assets precede every .html
def test_sets_headers(): ...
    # index.html: ContentType "text/html; charset=utf-8", CacheControl "no-cache"
def test_deletes_stale_objects(): ...
    # result.deleted == ["old.css"], after all uploads
def test_invalidates_and_waits(): ...
    # Paths.Items == ["/*"]; waiter "invalidation_completed" was awaited
def test_dry_run_makes_no_changes(): ...
    # bucket unchanged, invalidation_id is None
```

- [ ] **Step 2: Тесты сайта:** нет `[[TODO`; нет тегов `<script>` и `<style>` и атрибутов `style=` (их блокирует CSP); все локальные `href`/`src` существуют; у каждой страницы есть `<title>` и `lang`.
- [ ] **Step 3:** `python -m pytest`. Ожидается FAIL.
- [ ] **Step 4:** Реализовать `deploy.py`: сначала ресурсы, затем HTML, `index.html` последним, потом удаление лишнего, инвалидация `/*` и ожидание.
- [ ] **Step 5:** Сверстать страницу: имя и роль, о себе, навыки, опыт, раздел «How this site is deployed» со схемой, контакты. Без отзывов. Проверить в браузере на ширине 375 и 1280, в светлой и тёмной теме.
- [ ] **Step 6:** `python -m pytest`. Ожидается PASS; тест на `[[TODO` проходит только после фактов от владельца.
- [ ] **Step 7:** Коммит `feat: add site and deploy script`.

### Task 3: Проверка сайта и комментарий с plan

**Files:**
- Create: `scripts/smoke_test.py`, `scripts/format_plan.py`
- Test: `tests/test_smoke_test.py`, `tests/test_format_plan.py`

**Interfaces:**
- Produces:
  - `Response(status: int, headers: dict[str, str], body: bytes)`, имена заголовков в нижнем регистре; `fetch(url: str) -> Response` на `urllib`, без перехода по редиректам.
  - `check_site(base_url: str, index_html: bytes, bucket: str, fetch) -> list[str]`: список ошибок, пустой при успехе.
  - `run_with_retries(check, attempts: int = 10, delay: float = 15, sleep=time.sleep) -> list[str]`.
  - CLI: `python -m scripts.smoke_test --url U --bucket B [--index site/index.html]`, код 1 при ошибках.
  - `redact(text: str) -> str`; `render_comment(plan_text: str, limit: int = 60000) -> str`; CLI читает stdin и пишет stdout.

- [ ] **Step 1: Тесты smoke:** по одному тесту на каждую ошибку: главная не 200; тело отличается от `index_html`; `http://` не редиректит на `https://`; нет `strict-transport-security` или `content-security-policy`; `/does-not-exist` не 404; прямой адрес `https://{bucket}.s3.amazonaws.com/index.html` не 403. Плюс повторы: две неудачи и успех дают `[]` после трёх вызовов; сетевая ошибка в `fetch` считается неудачной попыткой.
- [ ] **Step 2: Тесты format_plan:**

```python
assert redact("arn:aws:iam::123456789012:role/x") == "arn:aws:iam::<account-id>:role/x"
assert len(render_comment("x" * 100_000)) <= 60_000
assert "truncated" in render_comment("x" * 100_000)
assert "Plan: 1 to add" in render_comment("Plan: 1 to add, 0 to change, 0 to destroy.")
```

- [ ] **Step 3:** `python -m pytest` → FAIL; реализовать; `python -m pytest` → PASS.
- [ ] **Step 4:** Коммит `feat: add smoke test and plan comment formatter`.

### Task 4: Bootstrap

**Files:**
- Create: `infra/bootstrap/{versions,variables,main,outputs}.tf`, `scripts/bootstrap.sh`
- Test: `infra/bootstrap/tests/bootstrap.tftest.hcl`

**Interfaces:**
- Consumes: префикс бакета `devops-portfolio-site-` и ключ state `site/terraform.tfstate` из Task 1.
- Produces: variables `github_owner`, `github_owner_id`, `github_repo`, `github_repo_id`, `budget_email` (sensitive), `budget_limit_usd` (5), `create_oidc_provider` (true). Outputs `state_bucket`, `plan_role_arn`, `deploy_role_arn`.

Формат `sub` для репозиториев, созданных после 15.07.2026, включает ID:
`repo:OWNER@OWNER_ID/REPO@REPO_ID:<контекст>`. Документация GitHub показывает его только для веток;
для `pull_request` и `environment` он выведен по аналогии и проверяется при первом запуске в Task 6.

- [ ] **Step 1: Тест** с `mock_provider`, проверки:
  - роль plan доверяет через `StringEquals` ровно двум `sub`: `...:pull_request` и `...:ref:refs/heads/main`;
  - роль deploy доверяет только `...:environment:production`;
  - `aud` у обеих `sts.amazonaws.com`;
  - при `create_oidc_provider = false` ресурс провайдера не создаётся, роли используют существующий;
  - state-бакет закрыт и версионируется.
- [ ] **Step 2:** `terraform -chdir=infra/bootstrap test` → FAIL.
- [ ] **Step 3: Ресурсы:**
  - state-бакет с префиксом `devops-portfolio-tfstate-`, `prevent_destroy = true`;
  - роль plan: чтение state и чтение настроек бакета сайта и CloudFront, без записи;
  - роль deploy: управление бакетами `devops-portfolio-site-*`, перечисленные действия CloudFront (без `cloudfront:*`), чтение и запись `site/terraform.tfstate` и его `.tflock`;
  - бюджет 5 USD в месяц, письма при 80% факта и 100% прогноза.
- [ ] **Step 4:** `terraform -chdir=infra/bootstrap test`, `fmt`, `validate`, `tflint`, `checkov` → PASS.
- [ ] **Step 5: `scripts/bootstrap.sh OWNER REPO`** (`set -euo pipefail`): проверить `terraform`, `aws`, `python`, `curl`; `AWS_PROFILE` по умолчанию `default`; проверить доступ через `sts get-caller-identity`; получить ID репозитория из публичного API GitHub; найти существующий OIDC-провайдер и выставить `create_oidc_provider`; спросить email; показать `plan`; применить только после ввода `yes`; вывести значения для переменных GitHub.
- [ ] **Step 6:** `bash -n scripts/bootstrap.sh`; запуск без аргументов печатает usage и выходит с кодом 2. Коммит `feat: add bootstrap stack`.

### Task 5: CI/CD

**Files:**
- Create: `.github/workflows/{ci,deploy,destroy}.yml`
- Test: `tests/test_workflows.py`

**Interfaces:**
- Consumes: CLI из Task 2 и 3, outputs из Task 1. Переменные GitHub: `TF_STATE_BUCKET`, `AWS_PLAN_ROLE_ARN`, `AWS_DEPLOY_ROLE_ARN`.

- [ ] **Step 1: Тест** читает YAML и проверяет: каждый `uses` закреплён SHA из 40 символов; нигде нет `AWS_ACCESS_KEY_ID` и `AWS_SECRET_ACCESS_KEY`; у каждого workflow есть `permissions`; `id-token: write` только у jobs с AWS; нет `pull_request_target`; job `plan` в CI пропускается для форков; `deploy` и `destroy` используют `environment: production` и общую `concurrency` без отмены.
- [ ] **Step 2:** `python -m pytest tests/test_workflows.py` → FAIL.
- [ ] **Step 3: `ci.yml`** (на `pull_request`): job `checks` запускает fmt, validate, `terraform test` для обоих стеков, tflint, checkov, pytest. Job `plan` с ролью plan запускает `terraform plan -lock=false -no-color`, пропускает вывод через `format_plan` и публикует `gh pr comment --edit-last --create-if-none`.
- [ ] **Step 4: `deploy.yml`** (push в `main`): `checks` → `plan` (виден в логе) → `deploy` с `environment: production`, где идут `apply`, `scripts.deploy`, `scripts.smoke_test`; адрес сайта попадает в summary. Jobs с AWS пропускаются, пока переменные GitHub не заданы.
- [ ] **Step 5: `destroy.yml`** (`workflow_dispatch`): выполняется, только если введено `destroy`.
- [ ] **Step 6:** `python -m pytest` → PASS. Коммит `ci: add plan, deploy and destroy workflows`.

### Task 6: README и запуск

**Files:**
- Create: `README.md`, `LICENSE` (MIT)

- [ ] **Step 1:** README: две строки о решённой проблеме (они же для Featured), схема Mermaid, решения и причины, запуск с нуля, удаление, стоимость, известные ограничения (между `plan` и `apply` в `main` состояние может измениться; TLS-минимум задаёт сертификат CloudFront по умолчанию).
- [ ] **Step 2:** Полный прогон всех проверок из Task 1–5, коммит `docs: add README`.
- [ ] **Step 3 (владелец):** обновить ключи профиля `default`, создать пустой публичный репозиторий на GitHub.
- [ ] **Step 4 (с согласия владельца):** push `main`, запуск `scripts/bootstrap.sh`, просмотр `plan`, apply.
- [ ] **Step 5 (владелец):** в GitHub задать три переменные и окружение `production`: себя как reviewer, деплой только из `main`.
- [ ] **Step 6 (с согласия владельца):** push ветки, PR. Ожидается: `checks` зелёный, комментарий с `plan`. Merge и подтверждение. Ожидается: smoke-тест зелёный, сайт открывается.
- [ ] **Step 7:** Добавить в README адрес сайта и скриншот pipeline.
