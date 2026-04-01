Passwall2 Workspace
===================

This workspace is the in-repository operating area for detailed Passwall2
/ OpenWISP development tracking.

It is intentionally separate from the normative architecture,
support-matrix, and incident documents. Use it to keep session continuity,
current status, next actions, and risks visible without turning working
notes into competing source-of-truth documents.

Purpose
-------

- give the user and future agent sessions one predictable place to resume
  work;
- track what is safe to do next without re-reading the whole repository
  every time;
- keep upstream Docker OpenWISP boundaries and router-safety constraints
  visible;
- record live project status, backlog movement, and risks in a form that
  is easy to update between sessions.

How to use this workspace
-------------------------

Read these files in order when starting a new session:

1. :doc:`reference/session-start-checklist`;
2. :doc:`reference/handoff-summary`;
3. :doc:`reference/sources-and-authority`;
4. :doc:`reference/upstream-boundary-and-safety`;
5. :doc:`reference/session-prompts`;
6. :doc:`reference/router-scenario-matrix`;
7. :doc:`reference/operator-runbooks`;
8. :doc:`status/current-status`;
9. :doc:`status/backlog`;
10. :doc:`status/risk-register`;
11. :doc:`status/progress-log`.

Update policy
-------------

- Put enduring rules in ``reference/``.
- Put changing execution state in ``status/``.
- Do not duplicate or weaken claims from:

  - ``docs/developer/passwall2-support-matrix-and-invariants.rst``;
  - ``docs/developer/passwall2-openwisp-architecture.rst``;
  - ``docs/developer/passwall2-openwisp-implementation-plan.rst``;
  - ``docs/developer/openwisp-passwall-incident-2026-03-21.rst``.

- If a workspace note and an authoritative document conflict, update the
  workspace note to match and then decide whether the authoritative
  document also needs revision.

Current operating stance
------------------------

- Upstream base is effectively Docker OpenWISP ``25.10.2``.
- Passwall2 work lives in a separate plugin and customization overlay.
- The current safe publication boundary remains device-bound:
  ``Passwall2Profile`` -> ``get_passwall2_context()`` -> managed template.
- The repo now includes an ``M7`` precheck bundle with a router scenario
  matrix and operator runbooks, but broader readiness still depends on
  executing that bundle on representative routers.
- Baseline, rollout, router-facing API, and router package-management
  widening remain blocked until the earlier safety gates are closed.

.. toctree::
    :maxdepth: 2

    ./reference/session-start-checklist.rst
    ./reference/handoff-summary.rst
    ./reference/sources-and-authority.rst
    ./reference/upstream-boundary-and-safety.rst
    ./reference/session-prompts.rst
    ./reference/router-scenario-matrix.rst
    ./reference/operator-runbooks.rst
    ./status/current-status.rst
    ./status/backlog.rst
    ./status/progress-log.rst
    ./status/risk-register.rst
