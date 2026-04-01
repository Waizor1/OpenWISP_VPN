# Repository Guidance for Coding Agents

This file is the repo-specific operating guide for agents working in
`C:\Users\user\Documents\OpenWISP_VPN`.

## Scope and stack

- Scope: apply this guidance only inside this repository root.
- Primary stack: Python, Django, OpenWISP, Docker Compose, Selenium,
  `unittest`, and plugin code under `plugins/python/openwisp_vpn_plugin/`.
- There is no repo-root `manage.py`; most Django operations run inside the
  `dashboard` container.
- Main evidence for this guide: `Makefile`, `docs/developer/instructions.rst`,
  `LOCAL_SETUP.md`, `setup.cfg`, `run-qa-checks`, `qa-format`,
  `requirements-test.txt`, `tests/runtests.py`, `tests/config.json`, and
  `plugins/python/openwisp_vpn_plugin/*.py`.

## Authoritative sources

- Treat GitHub as the engineering control plane for issues, PRs, reviews, and
  CI behavior.
- Treat the official OpenWISP docs site as the documentation source of truth
  when local docs or copied links drift.
- Treat live code, tests, and repository scripts as the implementation truth.
- Treat PostgreSQL-backed runtime state as authoritative for data or migration
  questions.

## Discovery and conflict policy

- Prefer AST-first discovery for symbol-aware work:
  use `ast-index.exe` and the `context-scout` / `verification-guardrails`
  skills before line grep when the task is about definitions, usages,
  inheritance, imports, or impact analysis.
- Use plain text search for docs, strings, configs, and non-indexed content.
- Apply `code/tests > docs` whenever behavior described in docs conflicts with
  actual code or tests.
- If docs drift is found, mark it explicitly and update the docs before making
  stronger claims based on them.

## Documentation and rule files

- Root `AGENTS.md` was previously missing; this file now fills that gap.
- No Cursor rules were found:
  - `.cursor/rules/` is absent.
  - `.cursorrules` is absent.
- No Copilot repository instructions were found:
  - `.github/copilot-instructions.md` is absent.
- Docs in this repo are primarily Sphinx `.rst` files under `docs/`.
- When adding developer docs, match the existing reStructuredText style rather
  than introducing Markdown into `docs/`.

## Environment expectations

- Local development is Docker-first.
- `docker-compose.override.yml` mounts `plugins/python` into Python-based
  OpenWISP containers.
- `customization/configuration/django/custom_django_settings.py` loads
  `openwisp_vpn_plugin`.
- `LOCAL_SETUP.md` notes one observed March 2026 source-build failure in this
  workspace; treat that as a caution, not a universal repo rule.
- If you need a working local stack quickly, pulled images may be more reliable
  than rebuilding from source in this workspace.

## Install and bootstrap commands

- Install test dependencies with `python3 -m pip install -r requirements-test.txt`.
- Build development images with `make compose-build`.
- Build and start the full development stack with `make develop`.
- Alternative local startup from `LOCAL_SETUP.md`: `docker compose pull`,
  `docker compose up -d --no-build`, then `docker compose ps`.

## Build, lint, and test commands

- Full dev build and logs:
  - `make develop`
- Build images only:
  - `make compose-build`
- Run the full test flow and stop containers afterward:
  - `make runtests`
- Run tests but keep containers up for debugging:
  - `make develop-runtests`
- Run Python/Selenium tests assuming services are already running:
  - `make develop-pythontests`
- Format shell and Python QA-managed files:
  - `./qa-format`
- Run QA checks before committing:
  - `./run-qa-checks`

## Verification ladder

- Always choose the narrowest repo-native check that proves the touched path.
- For plugin or Django domain logic:
  - `docker compose exec dashboard python manage.py test openwisp_vpn_plugin`
- For Selenium or admin/UI workflow changes:
  - `python3 tests/runtests.py <TestSuite>.<TestCase>`
  - or `make develop-pythontests` when wider end-to-end proof is needed
- For repo-wide QA parity:
  - `./run-qa-checks`
- For Django settings or configuration changes:
  - `docker compose exec dashboard python manage.py check`
- For Docker or compose changes:
  - `docker compose config`
  - and `make compose-build` when build behavior is touched
- Do not declare completion without at least one matching smoke test or
  validator run, or an explicit blocker explaining why it could not run.

## Single-test and targeted test runs

- Single Selenium/unittest case via the repo harness:
  - `python3 tests/runtests.py TestServices.test_admin_login`
- General single suite/case pattern:
  - `python3 tests/runtests.py <TestSuite>.<TestCase>`
- Important: `tests/runtests.py` expects the services to already be reachable.
  Use `make develop-runtests`, `make develop`, or `docker compose up -d`
  first if the stack is not already running.
- Plugin-focused Django tests inside the dashboard container:
  - `docker compose exec dashboard python manage.py test openwisp_vpn_plugin`
- Prefer the containerized `manage.py test` command when you only need Django
  plugin tests and do not need the Selenium end-to-end harness.
