Current Status
==============

Snapshot date: ``2026-04-01``

Repository state relevant to this workspace
-------------------------------------------

- The repository is effectively based on Docker OpenWISP ``25.10.2``.
- Passwall2 work is implemented through a separate plugin/customization
  overlay.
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
- This workspace now exists to track operational continuity without
  creating a second architecture contract.

Current safe interpretation
---------------------------

- device-bound publication is the only currently documented safe
  publication boundary;
- import, diff, preview, staged-before-live, and per-device
  admin-triggered live-router fetch/import remain part of the present
  safety posture;
- one-device-at-a-time full raw UCI review/edit now also exists as a
  superuser-only admin workflow on top of the same import/snapshot safety
  path;
- broader baseline, rollout, and router-facing API widening remain blocked
  until earlier safety gates close further;
- rollback remains weaker than the desired end state because a full
  rollback/history model does not yet exist.

Current phase posture against the roadmap
-----------------------------------------

``M0`` documentation sync:
    effectively in place for the main developer docs and this workspace.

``M1`` support matrix and invariants:
    effectively in place for the current documented subset: the contract
    now has explicit ``supported`` / ``partial`` / ``preserved-raw`` /
    ``blocked`` vocabulary, section/workflow evidence mapping, and
    targeted regression coverage for the current baseline. Future sessions
    should still keep those claims aligned with code/tests as
    implementation evolves.

``M2`` centralized safety services:
    effectively in place for the current device-bound workflow; shared
    seams in ``plugins/python/openwisp_vpn_plugin/safety.py`` now cover
    management-mode transitions, publication requirements, import/conflict
    notices, config-refresh eligibility, deactivation-lock scope, and
    template/lifecycle binding decisions.

``M3`` import history and non-destructive reconcile:
    effectively closed for the current narrowed scope; append-only import
    snapshots, redacted review output, conservative managed-child
    reconcile, persisted unresolved import conflict state, explicit
    latest-snapshot admin acknowledgement with actor/timestamp/reason,
    shared staged/live blocking while the latest conflicts remain
    unacknowledged, and narrower raw-history access now exist. Broader
    conflict workflows and retention policy remain intentionally blocked
    future work.

``M4`` per-device native-like UI expansion:
    effectively complete for the current narrowed four-field scope only:
    ``global_forwarding.accept_icmp``,
    ``global_other.auto_detection_time``, ``global_other.show_node_info``,
    and ``global_other.packet_steering``. All remaining ``global_other``
    keys, non-scoped ``global_forwarding`` defaults, baseline/
    materialization, fleet behavior, rollout/apply/rollback, and API
    widening remain out of scope or blocked. A separate superuser-only
    full raw UCI editor now exists for per-device round-trip visibility
    and editing of the whole draft, but that does not upgrade the
    structured subset claim or the device-bound publication boundary.

``M5`` baseline materialization into device drafts:
    effectively complete for the current narrowed scope only: a minimal
    runtime slice now exists for the current narrow four-field managed
    subset only. A ``Passwall2BaselineRevision`` can now store
    ``global_other.auto_detection_time``, ``global_other.show_node_info``,
    ``global_other.packet_steering``, and
    ``global_forwarding.accept_icmp``, and service entry points can
    materialize one revision into an explicit caller-supplied list of
    ``Passwall2Profile`` draft targets only. Narrow baseline revisions may
    now also optionally pin a ``DeviceGroup`` allow-list constraint on
    that explicit- list path. Shared-baseline eligibility is now a hard
    precondition, and this slice forces each target back to draft mode
    instead of publishing directly to staged, live, or routers.
    Out-of-group targets are blocked per device with no writes.
    Per-profile in-memory results now distinguish materialized targets
    from blocked targets. Append-only per-device audit/provenance now also
    exists for baseline draft materialization attempts on both the single-
    profile path and the explicit-list batch path, with only ``blocked``
    and ``materialized`` statuses in the current narrowed scope. An
    admin-only control plane now also exposes baseline revisions plus
    explicit-list draft-only materialization in Django admin without
    widening the runtime semantics. This path still does not provide
    cohort discovery, a stored rollout job, staged/live publication, or
    router publication. The latest recorded workspace validation for this
    narrow slice now also includes a Docker-backed ``manage.py check``
    pass plus a full ``docker compose exec dashboard python manage.py test
    openwisp_vpn_plugin`` suite pass with ``214 tests`` and ``5 skipped``.
    Broader baseline persistence semantics, fan-out,
    rollout/apply/rollback, rollback readiness, and API work remain
    blocked.

