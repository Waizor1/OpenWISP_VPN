Upstream Boundary and Safety
============================

This page keeps the upstream boundary and router-safety guardrails visible
for every future session.

Repository boundary
-------------------

Effective base:

- upstream Docker OpenWISP ``25.10.2``.

Customization boundary:

- Passwall2 work is treated as a separate plugin/customization overlay
  rather than a justification for editing upstream OpenWISP core
  arbitrarily.

Practical meaning:

- prefer changes in plugin, override, and local integration paths;
- avoid treating upstream internals as the default extension point;
- keep documentation explicit about when a statement is about upstream
  behavior versus local Passwall2 behavior.

Current safe publication boundary
---------------------------------

The current safe publication boundary is still:

``Passwall2Profile`` -> ``get_passwall2_context()`` -> managed template.

Implications:

- one device profile is the last reviewable publication unit;
- staged versus live separation is still mandatory;
- any future shared or baseline layer must materialize into device state
  before any router-facing publication happens;
- no direct multi-device live publisher is currently acceptable.

Safety sequencing that must remain in force
-------------------------------------------

Safe order:

1. support matrix and invariants;
2. centralized safety services;
3. import history and non-destructive reconcile;
4. per-device UI expansion;
5. baseline materialization into device drafts;
6. rollout / apply / rollback orchestration;
7. operational validation.

Blocked until earlier gates close:

- baseline or shared-profile publication logic;
- rollout or apply job orchestration;
- rollback claims stronger than the stored history model;
- router-facing API entry points for baseline fan-out or live takeover.

High-risk areas to treat as fail-closed
---------------------------------------

Destructive import:

- current import behavior is not yet backed by a full snapshot/history and
  non-destructive reconcile model.

Split safety logic:

- router-impacting safety rules are still spread across services, forms,
  admin, signals, and template-sync paths.

Raw-section precedence:

- preserved raw UCI remains useful but can still create precedence
  ambiguity if future code broadens scope carelessly.

Secret handling:

- imported UCI may contain secrets, endpoints, and operationally sensitive
  details; no broadened sharing or external exposure is acceptable without
  explicit redaction and access rules.

Bulk side effects:

- signal and template-sync behavior can have device-config status and
  lifecycle side effects that become more dangerous when widened beyond
  one device.

Rollback/history gap:

- the project does not yet have a full rollback/history model for broad
  rollout.

Session guardrails
------------------

Every future session should preserve these rules:

- product code changes must not widen router impact ahead of the
  documented phase order;
- documentation changes must not present target architecture as already
  safe or implemented;
- session notes should state clearly whether something is implemented,
  planned, blocked, or still risky;
- any proposal that cannot preserve the current device-bound review
  boundary should be rejected or reduced in scope.
