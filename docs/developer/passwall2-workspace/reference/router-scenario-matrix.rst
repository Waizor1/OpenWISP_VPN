Router Scenario Matrix
======================

Purpose
-------

This document defines the minimum operator test matrix for the current
narrow Passwall2 / OpenWISP workflow. It is a readiness checklist, not a
claim that every scenario already passed on production routers.

Scope boundary
--------------

- current scope covers the device-bound Passwall2 configuration workflow
  only;
- current scope includes import, diff review, draft-only baseline
  materialization, staged apply, narrow explicit-list rollout execute /
  halt / resume, and recovery-history capture;
- current scope does not include fleet-wide live publication, rollback
  execution, or router-facing rollout APIs;
- current scope also includes per-device admin-triggered router package
  status refresh and upgrades through OpenWISP SSH custom commands for
  installed fixed Passwall2/Xray/sing-box package targets;
- current scope also includes explicit-list package batch refresh/upgrade
  jobs from the profile changelist for selected device profiles;
- current scope still does not include automatic stale-version detection,
  background polling, or autonomous fleet package orchestration.

Pre-flight evidence before router testing
-----------------------------------------

Run these validators before touching a real router:

- ``bash ./run-qa-checks``
- ``docker compose config``
- ``docker compose exec nginx nginx -t``
- ``docker compose exec dashboard python manage.py check``
- ``docker compose exec dashboard python manage.py test
  openwisp_vpn_plugin``
- ``python3 tests/runtests.py``

Minimum scenario set
--------------------

.. list-table::
    :header-rows: 1

    - - Scenario
      - Why it matters
      - Expected current behavior
      - Required operator evidence
    - - Existing-router takeover into draft
      - Proves safe adoption of a router that already has a live
        ``/etc/config/passwall2``.
      - Admin import stores an append-only snapshot, preserves unsupported
        raw sections, resets management back to draft-only, and surfaces
        unresolved conflicts before staged or live review.
      - Imported baseline screenshot or export, stored diff review, and a
        note confirming whether the latest snapshot stayed blocked or was
        explicitly acknowledged.
    - - Staged publication on one device
      - Proves the first router-impacting path without replacing the live
        router config.
      - The profile publishes to ``/etc/openwisp/passwall2.generated``
        only, the staged apply path records request/apply history, and
        recovery provenance is captured on success.
      - OpenWISP device status, staged apply job result, and router-side
        confirmation that only the staging file changed.
    - - Live takeover on one device after staging
      - Proves the current explicit staged-before-live workflow.
      - Live mode is allowed only after a saved staged profile plus
        explicit takeover confirmation, and it targets
        ``/etc/config/passwall2`` on that single device only.
      - Review note showing staged preview was accepted first, plus
        router-side confirmation of the resulting live config.
    - - Conflict-blocked staged/live path
      - Proves fail-closed behavior when the latest snapshot still has
        unresolved import ambiguity.
      - Staged/live remains blocked until the latest snapshot is replaced
        by a clean import or acknowledged explicitly by a staff admin with
        actor, time, and reason.
      - Admin error message, stored snapshot state, and no publish-side
        effect on the router.
    - - Device-state blocked staged apply
      - Proves that current lifecycle and config-refresh safety rules can
        stop router-side effects.
      - Apply is blocked when the device is deactivated, deactivating,
        locked, missing config state, or otherwise fails the shared
        eligibility checks.
      - Stored blocked request/apply outcome plus the exact blocking
        reason captured in admin or the DB record.
    - - Explicit-list baseline materialization into drafts
      - Proves the current ``M5`` slice stays draft-only and scoped.
      - The chosen baseline revision materializes only the narrow
        four-field subset into explicit target profile drafts, forces
        draft-only management mode, records append-only audit entries, and
        leaves out-of-scope targets unchanged.
      - Audit entries for both materialized and blocked targets plus a
        sample target profile showing draft-only outcome.
    - - Explicit-list rollout execute / halt / resume
      - Proves that the current rollout slice stays staged-only,
        sequential, and operator-controlled.
      - Execution runs staged apply jobs only, stops on the first blocked
        or error result, records per-device results, and resume retries
        from the first unfinished device after the operator clears the
        problem.
      - Rollout job state before halt, after halt, and after resume,
        including per-device result records.
    - - Recovery / rollback-preparation evidence after staged apply
      - Proves the repo stores minimal recovery provenance even though
        rollback execution is still manual.
      - Successful staged apply creates append-only recovery metadata
        linking the accepted request or apply job, rendered hash, and
        operator-facing recovery note without duplicating secret-bearing
        history.
      - Recovery record ID, linked request/apply identifiers, and the
        operator note used for later manual recovery.
    - - Explicit-list package status refresh and guarded upgrade batch
      - Proves that selected-router package operations stay operator
        triggered, reviewable, and fail closed per device.
      - Batch refresh queues append-only status snapshots for each
        selected profile, while batch upgrade queues only profiles whose
        latest status snapshot is successful, non-stale, and reports a
        supported update; blocked profiles remain recorded in per-profile
        batch results.
      - Batch job summary, at least one queued result, at least one
        blocked result if applicable, and linked command output for the
        selected routers.
    - - Delete / disable guardrails
      - Proves destructive admin actions still fail closed around active
        references.
      - Profiles, nodes, and dependent objects refuse unsafe delete or
        disable transitions when they would orphan active staged/live
        behavior.
      - Admin validation error or model validation evidence showing the
        block occurred.

Execution order
---------------

Run the matrix in this order:

1. existing-router takeover into draft;
2. conflict-blocked staged/live path;
3. staged publication on one device;
4. live takeover on one device after staging;
5. explicit-list baseline materialization into drafts;
6. explicit-list rollout execute / halt / resume;
7. recovery / rollback-preparation evidence after staged apply;
8. explicit-list package status refresh and guarded upgrade batch;
9. delete / disable guardrails;
10. device-state blocked staged apply.

Evidence threshold for stronger readiness wording
-------------------------------------------------

Do not use stronger wording than "ready for focused operator testing"
until all of the following are true:

- the pre-flight validators above are green in the current workspace;
- the scenario matrix has been executed on representative OpenWrt routers,
  not just in unit or Selenium tests;
- at least one router with an existing working Passwall2 config has been
  taken through import, staged review, and controlled live takeover;
- at least one blocked-path scenario has been exercised and documented;
- at least one rollout halt/resume cycle has been exercised and
  documented;
- the operator runbooks in
  ``docs/developer/passwall2-workspace/reference/operator-runbooks.rst``
  have been followed and corrected where reality drifted.

Important boundary
------------------

Even if every scenario above is green, that still does not justify claims
that OpenWISP in this repo provides automatic package lifecycle
management. The implemented surface is limited to per-device and
explicit-list operator-triggered ``opkg`` status-refresh and upgrade
workflows for installed Passwall2/Xray/sing-box package targets.
