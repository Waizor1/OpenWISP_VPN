Progress Log
============

Use this log for dated session continuity notes.

2026-03-23 - M4 first narrow global_other slice documented conservatively
--------------------------------------------------------------------------

Context:

- ``M3`` was already closed for the current narrowed device-bound scope, so the
  next safe step was to start ``M4`` without widening into baseline,
  fleet/cohort rollout, or API work;
- the intended first ``M4`` slice was deliberately narrow: add a managed
  ``global_other`` subset for only the highest-value per-device options while
  keeping the rest in explicit preserved-raw fallback.

What changed:

- the current per-device workflow now models
  ``global_other.auto_detection_time`` and
  ``global_other.show_node_info`` as a managed structured subset;
- import and render behavior for that subset is now reflected in the docs as a
  narrow first ``M4`` slice only;
- all other ``global_other`` keys remain explicitly documented as preserved-raw
  fallback, not broader native-like coverage.

Validation:

- wording was checked against the current repo evidence in
  ``plugins/python/openwisp_vpn_plugin/models.py``,
  ``plugins/python/openwisp_vpn_plugin/services.py``,
  ``plugins/python/openwisp_vpn_plugin/renderers/uci.py``,
  ``plugins/python/openwisp_vpn_plugin/admin.py``, and
  ``plugins/python/openwisp_vpn_plugin/tests.py``.

Posture after this slice:

- ``M4`` should be described only as started with a narrow first managed
  ``global_other`` subset;
- the device-bound publication boundary remains unchanged;
- baseline, fleet/cohort rollout, and API widening remain intentionally out of
  scope.

2026-03-23 - Conservative M3 closure slice completed for current scope
---------------------------------------------------------------------

Context:

- the remaining M3 gap for the current narrowed workflow was to make latest
  import conflicts explicitly acknowledgeable by admins, tighten sensitive
  import retention/access, close the smallest remaining silent reconcile hotspot,
  and sync stale docs without widening into baseline, rollout, or API work.

What changed:

- latest import conflicts now carry explicit admin-only acknowledgement state
  with actor, timestamp, and reason on the snapshot itself;
- shared staged/live gating now blocks only while the latest unresolved
  conflicts remain unacknowledged, and a newer conflicting import re-blocks by
  creating a fresh unacknowledged snapshot;
- new imports stop duplicating raw imported UCI into profile-level fallback
  storage, while normal admin review remains redacted-only and direct snapshot
  history access is narrowed further;
- selected-main-node reconcile ambiguity is now persisted explicitly on the
  latest snapshot instead of remaining silent when the current narrow workflow
  can continue.

Validation:

- targeted plugin tests were updated for acknowledgement state, tighter storage
  behavior, admin access narrowing, and the new explicit ambiguity record.

Posture after this slice:

- ``M3`` can now be described as closed for the current conservative,
  device-bound scope only;
- broader future conflict workflows, retention policy, and rollout-facing
  semantics remain intentionally blocked.

2026-03-23 - M3 unresolved import conflict persistence slice landed
-------------------------------------------------------------------

Context:

- M3 was already in progress with append-only snapshots and non-destructive
  reconcile foundations, so the next safe slice was to make the current narrow
  unresolved-conflict state durable and shared-gated without starting operator
  resolution workflow, retention completion, or later-phase work.

What changed:

- persisted machine-readable unresolved import conflict state on the latest
  snapshot for the current import-conflict slice;
- extended shared validation so staged/live remains blocked while those stored
  unresolved conflicts remain;
- exposed stored unresolved import conflict state read-only in the admin review
  surfaces.

Validation:

- workspace docs were updated conservatively to reflect the implemented slice;
- M3 is still in progress overall and should not be described as closed.

Open M3 gaps after this slice:

- no operator conflict-resolution workflow yet;
- retention/access policy is still not complete;
- broader reconcile ambiguity handling and precedence questions still remain.

2026-03-23 - M3 snapshot and non-destructive reconcile foundation started
--------------------------------------------------------------------------

Context:

- M2 was effectively in place for the current device-bound workflow, so the next
  safe slice was to start M3 without crossing into baseline or rollout work;
- the immediate objective was to replace delete-and-recreate import behavior
  with append-only history, redacted review output, and non-destructive
  reconcile foundations.

What changed:

- added ``Passwall2ImportSnapshot`` as append-only import history in the plugin
  layer;
- changed import flow to create history snapshots, keep raw imported UCI in the
  snapshot, and derive redacted review content plus secret markers;
- replaced child delete/recreate import with reconcile-by-``uci_name`` for
  nodes, subscriptions, and socks services, preserving unmatched existing
  managed children instead of silently deleting them;
- persisted reconcile summaries and structured import notices for operator
  review;
- updated admin review surfaces to use redacted snapshot-based review output and
  added read-only snapshot history admin exposure without raw-UCI display.

Validation:

- ``python -m compileall plugins/python/openwisp_vpn_plugin`` completed
  successfully;
- full Django/plugin tests still require Docker plus the Django runtime.

