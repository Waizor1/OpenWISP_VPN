Session Prompt Library
======================

This page stores reusable session prompts for gradual Passwall2 / OpenWISP
work inside this repository.

How to use these prompts
------------------------

- Start with the general startup prompt at the beginning of a new session.
- Then use the single phase prompt that matches the next safe milestone.
- Use the phase-gate review prompt before claiming a phase is complete or
  before starting the next blocked phase.
- Keep these prompts aligned with the authoritative docs in
  ``docs/developer/``. They are working aids, not a second source of
  truth.

General Startup Prompt
----------------------

.. code-block:: text

    You are continuing Passwall2 / OpenWISP work in:
    C:\Users\user\Documents\OpenWISP_VPN

    Start by reading, in this order:
    1. docs/developer/passwall2-workspace/reference/session-start-checklist.rst
    2. docs/developer/passwall2-workspace/reference/handoff-summary.rst
    3. docs/developer/passwall2-workspace/reference/sources-and-authority.rst
    4. docs/developer/passwall2-workspace/reference/upstream-boundary-and-safety.rst
    5. docs/developer/passwall2-workspace/reference/session-prompts.rst
    6. docs/developer/passwall2-workspace/reference/router-scenario-matrix.rst
    7. docs/developer/passwall2-workspace/reference/operator-runbooks.rst
    8. docs/developer/passwall2-workspace/status/current-status.rst
    9. docs/developer/passwall2-workspace/status/backlog.rst
    10. docs/developer/passwall2-workspace/status/risk-register.rst
    11. docs/developer/passwall2-workspace/status/progress-log.rst
    12. docs/developer/passwall2-support-matrix-and-invariants.rst
    13. docs/developer/passwall2-openwisp-implementation-plan.rst

    Then restate the current safe posture before doing any work:
    - upstream base is docker-openwisp 24.11.2;
    - custom Passwall2 work must stay in the plugin/customization layer;
    - the current safe publication boundary remains device-bound:
      Passwall2Profile -> get_passwall2_context() -> managed template;
    - baseline, rollout, and router-facing API work remain gated until earlier
      phases close;
    - router package upgrades for Passwall2/Xray/sing-box are not implemented
      in the current admin surface;
    - imported router state and preserved raw UCI must be treated as sensitive and
      fail-closed.

    After reading, provide:
    - the current milestone/phase posture from M0-M7;
    - what is safe to work on next;
    - what remains blocked and why;
    - the smallest safe next step for this session;
    - any repo/docs/code evidence you relied on.

Phase 0 Prompt - Documentation Sync
-----------------------------------

.. code-block:: text

    Work only on Phase 0 (M0) for Passwall2 / OpenWISP in this repo.

    Goal:
    - keep docs aligned with the current implemented baseline without overstating
      support or safety.

    Mandatory guardrails:
    - upstream base stays docker-openwisp 24.11.2;
    - custom work stays in the plugin/customization layer;
    - do not describe target architecture as already implemented;
    - do not weaken the device-bound publication boundary;
    - do not imply baseline, rollout, or API work is unblocked.

    Focus only on:
    - syncing docs with real code/tests;
    - clarifying implemented behavior vs planned work vs blocked work;
    - improving workspace/session continuity docs.

    Explicitly avoid:
    - product-code changes unless they are strictly required to correct a docs
      contradiction backed by current repo evidence;
    - any Phase 1+ implementation work.

    Return:
    - files reviewed;
    - docs inconsistencies found;
    - exact edits proposed or made;
    - verification of alignment with authoritative docs.

Phase 1 Prompt - Support Matrix and Invariants
----------------------------------------------

.. code-block:: text

    Work only on Phase 1 (M1) for Passwall2 / OpenWISP in this repo.

    Goal:
    - make support claims, invariants, and blocked areas explicit and test-backed.

    Mandatory guardrails:
    - upstream base stays docker-openwisp 24.11.2;
    - custom work stays in the plugin/customization layer;
    - preserve the device-bound publication boundary;
    - do not start centralized rollout, baseline materialization, or API surface
      expansion while defining the contract.

    Focus on:
    - supported / partial / preserved-raw / blocked classification;
    - invariants for import, rendering, publication, lifecycle, and secrets;
    - evidence mapping from docs to code/tests;
    - hotspot inventory for later safety work.

    Stop if:
    - the work would require Phase 2, 3, 5, or 6 behavior to already exist.

    Return:
    - updated contract decisions;
    - missing evidence or tests;
    - any ambiguities that must stay blocked.

