Session Start Checklist
=======================

Use this checklist at the beginning of every Passwall2 / OpenWISP session.

Start here
----------

Use the same startup order shown on the workspace landing page:

1. Read
   ``docs/developer/passwall2-workspace/reference/session-start-checklist.rst``.
2. Read
   ``docs/developer/passwall2-workspace/reference/handoff-summary.rst``.
3. Read
   ``docs/developer/passwall2-workspace/reference/sources-and-authority.rst``.
4. Read
   ``docs/developer/passwall2-workspace/reference/upstream-boundary-and-safety.rst``.
5. Read
   ``docs/developer/passwall2-workspace/reference/session-prompts.rst``.
6. Read
   ``docs/developer/passwall2-workspace/reference/router-scenario-matrix.rst``.
7. Read
   ``docs/developer/passwall2-workspace/reference/operator-runbooks.rst``.
8. Read ``docs/developer/passwall2-workspace/status/current-status.rst``.
9. Read ``docs/developer/passwall2-workspace/status/backlog.rst``.
10. Read ``docs/developer/passwall2-workspace/status/risk-register.rst``.
11. Read ``docs/developer/passwall2-workspace/status/progress-log.rst``.

Then read ``docs/developer/passwall2-support-matrix-and-invariants.rst``
for the normative contract, and read
``docs/developer/passwall2-openwisp-implementation-plan.rst`` if the
session may change scope, sequencing, or deliverables.

Use ``docs/developer/passwall2-workspace/reference/session-prompts.rst``
as the copy-paste prompt library for future staged sessions. If a prompt
conflicts with authoritative docs or code/test evidence, follow the
authoritative source and update the prompt library later.

Safety confirmation
-------------------

Before proposing or starting work, confirm all of the following:

- upstream base is still treated as Docker OpenWISP ``25.10.2`` plus a
  separate plugin/customization overlay;
- the safe publication boundary is still device-bound;
- the requested task does not implicitly start baseline, rollout, or API
  work before the earlier gates close;
- the task does not assume router package upgrades already exist in the
  current admin surface;
- imported router state and raw UCI handling are being treated as
  sensitive and fail-closed;
- nothing in the task would recreate the incident pattern of bypassing
  careful takeover review.

Authority check
---------------

If the session depends on a factual claim, locate the supporting authority
in at least one of these places:

- ``docs/developer/passwall2-support-matrix-and-invariants.rst``;
- ``docs/developer/passwall2-openwisp-architecture.rst``;
- ``docs/developer/passwall2-openwisp-implementation-plan.rst``;
- ``docs/developer/openwisp-passwall-incident-2026-03-21.rst``;
- relevant plugin code and tests.

If the claim only exists in workspace status notes, treat it as
provisional until rechecked.

Update discipline for the end of a session
------------------------------------------

If the session changed planning, status, or understanding, update the
relevant workspace files before ending:

- ``reference/handoff-summary.rst`` when preparing a transfer or when the
  one-screen restart guidance changes;
- ``status/current-status.rst`` for the overall snapshot;
- ``status/backlog.rst`` for sequencing or task-state changes;
- ``status/progress-log.rst`` for dated session notes;
- ``status/risk-register.rst`` for new, retired, or changed risks.

What not to do at session start
-------------------------------

- do not assume target architecture is already implemented;
- do not treat baseline or rollout ideas as ready just because they are
  written down;
- do not widen support claims beyond what the support matrix and tests
  justify;
- do not ignore secret-handling concerns in imported config;
- do not begin router-impacting code from backlog items that are still
  marked blocked.
