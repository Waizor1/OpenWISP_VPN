# Final M3 Closure Bundle

## Goal
Close the remaining M3 gaps conservatively so the repo can honestly move beyond M3 for the current scope.

## Required scope
- explicit admin-only acknowledgement/resolution state for latest import conflicts
- shared staged/live gating must use that state
- tighten sensitive import retention/access rules
- close the minimum remaining reconcile ambiguity hotspots without widening scope
- clean stale docs that still describe pre-M3 destructive import behavior

## Guardrails
- upstream base stays docker-openwisp 24.11.2
- custom work stays in plugin/customization layer
- preserve the device-bound publication boundary
- imported router state, secrets, and preserved raw UCI remain fail-closed
- do not start baseline materialization, rollout/apply/rollback, or API work

## Minimum acceptance bar
- latest conflicting snapshot can be explicitly acknowledged in admin with actor/timestamp/reason
- staged/live remains blocked unless latest snapshot is clean or explicitly acknowledged
- newer conflicting imports re-block by creating a fresh unacknowledged snapshot
- raw imported UCI is no longer duplicated unsafely into profile fallback storage for new imports
- review/history surfaces remain redacted-only for normal admin workflow
- ambiguity cases handled in this slice are explicit/persisted, not silent

## Current target files
- plugins/python/openwisp_vpn_plugin/models.py
- plugins/python/openwisp_vpn_plugin/services.py
- plugins/python/openwisp_vpn_plugin/safety.py
- plugins/python/openwisp_vpn_plugin/forms.py
- plugins/python/openwisp_vpn_plugin/admin.py
- plugins/python/openwisp_vpn_plugin/tests.py
- plugins/python/openwisp_vpn_plugin/migrations/
- docs/developer/instructions.rst
- docs/developer/passwall2-support-matrix-and-invariants.rst
- docs/developer/passwall2-openwisp-implementation-plan.rst
- docs/developer/passwall2-workspace/status/current-status.rst
- docs/developer/passwall2-workspace/status/progress-log.rst
- docs/developer/passwall2-workspace/status/risk-register.rst

## Notes
- Keep wording conservative: this closes M3 for the current narrowed scope, not for broad future semantics.
- Prefer the smallest reversible implementation.