Open M3 gaps after this slice:

- no per-conflict resolution state machine yet;
- retention/access policy is still limited to the current admin-only workflow;
- broader reconcile ambiguities and managed-vs-raw precedence still need more
  explicit handling before Phase 4 or 5 can start safely.

2026-03-22 - M2 import/conflict/publish safety seam completed for current scope
---------------------------------------------------------------------------

Context:

- after the earlier management-mode seam and template/lifecycle seam landed,
  the remaining ``M2`` gap was broader import/conflict/publish safety that was
  still split across ``models.py``, ``forms.py``, ``services.py``, and
  ``admin.py``;
- the goal of this slice was to centralize the remaining router-impacting
  decision points enough that ``M3`` could become the next active gate.

What changed:

- expanded ``plugins/python/openwisp_vpn_plugin/safety.py`` with shared notice
  taxonomy and pure helpers for import conflicts and publication requirements;
- updated ``models.py``, ``forms.py``, ``services.py``, and ``admin.py`` to
  consume the shared safety seam rather than re-encoding duplicate rules and
  messages;
- changed import results to carry explicit ``warning`` and
  ``operator-action-required`` notices instead of ad hoc warning strings;
- added regression tests for the shared import-conflict and publication-policy
  helpers while preserving the existing workflow tests around staged/live,
  import, and deactivation behavior.

Validation:

- ``python -m compileall plugins/python/openwisp_vpn_plugin`` completed
  successfully;
- code review on the M2 slice reported no blocking correctness/safety issues
  after the deactivation-lock scope fix;
- full Django/plugin tests still require an environment with Docker and Django
  runtime available.

Phase posture after this slice:

- ``M2`` is effectively in place for the current device-bound workflow;
- ``M3`` is now the next safe gate because destructive import, missing history,
  and non-destructive reconcile are still unresolved.

2026-03-22 - M2 template/lifecycle safety seam extracted
--------------------------------------------------------

Context:

- ``M2`` remained the next safe implementation gate because router-impacting
  lifecycle/template decisions were still split across ``signals.py`` and
  ``template_sync.py`` even after the earlier management-mode seam landed;
- this slice stayed inside the existing device-bound publication boundary and
  did not start ``M3`` import-history work or any baseline/rollout/API work.

What changed:

- expanded ``plugins/python/openwisp_vpn_plugin/safety.py`` with shared,
  pure-policy helpers for template binding, config refresh permission,
  deactivation-lock clearing, and deactivation-lock eligibility;
- updated ``plugins/python/openwisp_vpn_plugin/template_sync.py`` and
  ``plugins/python/openwisp_vpn_plugin/signals.py`` to consume that shared seam
  instead of re-encoding the same lifecycle decisions separately;
- narrowed deactivation-lock eligibility so default disabled profiles do not set
  a stale Passwall2 lock during unrelated config deactivation;
- added regression tests for the new policy seam while keeping the existing
  integration tests for attach/detach/deactivation behavior intact;
- updated workspace status docs so the next session can see that
  template/lifecycle safety is now partly centralized, while import/conflict/
  publish safety still blocks ``M2`` closure.

Validation:

- ``python -m compileall plugins/python/openwisp_vpn_plugin`` completed
  successfully;
- full Django/plugin tests could not run in this environment because Docker and
  local Django runtime are still unavailable.

Posture after this slice:

- ``M2`` remains in progress, but the next safe ``M2`` focus is now import,
  conflict, and publish safety centralization rather than template/lifecycle
  binding rules.

2026-03-22 - M1 contract made explicit and evidence-mapped
----------------------------------------------------------

Context:

- the normative support contract already existed, but it still needed a more
  explicit ``supported`` / ``partial`` / ``preserved-raw`` / ``blocked``
  vocabulary, section-by-section classification, and clearer mapping from docs
  to repo evidence;
- this slice stayed inside ``M1`` and did not start any ``M2`` through ``M6``
  implementation work.

What changed:

- expanded ``docs/developer/passwall2-support-matrix-and-invariants.rst`` with
  acceptance-label definitions, section/workflow classification, evidence
  mapping, hotspot clarification, and explicit evidence gaps that must stay
  blocked;
- tightened the contract so preserved-raw behavior is documented as a
  fail-closed fallback, not a first-class parity claim;
- added regression assertions in ``plugins/python/openwisp_vpn_plugin/tests.py``
  for ``global_forwarding`` render/import behavior and for static default-section
  rendering so the current support claim is better backed and the remaining
  fallback behavior is classified more precisely as ``partial``;
- added fail-closed regression evidence showing that invalid import input does
  not replace existing structured child objects or stored import baseline;
- updated ``status/current-status.rst`` so future sessions can see that ``M1``
  now has explicit status vocabulary and evidence mapping.

Validation:

