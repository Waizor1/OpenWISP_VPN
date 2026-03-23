# Task Context: Passwall2 M3 import history and reconcile

Session ID: 2026-03-23-m3-passwall2
Created: 2026-03-23
Status: in_progress

## Current Request
Work only on Phase 3 (M3) for Passwall2 / OpenWISP in this repo.

Goal:
- replace destructive import behavior with reviewable snapshot/history and non-destructive reconcile semantics.

Mandatory guardrails:
- upstream base stays docker-openwisp 24.11.2;
- custom work stays in the plugin/customization layer;
- preserve the device-bound publication boundary;
- imported router state, secrets, and preserved raw UCI must remain fail-closed.

Explicitly avoid:
- baseline materialization;
- rollout/apply/rollback orchestration;
- claims of safe rollback beyond stored history.

## Context Files (Standards to Follow)
- C:/Users/user/.config/opencode/context/core/standards/code-quality.md
- C:/Users/user/.config/opencode/context/core/standards/test-coverage.md
- C:/Users/user/.config/opencode/context/core/standards/documentation.md
- C:/Users/user/.config/opencode/context/core/workflows/task-delegation-basics.md
- C:/Users/user/.config/opencode/context/core/workflows/code-review.md

## Reference Files (Source Material)
- C:/Users/user/Documents/OpenWISP_VPN/docs/developer/passwall2-support-matrix-and-invariants.rst
- C:/Users/user/Documents/OpenWISP_VPN/docs/developer/passwall2-openwisp-implementation-plan.rst
- C:/Users/user/Documents/OpenWISP_VPN/docs/developer/passwall2-workspace/status/current-status.rst
- C:/Users/user/Documents/OpenWISP_VPN/docs/developer/passwall2-workspace/status/backlog.rst
- C:/Users/user/Documents/OpenWISP_VPN/docs/developer/passwall2-workspace/status/risk-register.rst
- C:/Users/user/Documents/OpenWISP_VPN/plugins/python/openwisp_vpn_plugin/models.py
- C:/Users/user/Documents/OpenWISP_VPN/plugins/python/openwisp_vpn_plugin/services.py
- C:/Users/user/Documents/OpenWISP_VPN/plugins/python/openwisp_vpn_plugin/safety.py
- C:/Users/user/Documents/OpenWISP_VPN/plugins/python/openwisp_vpn_plugin/admin.py
- C:/Users/user/Documents/OpenWISP_VPN/plugins/python/openwisp_vpn_plugin/forms.py
- C:/Users/user/Documents/OpenWISP_VPN/plugins/python/openwisp_vpn_plugin/tests.py

## Current M3 Gaps
- no append-only import snapshot/history model yet in stable code;
- import still needs non-destructive reconcile semantics for managed children;
- conflict classification and review flow need to be explicit and persisted;
- imported sensitive values need redacted review output and safe retention rules.

## Acceptance Criteria
- add append-only import snapshot/history persistence in plugin layer;
- replace child delete/recreate import path with non-destructive reconcile foundation;
- classify import/reconcile notices and expose review-safe output;
- keep device-bound publication boundary unchanged;
- do not start M4 or M5 work.

## Progress
- [x] Context discovered
- [x] Initial M3 code edits started
- [ ] Task breakdown confirmed
- [ ] Implementation complete
- [ ] Tests/docs updated
