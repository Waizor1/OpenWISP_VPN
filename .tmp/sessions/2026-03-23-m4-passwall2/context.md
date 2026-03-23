# Task Context: Passwall2 M4 per-device UI expansion

Session ID: 2026-03-23-m4-passwall2
Created: 2026-03-23
Status: in_progress

## Current Request
Work only on Phase 4 (M4) for Passwall2 / OpenWISP in this repo.

Precondition:
- confirm Phase 2 and Phase 3 gates are actually closed enough in repo evidence before doing UI expansion work.

Goal:
- expand the per-device Passwall2 UI progressively without bypassing the existing device-bound review path.

Mandatory guardrails:
- upstream base stays docker-openwisp 24.11.2;
- custom work stays in the plugin/customization layer;
- preserve Passwall2Profile -> get_passwall2_context() -> managed template as the last reviewable publication boundary;
- unsupported or version-specific areas must stay in explicit fallback paths.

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
- C:/Users/user/Documents/OpenWISP_VPN/docs/developer/instructions.rst
- C:/Users/user/Documents/OpenWISP_VPN/plugins/python/openwisp_vpn_plugin/constants.py
- C:/Users/user/Documents/OpenWISP_VPN/plugins/python/openwisp_vpn_plugin/models.py
- C:/Users/user/Documents/OpenWISP_VPN/plugins/python/openwisp_vpn_plugin/services.py
- C:/Users/user/Documents/OpenWISP_VPN/plugins/python/openwisp_vpn_plugin/admin.py
- C:/Users/user/Documents/OpenWISP_VPN/plugins/python/openwisp_vpn_plugin/renderers/uci.py
- C:/Users/user/Documents/OpenWISP_VPN/plugins/python/openwisp_vpn_plugin/tests.py

## Current Safe M4 Slice
- expand only the per-device `global_other` subset for:
  - `auto_detection_time`
  - `show_node_info`
- keep all other `global_other` and static default surfaces in explicit fallback/raw paths

## Constraints
- support-matrix-backed only
- preserve unsupported/version-specific fallback behavior
- no baseline/fleet/rollout/API widening
- tests must prove UI convenience does not bypass the device-bound review path

## Exit Criteria
- [ ] model/admin/import/renderer support exists for the two chosen `global_other` fields
- [ ] fallback/raw behavior remains explicit for all remaining `global_other` keys
- [ ] tests cover import/render/admin behavior and boundary preservation
- [ ] docs/status updated conservatively for this M4 slice
