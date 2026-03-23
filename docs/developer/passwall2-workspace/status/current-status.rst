Current Status
==============

Snapshot date: ``2026-03-23``

Repository state relevant to this workspace
-------------------------------------------

- The repository is effectively based on Docker OpenWISP ``24.11.2``.
- Passwall2 work is implemented through a separate plugin/customization overlay.
- The current safe publication boundary remains device-bound:
  ``Passwall2Profile`` -> ``get_passwall2_context()`` -> managed template.

What is already established
---------------------------

- The normative support contract exists in
  ``docs/developer/passwall2-support-matrix-and-invariants.rst``.
- The target architecture and rollout guidance exist in
  ``docs/developer/passwall2-openwisp-architecture.rst``.
- The phased implementation roadmap exists in
  ``docs/developer/passwall2-openwisp-implementation-plan.rst``.
- The incident record exists in
  ``docs/developer/openwisp-passwall-incident-2026-03-21.rst``.
- This workspace now exists to track operational continuity without creating a
  second architecture contract.

Current safe interpretation
---------------------------

- device-bound publication is the only currently documented safe publication
  boundary;
- import, diff, preview, and staged-before-live remain part of the present
  safety posture;
- baseline, rollout, and router-facing API work remain blocked until earlier
  safety gates close;
- rollback remains weaker than the desired end state because a full
  rollback/history model does not yet exist.

Current phase posture against the roadmap
-----------------------------------------

``M0`` documentation sync:
    effectively in place for the main developer docs and this workspace.

``M1`` support matrix and invariants:
    effectively in place for the current documented subset: the contract now has
    explicit ``supported`` / ``partial`` / ``preserved-raw`` / ``blocked``
    vocabulary, section/workflow evidence mapping, and targeted regression
    coverage for the current baseline. Future sessions should still keep those
    claims aligned with code/tests as implementation evolves.

``M2`` centralized safety services:
    effectively in place for the current device-bound workflow; shared seams in
    ``plugins/python/openwisp_vpn_plugin/safety.py`` now cover
    management-mode transitions, publication requirements, import/conflict
    notices, config-refresh eligibility, deactivation-lock scope, and
    template/lifecycle binding decisions.

``M3`` import history and non-destructive reconcile:
    effectively closed for the current narrowed scope; append-only import
    snapshots, redacted review output, conservative managed-child reconcile,
    persisted unresolved import conflict state, explicit latest-snapshot admin
    acknowledgement with actor/timestamp/reason, shared staged/live blocking
    while the latest conflicts remain unacknowledged, and narrower raw-history
    access now exist. Broader conflict workflows and retention policy remain
    intentionally blocked future work.

``M4`` per-device native-like UI expansion:
    a narrow first slice is now in progress/landing: per-device support for
    ``global_other.auto_detection_time`` and ``global_other.show_node_info`` is
    being modeled while all remaining ``global_other`` keys stay in explicit
    preserved-raw fallback behavior.

``M5`` baseline materialization into device drafts:
    blocked.

``M6`` rollout / apply / rollback orchestration:
    blocked.

``M7`` operational validation:
    not ready for broad claims.

What is safe to work on next
----------------------------

- maintain and refine the support matrix and invariants if code truth changes;
- keep M3 wording conservative if future work revisits retention, broader
  ambiguity handling, or richer conflict workflows without widening into
  baseline or rollout work;
- improve documentation and status tracking that help future sessions avoid
  unsafe sequencing.

What is not safe to start yet
-----------------------------

- baseline publication or materialization that bypasses unresolved import and
  safety-service gates;
- rollout or apply orchestration that assumes rollback/history already exists;
- public or semi-public API work that widens router-facing change paths before
  earlier gates close.

Operator-facing posture
-----------------------

- The repository should still be described as having a working Passwall2 safety
  baseline, not a finished fleet-management product.
- Documentation and planning should continue to distinguish clearly between
  implemented behavior, blocked future work, and target end-state architecture.