Phase 2 Prompt - Centralized Safety Services
--------------------------------------------

.. code-block:: text

    Work only on Phase 2 (M2) for Passwall2 / OpenWISP in this repo.

    Goal:
    - move router-impacting safety rules into reusable domain/service boundaries
      instead of relying on scattered admin-only enforcement.

    Mandatory guardrails:
    - upstream base stays docker-openwisp 24.11.2;
    - custom work stays in the plugin/customization layer;
    - preserve the current device-bound publication boundary;
    - do not widen router impact, introduce bulk publication, or expose new API
      entry points.

    Focus on:
    - import/publish/conflict/template safety contracts;
    - consistent blocked / warning / operator-action-required states;
    - reducing safety logic split across services, forms, admin, signals, and
      template sync;
    - tests that prove safety rules no longer depend only on the admin UI.

    Explicitly avoid:
    - baseline fan-out logic;
    - rollout/apply/rollback orchestration;
    - public or semi-public router-facing API work.

    Return:
    - boundaries consolidated;
    - remaining scattered rules;
    - tests added or still missing;
    - blockers before Phase 3 can start.

Phase 3 Prompt - Import Snapshot/History and Non-Destructive Reconcile
----------------------------------------------------------------------

.. code-block:: text

    Work only on Phase 3 (M3) for Passwall2 / OpenWISP in this repo.

    Goal:
    - replace destructive import behavior with reviewable snapshot/history and
      non-destructive reconcile semantics.

    Mandatory guardrails:
    - upstream base stays docker-openwisp 24.11.2;
    - custom work stays in the plugin/customization layer;
    - preserve the device-bound publication boundary;
    - imported router state, secrets, and preserved raw UCI must remain
      fail-closed.

    Focus on:
    - snapshot/history persistence for imported state;
    - managed-child reconcile without silent destructive replacement;
    - conflict classification and operator review workflow;
    - redaction, access, and retention rules for sensitive imported data.

    Explicitly avoid:
    - baseline materialization;
    - rollout/apply/rollback orchestration;
    - claims of safe rollback beyond stored history.

    Return:
    - import/reconcile design or implementation progress;
    - unresolved ambiguity cases;
    - secret-handling decisions;
    - blockers before Phase 4 or 5 can start safely.

Phase 4 Prompt - Per-Device Native-Like UI Expansion
----------------------------------------------------

.. code-block:: text

    Work only on Phase 4 (M4) for Passwall2 / OpenWISP in this repo.

    Precondition:
    - confirm Phase 2 and Phase 3 gates are actually closed enough in repo
      evidence before doing UI expansion work.

    Goal:
    - expand the per-device Passwall2 UI progressively without bypassing the
      existing device-bound review path.

    Mandatory guardrails:
    - upstream base stays docker-openwisp 24.11.2;
    - custom work stays in the plugin/customization layer;
    - preserve Passwall2Profile -> get_passwall2_context() -> managed template as
      the last reviewable publication boundary;
    - unsupported or version-specific areas must stay in explicit fallback paths.

    Focus on:
    - highest-value supported Passwall2 surfaces first;
    - support-matrix-backed UI/model expansion;
    - clear supported / partial / preserved-raw / blocked behavior;
    - tests proving UI convenience does not become a safety shortcut.

    Stop if:
    - the work pressures the repo toward baseline publication, fleet behavior, or
      API widening.

    Return:
    - surfaces expanded;
    - fallback surfaces kept raw;
    - evidence that the device-bound boundary still holds.

Phase 5 Prompt - Baseline Materialization into Device Drafts
------------------------------------------------------------