- wording was checked against
  ``plugins/python/openwisp_vpn_plugin/services.py``,
  ``plugins/python/openwisp_vpn_plugin/renderers/uci.py``,
  ``plugins/python/openwisp_vpn_plugin/context.py``,
  ``plugins/python/openwisp_vpn_plugin/forms.py``,
  ``plugins/python/openwisp_vpn_plugin/admin.py``,
  ``plugins/python/openwisp_vpn_plugin/safety.py``, and
  ``plugins/python/openwisp_vpn_plugin/tests.py``;
- targeted plugin tests should be run after this slice to confirm the new
  ``global_forwarding`` assertions and the unchanged existing contract.

Gate interpretation after this slice:

- ``M1`` is now more explicit about what is supported, partial,
  preserved-raw, and blocked, and it is effectively in place for the current
  documented subset;
- ``M2`` remains the next major gate because safety logic is still split even
  though the support contract is now tighter;
- ``M3`` through ``M7`` remain blocked or not ready for the same reasons already
  captured in the contract and workspace status docs.

2026-03-22 - M0 docs synced to current baseline
------------------------------------------------

Context:

- the main developer docs and startup prompt library needed small M0-only sync
  edits so they would reflect the current implemented baseline and the current
  workspace startup order more precisely;
- the goal of this slice was documentation alignment only, not any Phase 1+
  product-code work.

What changed:

- updated ``docs/index.rst`` and ``docs/developer/instructions.rst`` to state
  the current upstream base and plugin/customization boundary more explicitly;
- added explicit device-bound publication-boundary wording to the main
  developer guide;
- clarified in the main developer guide that current import is still
  destructive to structured child objects and that persisted source history is
  still limited to ``last_imported_uci``;
- aligned ``reference/session-prompts.rst`` so its general startup prompt now
  matches the workspace checklist and index ordering.

Validation:

- wording was checked against
  ``docs/developer/passwall2-support-matrix-and-invariants.rst``,
  ``docs/developer/passwall2-workspace/reference/session-start-checklist.rst``,
  ``plugins/python/openwisp_vpn_plugin/context.py``,
  ``plugins/python/openwisp_vpn_plugin/services.py``, and
  ``plugins/python/openwisp_vpn_plugin/tests.py``.

Posture after this slice:

- phase posture is unchanged: ``M0`` remains in place, ``M2`` remains in
  progress, and ``M3`` through ``M7`` remain blocked or not ready as previously
  documented.

2026-03-22 - M2 management-mode safety seam started
---------------------------------------------------

Context:

- the repository was still blocked from ``M3`` by split router-impacting safety
  rules even though ``M0`` and ``M1`` were already in place;
- the smallest safe next ``M2`` slice was to centralize management-mode
  transition safety without widening the publication boundary.

What changed:

- added ``plugins/python/openwisp_vpn_plugin/safety.py`` as a shared evaluator
  for management-mode transition outcomes;
- moved staged/live blocking rules out of form-only logic and into shared model
  plus form enforcement;
- closed the direct ``.save()`` bypass by enforcing ``full_clean()`` on
  ``Passwall2Profile.save()``;
- added regression tests proving staged-before-live and duplicate-singleton
  blocking no longer depend only on admin-form validation.

Validation:

- ``docker compose exec dashboard python manage.py test openwisp_vpn_plugin``
  passed after the slice and follow-up test additions.

Gate interpretation after this slice:

- ``M2`` is now in progress with one shared safety seam landed;
- ``M3`` is still blocked because import remains destructive and there is still
  no snapshot/history, non-destructive reconcile model, or secret-handling
  storage policy;
- next safe ``M2`` work remains import/conflict/template/lifecycle safety
  centralization rather than baseline, rollout, or API work.

2026-03-21 - Workspace initialized
----------------------------------

Context:

- The repository already had authoritative Passwall2 developer docs covering
  the incident, support matrix and invariants, target architecture, and phased
  implementation plan.
- A separate in-repo workspace was requested so the user and future agent
  sessions can monitor development in detail and restart safely.

What was added:

- ``docs/developer/passwall2-workspace/index.rst`` as the landing page;
- ``reference/`` pages for source authority, upstream boundary, and session
  startup rules;
- ``status/`` pages for current status, backlog, progress tracking, and risk
  tracking;
- docs navigation links from ``docs/developer/instructions.rst`` and
  ``docs/index.rst``.

Why it was done this way:

- the workspace is detailed enough for continuity, but it avoids becoming a
  second architecture contract;
- authoritative truth remains in the existing Passwall2 developer docs;
- mutable status information is isolated from normative safety guidance.

Current interpretation captured for future sessions:

- upstream base is effectively Docker OpenWISP ``24.11.2`` with a separate
  plugin/customization overlay;
- the safe publication boundary is still device-bound;
- safe order remains support matrix -> centralized safety services -> import
  history/non-destructive reconcile -> per-device UI expansion -> baseline
  materialization -> rollout/apply/rollback -> validation;
- major active risks remain destructive import, split safety logic, raw-section
  precedence, secret handling, bulk side effects, and rollback/history gaps.

Suggested next documentation maintenance move:

- keep ``status/current-status.rst`` and ``status/backlog.rst`` updated whenever
  the project clears a gate or reorders work.
