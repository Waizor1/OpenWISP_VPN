Risk Register
=============

This register keeps the main Passwall2 / OpenWISP development risks
explicit.

R1 - Incomplete import conflict resolution
------------------------------------------

Severity: ``medium-high``

Risk:

- import/reconcile behavior now has snapshot history, non-destructive
  foundations, persisted unresolved conflict state, and explicit latest-
  snapshot acknowledgement for the current narrow slice, but broader
  ambiguity handling and conflict resolution are still incomplete.

Why it matters:

- this can undermine safe takeover, later baseline fan-out, and operator
  trust.

Current mitigation:

- keep baseline and rollout work blocked;
- require diff review and fail-closed sequencing;
- keep imports append-only in snapshot history and preserve unmatched
  managed children instead of silently deleting them;
- persist unresolved import conflict state on snapshots for review;
- block staged/live through the shared validation path while the latest
  stored unresolved conflicts remain unacknowledged;
- expose stored unresolved conflict state read-only in admin review and
  require actor/timestamp/reason for explicit acknowledgement.

R2 - Split safety logic
-----------------------

Severity: ``medium``

Risk:

- future router-impacting changes could drift back into scattered
  enforcement if the shared safety seam is bypassed.

Why it matters:

- new automation or APIs could bypass protections if they stop using the
  shared seam and reintroduce admin/form-only or signal-local checks.

Current mitigation:

- core router-impacting decisions now pass through shared helpers in
  ``plugins/python/openwisp_vpn_plugin/safety.py``;
- keep future changes extending that seam instead of reintroducing ad hoc
  checks in admin/forms/signals/template sync;
- keep ``M3`` and later work blocked if new logic would bypass the shared
  seam.

R3 - Raw-section precedence ambiguity
-------------------------------------

Severity: ``high``

Risk:

- preserved raw UCI is necessary for unsupported content, but precedence
  between managed output and raw sections can become unsafe if widened
  carelessly.

Why it matters:

- live semantics could change without the structured model clearly
  expressing the same behavior.

Current mitigation:

- keep the support matrix explicit;
- keep baseline precedence documented conservatively and do not treat the
  new narrow runtime slice as broad baseline runtime evidence;
- forbid imported secrets, raw imported UCI, unresolved conflicts, and
  device-local preserved raw content from entering any future shared
  baseline revision;
- treat raw-section handling as a hotspot requiring extra review.

R4 - Secret handling in imported state
--------------------------------------

Severity: ``high``

Risk:

- imported router config may contain secrets, endpoints, and other
  sensitive operational data.

Why it matters:

- unsafe history storage, baseline reuse, logs, or API exposure could leak
  data beyond the device-bound workflow.

Current mitigation:

- keep secret handling as a documented invariant;
- use redacted review output and snapshot secret markers in the current
  admin workflow;
- restrict the full raw UCI editor to superusers because it exposes
  unredacted ``/etc/config/passwall2`` values;
- stop duplicating raw imported UCI into profile-level fallback storage on
  new imports and narrow direct raw-snapshot history access inside admin;
- forbid any future shared baseline from embedding imported secrets or raw
  imported UCI;
- block widened storage, sharing, or external APIs until retention and
  access rules are closed enough for broader use.

R5 - Bulk signal and template side effects
------------------------------------------

Severity: ``medium-high``

Risk:

- signal and template-sync behavior can have status and lifecycle side
  effects that become riskier when broadened to many devices.

Why it matters:

- a change that looks safe for one profile can become disruptive at cohort
  or fleet scale.

Current mitigation:

- keep multi-device rollout blocked;
- treat ``signals.py`` and ``template_sync.py`` as extra-review hotspots.

R6 - No full rollback/history model
-----------------------------------

Severity: ``high``

Risk:

- the project still lacks a complete rollback/history model for broad
  rollout, even though narrow append-only rollback-preparation/history
  records now exist for successful staged apply attempts.

Why it matters:

- operators cannot rely on strong recovery guarantees after wider
  publication.