- Prefer `tests/runtests.py` when you need end-to-end admin/UI/service checks.

## Test harness notes

- `tests/config.json` defaults to Chromium, headless mode, and the standard
  OpenWISP dev hostnames; Chromium is preferred because it also checks browser
  console errors.
- `Pretest.test_wait_for_services` in `tests/runtests.py` waits for the admin
  login page and celery workers before the main suite continues.
- CI runs `./run-qa-checks`, builds images, then runs
  `make develop-pythontests` from the deployed docker-openwisp directory in
  `.github/workflows/ci.yml`.

## Code style and formatting

- Follow `setup.cfg`:
  - line length is `88`.
  - `isort` uses `multi_line_output = 3`.
  - trailing commas and parentheses are expected in multiline imports/calls.
- Run `./qa-format` rather than inventing a local formatting variant.
- Keep imports grouped and stable; follow existing Django/third-party/local
  ordering as seen in plugin files.
- Avoid unnecessary reordering in untouched files.

## Python and Django conventions

- Classes use `PascalCase`.
- Functions, methods, variables, and tests use `snake_case`.
- Constants use `UPPER_SNAKE_CASE`.
- Test names follow the existing `test_<behavior>` pattern.
- Type hints are not pervasive in representative plugin files; prefer
  consistency with the surrounding file instead of adding partial annotations
  everywhere.
- Favor small helper functions for repeated domain logic, as in
  `services.py`, `signals.py`, and `template_sync.py`.

## Validation, transactions, and persistence patterns

- Put model validation in `clean()` and raise `ValidationError` with field
  mappings where possible.
- Form-level workflow validation belongs in form `clean()` or `add_error()`,
  as in `Passwall2ProfileAdminForm`.
- For multi-object writes, use `transaction.atomic()`.
- Call `full_clean()` before `save()` on new or updated model instances when
  following the established service-layer pattern.
- Preserve staged safety invariants around Passwall2 management modes; do not
  bypass draft/staged/live transitions casually.
- When importing or reconciling config sections, preserve unsupported/raw data
  rather than silently dropping it.

## Error handling expectations

- Use specific exceptions, not broad bare `except` blocks.
- Existing code catches narrow cases like `ValidationError`,
  `ObjectDoesNotExist`, `Device.DoesNotExist`, `TypeError`, and `ValueError`.
- Surface user-facing validation errors back into admin forms instead of
  letting them become HTTP 500s.
- Keep failure messages actionable and tied to the failing invariant.

## Django admin, i18n, and user-facing text

- User-facing strings in models/admin commonly use `gettext_lazy as _`; follow
  that pattern for new translatable strings.
- Admin customizations live in `plugins/python/openwisp_vpn_plugin/admin.py`
  and favor clear workflow messaging for risky actions.
- Maintain the existing safety-oriented wording around staged vs live takeover.

## Plugin-specific architectural cues

- Core plugin code lives in `plugins/python/openwisp_vpn_plugin/`.
- Important modules by responsibility:
  - `models.py`: domain rules and render-related properties.
  - `forms.py`: admin workflow validation.
  - `services.py`: import/reconcile logic.
  - `signals.py`: lifecycle hooks and config refresh triggers.
  - `template_sync.py`: managed template attachment/detachment.
  - `tests.py`: Django `TransactionTestCase` coverage for plugin behavior.
- Keep device-specific `Passwall2Profile` as the reviewable publication
  boundary unless broader docs and invariants are updated first.

## Docs conventions

- Developer guidance belongs under `docs/developer/` as `.rst`.
- Keep operational and safety claims aligned with current code, and present differing local setup advice as context or caution rather than policy.
- If local docs or templates contain stale OpenWISP URLs, update them to the
  current canonical docs paths rather than preserving historical links.

## Passwall2 handoff and session continuity

- Before starting new Passwall2 roadmap work, read:
  - `docs/developer/passwall2-workspace/reference/handoff-summary.rst`
  - `docs/developer/passwall2-workspace/status/current-status.rst`
  - `docs/developer/passwall2-workspace/status/backlog.rst`
  - `docs/developer/passwall2-workspace/status/risk-register.rst`
  - `docs/developer/passwall2-workspace/status/progress-log.rst`
- Treat the workspace handoff summary plus the support matrix as the current
  continuity bundle for successor sessions.
- If current code truth, validation evidence, and workspace status docs diverge,
  fail closed: re-check the evidence and update the docs before making stronger
  claims.

## Practical agent guidance

- Before changing tests or workflows, decide whether the task needs the Selenium harness, containerized Django tests, or both.
- Do not assume you can run `python manage.py ...` from repo root.
- When documenting commands, distinguish between commands that start services and commands that require services to already be running.
- Prefer repository scripts and Make targets over ad hoc replacements when an equivalent repo command already exists.
- Before risky edits, prefer symbol-aware discovery and identify the exact
  verification command you will use before making the change.
- If verification is weaker than the risk of the change, say that explicitly in
  the final report.
