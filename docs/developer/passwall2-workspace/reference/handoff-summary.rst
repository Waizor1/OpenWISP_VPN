Developer / Agent Handoff Summary
=================================

Snapshot date: ``2026-04-01``

Purpose
-------

This page is the fastest durable restart point for a successor developer
or AI agent. Use it together with the workspace status pages; it is a
concise entry point, not a replacement for the authoritative docs.

One-screen project status
-------------------------

- Repository base: Docker OpenWISP ``25.10.2`` with a separate Passwall2
  plugin / customization overlay.
- Safe publication boundary: device-bound only: ``Passwall2Profile`` ->
  ``get_passwall2_context()`` -> managed template.
- Current roadmap posture: ``P1`` through ``P5`` / ``M2`` through ``M6``
  are effectively complete only for the current narrow documented scope.
- Current next safe step: execute the new ``P6`` / ``M7`` precheck bundle
  on representative routers and record the results conservatively.
- Current broad blockers: no broad rollout/live/rollback/router-facing API
  claims are justified yet.
- Current router-import posture: per-device admin-triggered SSH fetch of
  ``/etc/config/passwall2`` into the existing draft/import workflow now
  exists, and a superuser-only full raw UCI editor now exposes the whole
  one-device draft surface, but continuous router sync does not.
- Current package-management posture: per-device admin-triggered router
  package status refresh plus package upgrades for fixed
  Passwall2/Xray/sing-box ``opkg`` targets are implemented through the
  OpenWISP connection subsystem, and the profile changelist now also
  exposes explicit-list batch refresh/upgrade jobs with per-profile
  results, but automatic version detection, background polling, and
  autonomous fleet package policy remain out of scope.

What is closed for the current narrow scope
-------------------------------------------

- ``M0``: developer docs and workspace continuity are in place.
- ``M1``: support matrix and invariants are explicit and tied to current
  code / tests for the current scope.
- ``M2``: shared safety seams centralize the current router-impacting
  rules.
- ``M3``: append-only import snapshots, conservative reconcile, explicit
  latest- snapshot acknowledgement, and shared staged/live gating exist
  for the current narrowed workflow.
- ``M4``: the current structured per-device UI slice covers only
  ``global_forwarding.accept_icmp``, ``global_other.auto_detection_time``,
  ``global_other.show_node_info``, and ``global_other.packet_steering``. A
  separate superuser-only full raw UCI editor now exists for one-device
  whole-config round-tripping without upgrading the structured parity
  claim.
- ``M5``: minimal baseline runtime exists only for explicit
  caller-supplied draft-only materialization on that same four-field
  subset, now with admin- only baseline-revision and explicit-list
  materialization controls.
- ``M6``: minimal staged-only device-level request, apply-job,
  rollout-job, and rollback-preparation/history records exist only in the
  currently documented narrow form, now with admin-only request / apply /
  rollout controls around that same slice.

What remains active
-------------------

- ``P0`` remains ongoing: keep the support contract, workspace status, and
  planning docs aligned with real code/tests.
- ``P6`` / ``M7`` is the next safe step, now as strict precheck/runbook
  work plus repo-wide QA debt reduction rather than further environment
  rescue.

Validation state at handoff
---------------------------

Green now:

- Docker stack bring-up for the current workspace.
- ``docker compose ps`` now shows the OpenWISP service images running on
  ``25.10.2`` in this workspace.
- ``docker compose config``.
- ``docker compose exec dashboard python manage.py check``.
- ``docker compose exec nginx nginx -t``.
- ``python3 tests/runtests.py``.
- ``docker compose exec dashboard python manage.py test
  openwisp_vpn_plugin`` with ``214 tests`` and ``5 skipped``.
- targeted regression coverage for the per-device live-router import
  command workflow, the superuser-only full raw UCI editor workflow, plus
  ``docker compose exec dashboard python manage.py makemigrations
  openwisp_vpn_plugin --check --dry-run``.

Still blocked / not green:

- stronger ``M7`` wording still depends on executing the router scenario
  matrix and operator runbooks against representative routers;
- router config visibility is now stronger for one device at a time
  because admin can fetch/import ``/etc/config/passwall2`` through the
  existing SSH command subsystem and review/edit the whole one-device
  draft through the superuser-only raw UCI editor, but realtime continuous
  sync still does not exist;
- router package-management now includes per-device admin-triggered
  ``opkg`` actions plus explicit-list batch refresh/upgrade jobs with
  append-only results, but automatic version detection, background
  polling, and autonomous fleet package orchestration remain outside the
  current admin surface;

Interpretation:

- treat plugin-level runtime evidence, full-stack Selenium/runtime
  evidence, and repo-wide QA evidence as separate signals;
- do not promote the repo to broad operational-readiness wording from the
  green validators alone without matrix execution on real routers;
- carry the remaining router package-management boundary forward
  explicitly in future handoffs until stronger automatic detection or
  policy-driven fleet code exists for it.

Next safe tasks for the successor
---------------------------------

1. Execute and record the strict ``M7`` precheck bundle on representative
   routers:

   - router scenario matrix for takeover, deactivation, delete, canary
     rollout, and recovery;
   - runbooks for apply, halt, rollback, and incident response;
   - exact evidence threshold needed before any stronger readiness claim.

2. Decide separately whether automatic version detection, background
   polling, or policy-driven fleet router package-management belongs in
   scope beyond the current per-device plus explicit-list operator
   surface. If yes, treat it as new product work rather than as part of
   the current narrow admin workflow.
3. Keep the support matrix, architecture guidance, implementation plan,
   and workspace status docs aligned if code truth changes.

Do-not-start list
-----------------

- broad baseline fan-out or cohort discovery claims;
- live router execution / publication worker claims;
- rollback execution claims;
- router-facing baseline or rollout APIs;
- wording that hides the current device-bound boundary or invents
  automatic version detection / autonomous fleet package policy support.

Fast restart order
------------------

Read these first when taking over the project:

1. ``AGENTS.md``
2. ``docs/developer/instructions.rst``
3. ``docs/developer/passwall2-workspace/reference/session-start-checklist.rst``
4. ``docs/developer/passwall2-workspace/reference/handoff-summary.rst``
5. ``docs/developer/passwall2-workspace/reference/router-scenario-matrix.rst``
6. ``docs/developer/passwall2-workspace/reference/operator-runbooks.rst``
7. ``docs/developer/passwall2-workspace/status/current-status.rst``
8. ``docs/developer/passwall2-workspace/status/backlog.rst``
9. ``docs/developer/passwall2-workspace/status/risk-register.rst``
10. ``docs/developer/passwall2-workspace/status/progress-log.rst``
11. ``docs/developer/passwall2-support-matrix-and-invariants.rst``
12. ``docs/developer/passwall2-openwisp-implementation-plan.rst``

Primary code touchpoints for current truth
------------------------------------------

- ``plugins/python/openwisp_vpn_plugin/models.py``
- ``plugins/python/openwisp_vpn_plugin/services.py``
- ``plugins/python/openwisp_vpn_plugin/safety.py``
- ``plugins/python/openwisp_vpn_plugin/admin.py``
- ``plugins/python/openwisp_vpn_plugin/tests.py``
- ``plugins/python/openwisp_vpn_plugin/migrations/0015`` through ``0026``

Handoff rule
------------

If a future session changes phase posture, validation status, or the
safe-next- step recommendation, update this page together with:

- ``status/current-status.rst``;
- ``status/backlog.rst``;
- ``status/risk-register.rst``; and
- ``status/progress-log.rst``.
