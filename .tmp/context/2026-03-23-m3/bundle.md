# M3 Context Bundle

## Task
Implement the next minimal Phase 3 (M3) slice for Passwall2/OpenWISP:
- persist unresolved import conflict state
- block staged/live while unresolved import conflicts remain
- expose conflict state read-only in admin review

## Mandatory guardrails
- upstream base stays docker-openwisp 24.11.2
- custom work stays in the plugin/customization layer
- preserve the device-bound publication boundary
- imported router state, secrets, and preserved raw UCI remain fail-closed
- do not start baseline materialization, rollout/apply/rollback orchestration, or API expansion

## Current implementation baseline
- append-only import snapshots now exist
- import history stores raw + redacted review content
- non-destructive reconcile foundation exists for nodes/subscriptions/socks
- admin review shows redacted snapshot-based diff and notices

## This slice must do
1. Persist machine-readable unresolved import conflict records/state on latest snapshot
2. Extend shared safety gating so unresolved import conflicts block staged/live from shared validation paths
3. Add read-only admin visibility for stored unresolved conflict status/items

## This slice must NOT do
- operator resolution UI
- retention-policy completion
- broader ambiguity handling beyond the smallest safe conflict state
- M4/M5 work

## Relevant files
- plugins/python/openwisp_vpn_plugin/models.py
- plugins/python/openwisp_vpn_plugin/services.py
- plugins/python/openwisp_vpn_plugin/safety.py
- plugins/python/openwisp_vpn_plugin/forms.py
- plugins/python/openwisp_vpn_plugin/admin.py
- plugins/python/openwisp_vpn_plugin/tests.py
- plugins/python/openwisp_vpn_plugin/migrations/
- docs/developer/passwall2-support-matrix-and-invariants.rst
- docs/developer/passwall2-openwisp-implementation-plan.rst
- docs/developer/passwall2-workspace/status/current-status.rst
- docs/developer/passwall2-workspace/status/progress-log.rst
- docs/developer/passwall2-workspace/status/risk-register.rst

## Standards to follow
- C:/Users/user/.config/opencode/context/core/standards/code-quality.md
- C:/Users/user/.config/opencode/context/core/standards/test-coverage.md
- C:/Users/user/.config/opencode/context/core/standards/documentation.md
- C:/Users/user/.config/opencode/context/core/workflows/task-delegation-basics.md
- C:/Users/user/.config/opencode/context/core/workflows/code-review.md

## Honest stop point
Stop once unresolved import conflicts are persisted, staged/live is blocked from shared validation, and admin can read the stored conflict state safely.
