Developer / Agent Handoff Summary
=================================

Snapshot date: ``2026-03-26``

Purpose
-------

This page is the fastest durable restart point for a successor developer or AI
agent. Use it together with the workspace status pages; it is a concise entry
point, not a replacement for the authoritative docs.

One-screen project status
-------------------------

- Repository base: Docker OpenWISP ``24.11.2`` with a separate Passwall2 plugin
  / customization overlay.
- Safe publication boundary: device-bound only:
  ``Passwall2Profile`` -> ``get_passwall2_context()`` -> managed template.
- Current roadmap posture: ``P1`` through ``P5`` / ``M2`` through ``M6`` are
  effectively complete only for the current narrow documented scope.
- Current next safe step: ``P6`` / ``M7`` precheck, operational validation
  planning, and runbook work.
- Current broad blockers: no broad rollout/live/rollback/router-facing API
  claims are justified yet.

What is closed for the current narrow scope
-------------------------------------------

- ``M0``: developer docs and workspace continuity are in place.
- ``M1``: support matrix and invariants are explicit and tied to current code /
  tests for the current scope.
- ``M2``: shared safety seams centralize the current router-impacting rules.
- ``M3``: append-only import snapshots, conservative reconcile, explicit latest-
  snapshot acknowledgement, and shared staged/live gating exist for the current
  narrowed workflow.
- ``M4``: the current structured per-device UI slice covers only
  ``global_forwarding.accept_icmp``,
  ``global_other.auto_detection_time``,
  ``global_other.show_node_info``, and
  ``global_other.packet_steering``.
- ``M5``: minimal baseline runtime exists only for explicit caller-supplied
  draft-only materialization on that same four-field subset.
- ``M6``: minimal staged-only device-level request, apply-job, rollout-job, and
  rollback-preparation/history records exist only in the currently documented
  narrow form.

What remains active
-------------------

- ``P0`` remains ongoing: keep the support contract, workspace status, and
  planning docs aligned with real code/tests.
- ``P6`` / ``M7`` is the next safe step, but only as validation planning and
  environment restoration first.

Validation state at handoff
---------------------------

Green now:

- Docker stack bring-up for the current workspace.
- ``docker compose exec dashboard python manage.py check``.
- ``docker compose exec dashboard python manage.py test openwisp_vpn_plugin``
  with ``177 tests`` and ``5 skipped``.

Still blocked / not green:

- ``./run-qa-checks`` currently stops on repo-wide import/format drift.
- ``python3 tests/runtests.py`` currently fails in this workspace on Celery
  worker readiness plus Selenium/Chrome session creation.

Interpretation:

- treat plugin-level runtime evidence and repo-wide QA / Selenium evidence as
  separate signals;
- do not promote the repo to broad operational-readiness wording from the green
  plugin suite alone;
- carry the current non-green QA / E2E state forward explicitly in future
  handoffs until it is actually resolved.

Next safe tasks for the successor
---------------------------------

1. Restore a green ``./run-qa-checks`` path and document whether remaining
   failures are repo-wide drift versus real new blockers.
2. Restore a green ``python3 tests/runtests.py`` path by resolving the current
   Celery and Selenium/Chrome environment blockers.
3. Produce the strict ``M7`` precheck bundle:

   - router scenario matrix for takeover, deactivation, delete, canary rollout,
     and recovery;
   - runbooks for apply, halt, rollback, and incident response;
   - exact evidence threshold needed before any stronger readiness claim.

4. Keep the support matrix, architecture guidance, implementation plan, and
   workspace status docs aligned if code truth changes.

Do-not-start list
-----------------

- broad baseline fan-out or cohort discovery claims;
- live router execution / publication worker claims;
- rollback execution claims;
- router-facing baseline or rollout APIs;
- wording that hides the current non-green repo-wide QA state or the current
  non-green ``tests/runtests.py`` state.

Fast restart order
------------------

Read these first when taking over the project:

1. ``AGENTS.md``
2. ``docs/developer/instructions.rst``
3. ``docs/developer/passwall2-workspace/reference/session-start-checklist.rst``
4. ``docs/developer/passwall2-workspace/reference/handoff-summary.rst``
5. ``docs/developer/passwall2-workspace/status/current-status.rst``
6. ``docs/developer/passwall2-workspace/status/backlog.rst``
7. ``docs/developer/passwall2-workspace/status/risk-register.rst``
8. ``docs/developer/passwall2-workspace/status/progress-log.rst``
9. ``docs/developer/passwall2-support-matrix-and-invariants.rst``
10. ``docs/developer/passwall2-openwisp-implementation-plan.rst``

Primary code touchpoints for current truth
------------------------------------------

- ``plugins/python/openwisp_vpn_plugin/models.py``
- ``plugins/python/openwisp_vpn_plugin/services.py``
- ``plugins/python/openwisp_vpn_plugin/safety.py``
- ``plugins/python/openwisp_vpn_plugin/admin.py``
- ``plugins/python/openwisp_vpn_plugin/tests.py``
- ``plugins/python/openwisp_vpn_plugin/migrations/0015`` through ``0022``

Handoff rule
------------

If a future session changes phase posture, validation status, or the safe-next-
step recommendation, update this page together with:

- ``status/current-status.rst``;
- ``status/backlog.rst``;
- ``status/risk-register.rst``; and
- ``status/progress-log.rst``.