``M6`` rollout / apply / rollback orchestration:
    effectively complete for the current narrowed scope only as a
    staged-only, device-level slice: append-only per-device staged/live
    request records now exist for staged/live intents, and request
    creation records only accepted/blocked outcomes plus device-level gate
    snapshots at creation time. Minimal per-device staged apply jobs with
    status reporting now also exist, and minimal explicit-list rollout
    jobs now exist with halt/resume controls and per-device results.
    Append-only per-device recovery / rollback-preparation records now
    also exist for successful staged apply attempts, but only as
    rollback-preparation/history evidence, not rollback execution. Request
    creation does not auto-transition ``management_mode``, does not
    publish staged/live state, and does not run router actions. The
    current apply/rollout slice remains staged-only, explicit-list only,
    and device-level only: it does not provide cohort discovery, a live
    router execution/publication worker, rollback execution, or
    router-facing rollout APIs. An admin-only control plane now also
    exposes per-profile request / staged-apply actions and explicit
    rollout creation / execute / halt / resume actions around that same
    narrow slice. The latest recorded workspace validation now notes a
    full ``docker compose exec dashboard python manage.py test
    openwisp_vpn_plugin`` suite pass with ``214 tests`` and ``5 skipped``
    for the narrowed workflow. That recorded validation is still not
    enough to open broader rollout, rollback, API, or
    operational-readiness claims.

``M7`` operational validation:
    not ready for broad claims yet, but the repo now has the missing
    precheck bundle in docs: ``reference/router-scenario-matrix.rst`` and
    ``reference/operator-runbooks.rst``. The latest ``2026-04-01``
    validation pass now confirms Docker bring-up, ``docker compose
    config``, ``docker compose exec nginx nginx -t``, ``docker compose
    exec dashboard python manage.py check``, a green full ``python3
    tests/runtests.py`` run, a green full ``docker compose exec dashboard
    python manage.py test openwisp_vpn_plugin`` suite with ``214 tests``
    and ``5 skipped``, and a green repo-wide ``bash ./run-qa-checks`` pass
    for code/doc validators in the current workspace. Stronger readiness
    wording is still blocked until the new scenario matrix and runbooks
    are executed on representative routers. The repo now also includes
    per-device admin-triggered SSH fetch/import of live
    ``/etc/config/passwall2``, a superuser-only full raw UCI editor, plus
    package-status refresh and package-upgrade workflows for fixed
    Passwall2/Xray/sing-box ``opkg`` targets. The live-router import is
    still a one-shot per-device admin action, not continuous sync. The
    full raw UCI editor is still per-device and draft-bound, not realtime
    bidirectional sync or full structured parity. The latest package
    status refresh can show installed and upgradable state for those fixed
    targets on one router before the operator requests the upgrade, and
    the profile changelist now also exposes explicit-list batch refresh
    and upgrade actions with append-only batch jobs/results plus stale
    status visibility. Automatic version detection, background polling,
    and autonomous fleet package policy still remain outside the
    implemented surface.

What is safe to work on next
----------------------------

- maintain and refine the support matrix and invariants if code truth
  changes;
- execute the router scenario matrix and operator runbooks on
  representative routers, then record the results conservatively;
- keep M3 wording conservative if future work revisits retention, broader
  ambiguity handling, or richer conflict workflows without widening into
  baseline or rollout work;
- improve documentation and status tracking that help future sessions
  avoid unsafe sequencing;
- decide separately whether automatic version detection, background
  polling, or policy-driven fleet package management belongs in scope,
  because current repo evidence now covers per-device operator-triggered
  live-config fetch/import plus per-device and explicit-list
  operator-triggered package status/upgrade workflows, but not autonomous
  fleet management.

What is not safe to start yet
-----------------------------

- baseline publication or materialization that bypasses unresolved import
  and safety-service gates;
- any wording that implies broad baseline runtime behavior, fan-out, or
  rollout behavior already exists in code;
- rollout or apply orchestration that assumes rollback/history already
  exists, or any wording that treats the current minimal staged-only
  device-level slice as broad rollout/apply/live execution support;
- public or semi-public API work that widens router-facing change paths
  before earlier gates close;
- operational-readiness wording that treats the green plugin suite by
  itself as sufficient evidence for ``M7``;
- any wording that invents automatic version detection, background
  polling, or autonomous fleet Passwall2/Xray/sing-box package policy in
  the current admin surface.

Operator-facing posture
-----------------------

- The repository should still be described as having a working Passwall2
  safety baseline, not a finished fleet-management product.
- The repository should also be described as a config-management surface
  with per-device live-router import, a superuser-only full raw UCI
  editor, per-device package hooks, and explicit-list package batch jobs,
  not as a finished realtime sync or autonomous router package-management
  platform.
- Documentation and planning should continue to distinguish clearly
  between implemented behavior, blocked future work, and target end-state
  architecture.
