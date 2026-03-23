Risk Register
=============

This register keeps the main Passwall2 / OpenWISP development risks explicit.

R1 - Incomplete import conflict resolution
------------------------------------------

Severity: ``medium-high``

Risk:

- import/reconcile behavior now has snapshot history, non-destructive
  foundations, persisted unresolved conflict state, and explicit latest-
  snapshot acknowledgement for the current narrow slice, but broader ambiguity
  handling and conflict resolution are still incomplete.

Why it matters:

- this can undermine safe takeover, later baseline fan-out, and operator trust.

Current mitigation:

- keep baseline and rollout work blocked;
- require diff review and fail-closed sequencing;
- keep imports append-only in snapshot history and preserve unmatched managed
  children instead of silently deleting them;
- persist unresolved import conflict state on snapshots for review;
- block staged/live through the shared validation path while the latest stored
  unresolved conflicts remain unacknowledged;
- expose stored unresolved conflict state read-only in admin review and require
  actor/timestamp/reason for explicit acknowledgement.

R2 - Split safety logic
-----------------------

Severity: ``medium``

Risk:

- future router-impacting changes could drift back into scattered enforcement if
  the shared safety seam is bypassed.

Why it matters:

- new automation or APIs could bypass protections if they stop using the shared
  seam and reintroduce admin/form-only or signal-local checks.

Current mitigation:

- core router-impacting decisions now pass through shared helpers in
  ``plugins/python/openwisp_vpn_plugin/safety.py``;
- keep future changes extending that seam instead of reintroducing ad hoc
  checks in admin/forms/signals/template sync;
- keep ``M3`` and later work blocked if new logic would bypass the shared seam.

R3 - Raw-section precedence ambiguity
-------------------------------------

Severity: ``high``

Risk:

- preserved raw UCI is necessary for unsupported content, but precedence between
  managed output and raw sections can become unsafe if widened carelessly.

Why it matters:

- live semantics could change without the structured model clearly expressing the
  same behavior.

Current mitigation:

- keep the support matrix explicit;
- treat raw-section handling as a hotspot requiring extra review.

R4 - Secret handling in imported state
--------------------------------------

Severity: ``high``

Risk:

- imported router config may contain secrets, endpoints, and other sensitive
  operational data.

Why it matters:

- unsafe history storage, baseline reuse, logs, or API exposure could leak data
  beyond the device-bound workflow.

Current mitigation:

- keep secret handling as a documented invariant;
- use redacted review output and snapshot secret markers in the current admin
  workflow;
- stop duplicating raw imported UCI into profile-level fallback storage on new
  imports and narrow direct raw-snapshot history access inside admin;
- block widened storage, sharing, or external APIs until retention and access
  rules are closed enough for broader use.

R5 - Bulk signal and template side effects
------------------------------------------

Severity: ``medium-high``

Risk:

- signal and template-sync behavior can have status and lifecycle side effects
  that become riskier when broadened to many devices.

Why it matters:

- a change that looks safe for one profile can become disruptive at cohort or
  fleet scale.

Current mitigation:

- keep multi-device rollout blocked;
- treat ``signals.py`` and ``template_sync.py`` as extra-review hotspots.

R6 - No full rollback/history model
-----------------------------------

Severity: ``high``

Risk:

- the project still lacks a complete rollback/history model for broad rollout.

Why it matters:

- operators cannot rely on strong recovery guarantees after wider publication.

Current mitigation:

- keep rollout/apply/rollback work blocked until history becomes explicit;
- document rollback posture conservatively as planned or partial, not complete.

Monitoring rule
---------------

If a future session reduces, closes, or adds any of these risks, update this
page and the progress log in the same session.