.. code-block:: text

    Work only on Phase 5 (M5) for Passwall2 / OpenWISP in this repo.

    Precondition:
    - confirm, with repo evidence, that earlier gates are closed enough for safe
      baseline work. If not, stop and report blockers instead of proceeding.

    Goal:
    - add a reusable baseline concept that materializes into per-device drafts
      without bypassing the current device-bound publication boundary.

    Mandatory guardrails:
    - upstream base stays docker-openwisp 24.11.2;
    - custom work stays in the plugin/customization layer;
    - no direct live publication from a shared or baseline layer;
    - baseline defaults, cohort adjustments, device overrides, and preserved raw
      content must have explicit precedence rules.

     Focus on:
     - baseline revision architecture;
     - device-draft materialization rules;
     - scope/targeting rules for shared or organization use;
     - tests preventing baseline work from bypassing existing device safeguards.

     Design-only contract for blocked repo posture:
     - if earlier gates are not closed enough for runtime work, stop and keep the
       session design-only;
     - add explicit precedence rules:
       baseline defaults -> cohort adjustments -> device overrides ->
       device-local preserved raw content only as local fallback/review input;
     - forbid imported secrets, raw imported UCI, unresolved conflicts, and
       device-local preserved raw content from any future shared baseline
       revision;
     - any future baseline may materialize only into device drafts and may never
       publish directly to staged/live routers;
     - keep Phase 6 blocked while M5 lacks runtime implementation proven by repo
       evidence.

     Explicitly avoid:
     - direct multi-device live writes;
     - rollout/apply job orchestration;
     - router-facing rollout APIs.

    Return:
    - baseline-to-device design or implementation progress;
    - precedence decisions;
    - remaining blockers before Phase 6 can start.

Phase 6 Prompt - Rollout, Apply, Live, and Rollback Orchestration
-----------------------------------------------------------------

.. code-block:: text

    Work only on Phase 6 (M6) for Passwall2 / OpenWISP in this repo.

    Precondition:
    - confirm, with repo evidence, that baseline-to-device materialization and
      earlier safety gates are ready. If not, stop and report blockers.

    Goal:
    - make staging, apply, live takeover, and rollback an explicit, auditable,
      device-safe operational workflow.

    Mandatory guardrails:
    - upstream base stays docker-openwisp 24.11.2;
    - custom work stays in the plugin/customization layer;
    - preserve the device-level publish gate even during rollout;
    - no fleet-wide live shortcut;
    - do not claim rollback strength beyond the actual stored history and tested
      restore path.

    Focus on:
    - apply-job model and status reporting;
    - cohort rollout model with halt/resume/failure semantics;
    - rollback snapshot strategy and operator workflow;
    - coordination between OpenWISP config state, staged Passwall2 files, and live
      replacement.

    Return:
    - orchestration model or implementation progress;
    - operator-visible states and stop conditions;
    - remaining validation gaps before operational-readiness claims.

Phase-Gate Review Prompt
------------------------

.. code-block:: text

    Review whether the current Passwall2 / OpenWISP work is genuinely ready to
    move from the current phase to the next phase.

    Required inputs:
    - current repo code and tests;
    - docs/developer/passwall2-support-matrix-and-invariants.rst;
    - docs/developer/passwall2-openwisp-architecture.rst;
    - docs/developer/passwall2-openwisp-implementation-plan.rst;
    - docs/developer/passwall2-workspace/reference/handoff-summary.rst;
    - docs/developer/passwall2-workspace/status/current-status.rst;
    - docs/developer/passwall2-workspace/status/backlog.rst;
    - docs/developer/passwall2-workspace/status/risk-register.rst;
    - docs/developer/passwall2-workspace/status/progress-log.rst.

    Review rules:
    - fail closed if evidence is missing or contradictory;
    - do not treat plans as completed implementation;
    - do not allow baseline, rollout, or API work to advance early;
    - preserve upstream base assumptions and plugin/customization boundaries;
    - preserve the device-bound publication boundary.

    Output format:
    - current phase assessed;
    - gate decision: ready / not ready / partially ready;
    - concrete evidence that the exit criteria are met or not met;
    - unresolved risks and blockers;
    - exact next safe actions;
    - whether status docs should be updated before the next session.