Current mitigation:

- keep rollout/apply/rollback work blocked until history becomes explicit;
- document rollback posture conservatively as planned or partial, not
  complete;
- do not treat rollback-preparation/history records as rollback execution.

R7 - Premature baseline / rollout readiness claims
--------------------------------------------------

Severity: ``medium-high``

Risk:

- documentation or future sessions could describe the narrow ``M5`` or
  ``M6`` slices as if they already establish broad baseline, rollout,
  rollback, API, or operational-readiness support.

Why it matters:

- this can erode the device-bound publication boundary and make ``M6`` or
  ``M7`` look closer than current repo evidence supports.

Current mitigation:

- keep ``M5`` documented as a minimal narrow runtime slice only, not broad
  baseline support;
- keep ``M6`` documented only as a narrow staged-only, explicit-list,
  device-level slice, not as fleet rollout, live execution, rollback
  execution, router-facing API, or operational-readiness support;
- keep ``M7`` blocked until scenario coverage, runbooks, and broader
  validation evidence exist;
- require future wording to distinguish architecture contract from
  implemented behavior.

R8 - Status-document drift and contradictory gate posture
---------------------------------------------------------

Severity: ``medium-high``

Risk:

- workspace status docs or adjacent repo-intelligence notes can drift out
  of sync with current repo evidence and with each other, making unsafe
  phase transitions look approved.

Why it matters:

- contradictory wording can undermine fail-closed gate review even when
  the code and tests remain conservative.

Current mitigation:

- treat ``docs/developer/passwall2-workspace/status/current-status.rst``
  plus the normative support contract as the primary current-phase
  posture;
- update ``backlog.rst``, ``risk-register.rst``, and ``progress-log.rst``
  in the same session whenever gate posture changes;
- fail closed on any future phase-gate review when status wording is
  missing or contradictory.

R9 - Validation-environment drift can hide the true product posture
-------------------------------------------------------------------

Severity: ``medium-high``

Risk:

- local validation may remain partially blocked by host/runtime
  environment issues even when the narrowed plugin workflow itself is
  green.

Why it matters:

- future sessions could misread a green plugin suite as full operational
  proof, or misread remaining QA failures as fresh product regressions
  when the current evidence shows a mix of repo-wide debt and
  environment/tooling concerns.

Current mitigation:

- record plugin-level evidence and stack-level blockers separately in the
  workspace status docs;
- record that the current full stack ``tests/runtests.py`` path and
  ``run-qa-checks`` path are green again in this workspace;
- keep ``M7`` blocked until the documented router scenario matrix and
  operator runbooks are executed on representative routers;
- keep environment-specific warnings or gaps explicit when a validator is
  green but a real-router scenario has not yet been exercised.

R10 - Router package-management overclaim
-----------------------------------------

Severity: ``medium``

Risk:

- operators may assume the current OpenWISP admin workflow automatically
  detects stale package versions or manages autonomous fleet-wide
  upgrades, even though current repo evidence supports only per-device and
  explicit-list operator-triggered ``opkg`` status-refresh and upgrade
  workflows for fixed Passwall2/Xray/sing-box package targets.

Why it matters:

- that assumption could leave routers on stale package versions while the
  team believes automatic detection or autonomous fleet upgrade coverage
  already exists;
- it can also cause future sessions to overstate product readiness and
  miss a separate security/operations backlog item.

Current mitigation:

- document the current per-device plus explicit-list package-upgrade
  boundary in the support matrix, developer instructions, current-status
  page, scenario matrix, and operator runbooks;
- keep targeted regression tests around package-status parsing, command
  creation, admin POST flow, batch gating, stale-status handling, and
  duplicate in-progress blocking;
- require real-router validation before stronger automatic or autonomous
  fleet package-management claims are made.

Monitoring rule
---------------

If a future session adds automatic version detection, background polling,
autonomous fleet policies, or stronger real-router validation, update this
risk and the matching status / support-matrix docs in the same change.
