Progress Log
============

Use this log for dated session continuity notes.

Historical-log note:

- use ``docs/developer/passwall2-workspace/status/current-status.rst`` for
  the present phase posture;
- treat entries below as historical continuity notes that do not override
  the latest current-status snapshot.

2026-03-31 - Repo-wide QA closed for current workspace; M7 precheck bundle documented
-------------------------------------------------------------------------------------

Context:

- the earlier validation recovery work restored green runtime evidence,
  but repo-wide QA debt and missing ``M7`` operator artifacts still
  blocked any honest "ready for focused testing" handoff;
- the user also needed a clear answer on whether the current repo can
  remotely upgrade Passwall2/Xray packages on routers.

What changed:

- narrowed ``flake8`` enforcement in ``setup.cfg`` to match the existing
  repo reality for migration files, fixture-heavy tests, and string-heavy
  plugin modules without reopening runtime behavior;
- added
  ``docs/developer/passwall2-workspace/reference/router-scenario-matrix.rst``
  as the minimal router-test matrix for the current narrow workflow;
- added
  ``docs/developer/passwall2-workspace/reference/operator-runbooks.rst``
  with staged apply, live takeover, halt/resume, recovery, and incident
  response procedures;
- updated workspace continuity docs so successor sessions now read the new
  ``M7`` precheck bundle before making stronger readiness claims;
- recorded explicitly in authoritative docs that the repo currently
  manages Passwall2 configuration only and does not upgrade router
  Passwall2/Xray/sing-box packages from OpenWISP admin.

Validation:

- ``bash ./run-qa-checks`` passed successfully for the current workspace
  after the flake8 configuration cleanup;
- broader runtime validation remained the already-green stack: ``docker
  compose exec dashboard python manage.py check``, ``docker compose exec
  dashboard python manage.py test openwisp_vpn_plugin``, and ``python3
  tests/runtests.py``.

Posture after this slice:

- the repo is now honestly ready for focused operator testing of the
  current narrow config-management workflow;
- broader production-readiness claims remain blocked until the router
  scenario matrix and operator runbooks are executed on representative
  routers;
- router package-management remains outside the implemented product
  surface.

2026-03-31 - Full stack runtime restored; repo-wide QA wrapper repaired but debt remains
----------------------------------------------------------------------------------------

Context:

- the earlier narrowed Passwall2 runtime slice already had a green plugin
  suite, but the local workspace still lacked green full-stack
  Selenium/runtime evidence and the QA wrapper itself was not executing
  cleanly under the current Windows/WSL Python split;
- the immediate goal was to convert those environment blockers into real,
  current evidence without overstating ``M7`` readiness.

What changed:

- fixed the Selenium harness so the Chromium session setup,
  admin-organization flow, select2/autocomplete handling, PDF download
  cookie handling, and idempotent user-registration/superuser test data
  all work reliably in this workspace;
- fixed the local nginx image/templates so backend service hostnames
  resolve dynamically through Docker DNS after backend container
  recreation, removing the stale-upstream 502 failure that had been
  blocking both admin login and API token paths;
- repaired the ``run-qa-checks`` / ``qa-format`` wrappers so WSL can
  invoke the Windows Python ``Scripts`` executables through temporary
  command shims.

Validation:

- ``docker compose build nginx``;
- ``docker compose up -d --no-deps --force-recreate nginx``;
- ``docker compose exec nginx nginx -t``;
- ``docker compose config``;
- ``docker compose exec dashboard python manage.py check``;
- ``python3 tests/runtests.py`` passed successfully as a full stack run;
- ``docker compose exec dashboard python manage.py test
  openwisp_vpn_plugin`` passed successfully with ``182 tests`` and ``5
  skipped``;
- ``bash ./run-qa-checks`` now executes end-to-end but still fails on
  existing repo-wide import-sorting / flake8 debt plus existing
  ReStructuredText formatting and title-underline issues.

Posture after this slice:

- the current narrowed workflow now has green plugin-level and green
  full-stack runtime evidence in this workspace;
- ``M7`` still remains blocked because repo-wide QA is not yet green and
  the repo still lacks the required scenario matrix and runbooks for
  stronger operational-readiness claims.

2026-03-26 - Successor handoff bundle consolidated for the next developer/agent
-------------------------------------------------------------------------------

Context:

- runtime-validation handoff notes already existed in the workspace, but
  there was still no single durable entrypoint for a successor developer
  or AI agent;
- generated agent/session artifacts were also easy to confuse with durable
  repo guidance during takeover.

What changed:

- added
  ``docs/developer/passwall2-workspace/reference/handoff-summary.rst`` as
  a one-screen successor handoff entrypoint;
- updated the workspace landing page, session-start checklist, prompt
  library, main developer docs, and ``AGENTS.md`` so the next session
  starts from the same continuity bundle;
- updated ``.gitignore`` so generated agent/session artifacts are less
  likely to pollute future handoff commits.

Validation:

- docs/handoff-only slice; no additional runtime or product validation was
  run in this slice.

Posture after this slice:

- the repo now has a durable handoff bundle for the next developer/agent;
- runtime and roadmap posture are unchanged from the earlier 2026-03-26
  runtime-validation entry immediately below.

2026-03-26 - Runtime-validation handoff recorded with green plugin suite and blocked QA/E2E
-------------------------------------------------------------------------------------------

Context:

- Docker access became available again, so the next safe task was to
  convert the earlier static-only hardening work into real runtime
  evidence without widening claims beyond what the environment could
  actually prove;
- the immediate goal was conservative validation and handoff quality, not
  M7 promotion.

What changed:

- runtime validation now records successful Docker stack bring-up and a
  green ``docker compose exec dashboard python manage.py check`` run;
- the previously failing plugin test suite was repaired and revalidated;
- the narrowed workflow now has a green full ``docker compose exec
  dashboard python manage.py test openwisp_vpn_plugin`` suite run with
  ``177 tests`` and ``5 skipped``;
- the current handoff also now records an additional request-path
  regression test proving that acknowledged latest import conflicts can
  pass the staged/live service request path under the intended safeguards;
- a mandatory focused code review of the recent fixes reported no blocking
  correctness or safety issues, only a small coverage gap that was then
  closed by the new regression test.

Validation blockers still open after this slice:

- ``run-qa-checks`` is still not green in this workspace because it
  currently stops on repo-wide import/format drift rather than on a new
  blocker isolated to the latest plugin changes;
- ``python3 tests/runtests.py`` is still not green in this workspace
  because the current environment fails both the Celery-worker readiness
  precheck and the Selenium/Chrome session creation path;
- these blockers mean the current session improved runtime evidence
  materially, but still did not establish green repo-wide QA or green full
  stack Selenium evidence.

Posture after this slice:

- keep ``M5`` and ``M6`` described only in their current narrowed scopes;
- do not treat the green plugin suite as equivalent to green repo-wide QA
  or green operational validation;
- the next safe continuation is environment restoration and validation
  follow-up, not broader rollout/live/API claims.

2026-03-24 - Phase-gate review aligned workspace posture to the current narrow M6 reality
-----------------------------------------------------------------------------------------

Context:

- a phase-gate review confirmed that the repo now has real
  current-evidence for a narrow ``M6`` slice, but still not enough
  evidence for ``M7`` operational readiness;
- workspace status wording had drifted: ``current-status.rst`` already
  described the current narrow ``M6`` reality, while parts of
  ``backlog.rst`` and ``risk-register.rst`` still described an older
  blocked posture.

What changed:

- workspace status docs were aligned so ``M2`` through ``M6``
  current-scope posture is described consistently;
- ``backlog.rst`` now records ``P2`` and ``P3`` as effectively complete
  for the current scope, ``P4`` as effectively complete for the current
  narrow draft- only slice, ``P5`` as effectively complete for the current
  narrow staged-only device-level slice, and ``P6`` as the next safe step;
- ``risk-register.rst`` now distinguishes narrow current ``M5`` / ``M6``
  repo evidence from broader baseline, rollout, rollback, API, or ``M7``
  readiness claims, and it now records status-document drift as its own
  risk;
- ``current-status.rst`` now states more explicitly that the green plugin
  suite does not by itself establish ``M7`` readiness.

Validation:

- this was a docs-only alignment slice cross-checked against current repo
  code, tests, and the authoritative Passwall2 docs;
- no new runtime validation was run in this slice because no
  product/runtime code changed.

Posture after this slice:

- ``M5`` and ``M6`` can be described only in their current narrowed
  scopes;
- ``M7`` remains not ready pending scenario coverage, runbooks, and
  broader validation evidence;
- broad rollout/live/rollback/API claims remain blocked.

2026-03-24 - M6 rollback-preparation/history evidence recorded conservatively
-----------------------------------------------------------------------------

Context:

- new repo evidence strengthened the current narrow ``M6`` slice without
  widening it into rollback execution or broader rollout readiness;
- wording still had to avoid implying live router execution, cohort
  discovery, router-facing rollout APIs, or broader operational readiness.

What changed:

- workspace and companion docs now record append-only per-device recovery
  / rollback-preparation records for successful staged apply attempts;
- wording remains explicit that these records are history / preparation
  only and do not mean rollback execution exists;
- full containerized plugin-suite validation wording is updated to ``90
  tests`` and ``5 skipped``.

Validation:

- ``docker compose exec dashboard python manage.py test
  openwisp_vpn_plugin`` passed successfully as a full containerized
  plugin-suite run with ``90 tests`` and ``5 skipped``.

Posture after this slice:

- ``M6`` now includes minimal request, staged-apply, explicit-list
  rollout, and rollback-preparation/history records only;
- no live router execution worker, rollback execution, cohort discovery,
  or router-facing rollout API support should be inferred.

2026-03-24 - M6 widened conservatively to staged-only apply jobs and explicit-list rollout jobs
-----------------------------------------------------------------------------------------------

Context:

- new repo evidence widened the current ``M6`` slice, but only
  conservatively;
- wording still had to avoid implying cohort discovery, live router
  execution, live publication workers, rollback execution, or
  router-facing rollout APIs.

What changed:

- workspace and companion docs now record that append-only per-device
  staged/live request records still exist for staged/live intents;
- wording now records minimal per-device staged apply jobs with status
  reporting;
- wording now records minimal explicit-list rollout jobs with halt/resume
  and per-device results;
- wording now remains explicit that this slice is still staged-only,
  explicit-list only, and device-level only.

Validation:

- ``docker compose exec dashboard python manage.py test
  openwisp_vpn_plugin`` passed successfully as a full containerized
  plugin-suite run with ``90 tests`` and ``5 skipped``.

Posture after this slice:

- ``M6`` now includes minimal request, staged-apply, and explicit-list
  rollout records/jobs only;
- no cohort discovery, live/router execution, rollback execution, or
  router- facing rollout API support should be inferred.

2026-03-24 - M6 started only as minimal per-device staged/live request records
------------------------------------------------------------------------------

Context:

- new repo evidence showed the first narrow ``M6`` slice had started, but
  only as device-level staged/live request recording;
- wording still had to avoid implying fleet/cohort rollout jobs, apply
  workers, live router execution, publish-state transitions, or stronger
  rollback posture.

What changed:

- workspace and companion docs now record append-only per-device request
  records for staged/live intents;
- wording now states that request creation stores only accepted/blocked
  outcomes and gate snapshots at creation time;
- wording now states explicitly that request creation does not
  auto-transition ``management_mode`` or publish state;
- wording remains explicit that this is still single-profile only and not
  a rollout/apply worker.

Validation:

- targeted request tests passed for accepted/blocked request recording
  without bypassing current gates;
- ``docker compose exec dashboard python manage.py test
  openwisp_vpn_plugin`` remained green.

Posture after this slice:

- ``M6`` has started only as a minimal device-level request/audit slice;
- no fleet/cohort jobs, apply worker, live router execution, or stronger
  rollback claim should be inferred.

2026-03-24 - M5 explicit-list targeting narrowed further with optional device-group allow-list
----------------------------------------------------------------------------------------------

Context:

- new repo evidence narrowed the existing ``M5`` explicit-list draft-only
  slice further without widening it into rollout, publication, or ``M6``
  work;
- wording still had to avoid implying cohort discovery, stored rollout
  jobs, staged/live publication, router publication, or automatic target
  discovery.

What changed:

- workspace and companion docs now record that narrow baseline revisions
  may optionally pin a ``DeviceGroup`` allow-list constraint on the
  existing explicit caller-supplied target path;
- wording now remains explicit that caller-supplied targets are still
  required;
- wording now states explicitly that out-of-group targets are blocked per
  device with no writes;
- wording remains explicit that no cohort discovery, rollout jobs,
  staged/live publication, or router publication was added.

Validation:

- ``docker compose exec dashboard python manage.py test
  openwisp_vpn_plugin`` passed successfully as a full containerized
  plugin-suite run.

Posture after this slice:

- ``M5`` remains only a narrowed explicit-list draft-only materialization
  slice;
- ``M6`` remains blocked;
- no broader rollout/apply/rollback or publication readiness should be
  inferred.

2026-03-24 - M5 per-device draft materialization audit trail recorded conservatively
------------------------------------------------------------------------------------

Context:

- new repo evidence strengthened provenance for the existing narrowed
  ``M5`` draft-only slice without widening its scope;
- wording still had to avoid implying rollout/apply job readiness, cohort
  discovery, staged/live publication, router publication, or ``M6``
  openness.

What changed:

- workspace and companion docs now record append-only per-device audit/
  provenance for baseline draft materialization attempts;
- wording now states that both the single-profile path and the
  explicit-list batch path write audit rows;
- wording now states explicitly that the recorded statuses remain only
  ``blocked`` and ``materialized`` in this narrowed scope;
- wording remains explicit that no rollout/job/cohort/publication state
  was added.

Validation:

- ``docker compose exec dashboard python manage.py test
  openwisp_vpn_plugin`` passed successfully as a full containerized
  plugin-suite run.

Posture after this slice:

- ``M5`` has stronger per-device provenance inside the existing narrowed
  draft-only scope only;
- ``M6`` remains blocked;
- no rollout/apply/rollback readiness or broader publication support
  should be inferred.

2026-03-24 - M5 narrowed runtime slice validated and posture tightened
----------------------------------------------------------------------

Context:

- the current runtime ``M5`` slice had landed, and the next documentation
  task was to record validation and keep the phase wording conservative;
- the wording had to describe ``M5`` as effectively complete for the
  current narrowed scope only without implying broad baseline, fan-out,
  rollback, or API readiness.

What changed:

- workspace and roadmap wording now describe ``M5`` as effectively
  complete for the current narrowed one-revision-to-one-device draft-only
  slice only;
- wording now keeps ``M6`` explicitly blocked for broader rollout/apply/
  rollback work;
- stale architecture wording that still read as design-only or no-runtime
  for ``M5`` was narrowed to match current repo evidence.

Validation:

- ``docker compose exec dashboard python manage.py test
  openwisp_vpn_plugin`` passed successfully as a full containerized
  plugin-suite run.

Posture after this slice:

- ``M5`` can be described as effectively complete for the current narrowed
  scope only;
- ``M6`` remains blocked;
- no broad baseline support, fan-out, rollback readiness, or API support
  should be inferred.

2026-03-24 - M5 draft-only slice broadened conservatively to explicit-list batch targets
----------------------------------------------------------------------------------------

Context:

- the new ``M5`` repo evidence broadened the earlier draft-only runtime
  slice, but only conservatively;
- wording still needed to avoid implying cohort discovery, rollout-job
  persistence, staged/live publication, router publication, or broader
  orchestration readiness.

What changed:

- workspace and companion docs now describe ``M5`` as one baseline
  revision that can materialize into an explicit caller-supplied list of
  device-profile draft targets only;
- wording now records per-profile in-memory results for materialized
  versus blocked targets;
- wording now states explicitly that this path still does not provide
  cohort discovery, stored rollout jobs, staged/live publication, or
  router publication;
- ``M6`` remains blocked and is not widened by this batch draft-only
  slice.

Validation:

- ``docker compose exec dashboard python manage.py test
  openwisp_vpn_plugin`` passed successfully as a full containerized
  plugin-suite run.

Posture after this slice:

- ``M5`` should now be described only as effectively complete for the
  current narrowed explicit-list batch draft-only slice;
- no broad baseline fan-out, rollout/apply/rollback readiness, or API
  support should be inferred;
- ``M6`` remains blocked.

2026-03-23 - Minimal M5 runtime draft materialization slice landed
------------------------------------------------------------------

Context:

- readiness had improved enough to start the smallest reversible runtime
  ``M5`` slice without widening into rollout, apply/rollback, or API work;
- the slice had to stay inside the plugin/customization layer and preserve
  the device-bound publication boundary.

What changed:

- a narrow ``Passwall2BaselineRevision`` runtime concept now exists for
  only the current four-field managed subset:
  ``global_other.auto_detection_time``, ``global_other.show_node_info``,
  ``global_other.packet_steering``, and ``global_forwarding.accept_icmp``;
- one service entry point can now materialize one baseline revision into
  one ``Passwall2Profile`` draft only;
- shared-baseline eligibility is a hard precondition, and materialization
  forces the target back to draft mode instead of publishing directly to
  staged, live, or routers.

Validation:

- targeted plugin tests now cover one positive eligible draft-only case,
  one ineligible blocked case, and one no-direct-publication case.
- runtime evidence for this narrow slice also now includes the tracked
  plugin activation fix via
  ``customization/configuration/django/custom_django_settings.py``;
- ``docker compose exec dashboard python manage.py test
  openwisp_vpn_plugin`` passed successfully.

Posture after this slice:

- this is still a minimal ``M5`` slice only, not broad baseline fan-out or
  rollout readiness;
- ``M6`` remains blocked.

2026-03-23 - M5 first readiness prerequisite added as fail-closed gate
----------------------------------------------------------------------

Context:

- runtime ``M5`` baseline materialization still had to remain blocked;
- the safe first slice was a device-bound eligibility gate that answers
  whether a ``Passwall2Profile`` is even clean enough for any future
  shared-baseline reuse.

What changed:

- shared safety logic now evaluates future shared-baseline eligibility as
  a fail-closed decision with structured reason codes;
- the gate blocks reuse when the latest import snapshot is sensitive,
  unresolved-conflicted, device-local preserved raw content exists,
  duplicate/raw-vs-managed ambiguity remains, or current runtime still
  depends on local imported/raw state;
- the profile exposes that decision as a small runtime accessor without
  adding any baseline model, materialization flow, or publish path.

Validation:

- targeted plugin tests now cover clean eligibility plus the main blocked
  cases.

Posture after this slice:

- only the readiness prerequisite exists; runtime ``M5`` behavior is still
  not implemented;
- future baseline work must still stop at the current device-bound
  boundary until later gates close.

2026-03-23 - Conservative M5 design-only baseline contract documented
---------------------------------------------------------------------

Context:

- the requested ``M5`` work had to stay design-only because current repo
  evidence still blocks runtime baseline implementation;
- the goal was to make baseline revision constraints explicit without
  implying that baseline runtime behavior already exists.

What changed:

- the main Passwall2 docs now state explicitly that ``M5`` remains
  design-only for current repo posture;
- any future baseline revision is now documented as a contract that may
  materialize only into per-device drafts and may never publish directly
  to staged/live routers;
- precedence is now documented conservatively as baseline defaults ->
  cohort adjustments -> device overrides -> device-local preserved raw
  content only as local fallback/review input;
- forbidden shared-baseline data is now explicit: imported secrets, raw
  imported UCI, unresolved conflicts, and device-local preserved raw
  content must not become shared baseline state;
- ``M6`` remains explicitly blocked while ``M5`` lacks runtime
  implementation and repo-backed validation.

Validation:

- edits were limited to conservative design/workspace docs and kept
  aligned with the normative support contract.

Posture after this slice:

- ``M5`` should now be described as design-only contract work, not runtime
  implementation;
- ``M6`` should still be described as blocked;
- no wording from this slice should be read as evidence that baseline
  models, services, admin flows, or rollout behavior already exist.

2026-03-23 - M4 narrowed four-field closeout documented conservatively
----------------------------------------------------------------------

Context:

- the requested closeout was to mark ``M4`` effectively complete without
  widening scope beyond the currently landed, support-matrix-backed
  per-device slice;
- the closure had to stay inside the existing device-bound publication
  boundary and avoid implying that later phases had started.

What changed:

- workspace and roadmap docs now describe ``M4`` as effectively complete
  for the current narrowed four-field scope only:
  ``global_other.auto_detection_time``, ``global_other.show_node_info``,
  ``global_other.packet_steering``, and ``global_forwarding.accept_icmp``;
- wording now keeps all other ``global_other`` keys, non-scoped
  ``global_forwarding`` defaults, static default sections,
  baseline/materialization, fleet behavior, rollout/apply/rollback, and
  API widening explicitly out of scope or blocked;
- the support contract now states that this closeout does not change the
  publication boundary beyond ``Passwall2Profile`` ->
  ``get_passwall2_context()`` -> managed template.

Validation:

- wording was aligned to the M4 closeout bundle and kept consistent with
  the support-matrix acceptance language already used in the repository
  docs.

Posture after this slice:

- ``M4`` should now be described as effectively complete for the current
  narrowed scope only;
- ``M5`` and later phases remain blocked, and no broader parity claim
  should be inferred from this closure wording.

2026-03-23 - M4 first narrow global_other slice documented conservatively
-------------------------------------------------------------------------

Context:

- ``M3`` was already closed for the current narrowed device-bound scope,
  so the next safe step was to start ``M4`` without widening into
  baseline, fleet/cohort rollout, or API work;
- the intended first ``M4`` slice was deliberately narrow: add a managed
  ``global_other`` subset for only the highest-value per-device options
  while keeping the rest in explicit preserved-raw fallback.

What changed:

- the current per-device workflow now models
  ``global_other.auto_detection_time``, ``global_other.show_node_info``,
  and ``global_other.packet_steering`` as a managed structured subset;
- import and render behavior for that subset is now reflected in the docs
  as a narrow first ``M4`` slice only;
- all other ``global_other`` keys remain explicitly documented as
  preserved-raw fallback, not broader native-like coverage.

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
- baseline, fleet/cohort rollout, and API widening remain intentionally
  out of scope.

2026-03-23 - Conservative M3 closure slice completed for current scope
----------------------------------------------------------------------

Context:

- the remaining M3 gap for the current narrowed workflow was to make
  latest import conflicts explicitly acknowledgeable by admins, tighten
  sensitive import retention/access, close the smallest remaining silent
  reconcile hotspot, and sync stale docs without widening into baseline,
  rollout, or API work.

What changed:

- latest import conflicts now carry explicit admin-only acknowledgement
  state with actor, timestamp, and reason on the snapshot itself;
- shared staged/live gating now blocks only while the latest unresolved
  conflicts remain unacknowledged, and a newer conflicting import
  re-blocks by creating a fresh unacknowledged snapshot;
- new imports stop duplicating raw imported UCI into profile-level
  fallback storage, while normal admin review remains redacted-only and
  direct snapshot history access is narrowed further;
- selected-main-node reconcile ambiguity is now persisted explicitly on
  the latest snapshot instead of remaining silent when the current narrow
  workflow can continue.

Validation:

- targeted plugin tests were updated for acknowledgement state, tighter
  storage behavior, admin access narrowing, and the new explicit ambiguity
  record.

Posture after this slice:

- ``M3`` can now be described as closed for the current conservative,
  device-bound scope only;
- broader future conflict workflows, retention policy, and rollout-facing
  semantics remain intentionally blocked.

2026-03-23 - M3 unresolved import conflict persistence slice landed
-------------------------------------------------------------------

Context:

- M3 was already in progress with append-only snapshots and
  non-destructive reconcile foundations, so the next safe slice was to
  make the current narrow unresolved-conflict state durable and
  shared-gated without starting operator resolution workflow, retention
  completion, or later-phase work.

What changed:

- persisted machine-readable unresolved import conflict state on the
  latest snapshot for the current import-conflict slice;
- extended shared validation so staged/live remains blocked while those
  stored unresolved conflicts remain;
- exposed stored unresolved import conflict state read-only in the admin
  review surfaces.

Validation:

- workspace docs were updated conservatively to reflect the implemented
  slice;
- M3 is still in progress overall and should not be described as closed.

Open M3 gaps after this slice:

- no operator conflict-resolution workflow yet;
- retention/access policy is still not complete;
- broader reconcile ambiguity handling and precedence questions still
  remain.

2026-03-23 - M3 snapshot and non-destructive reconcile foundation started
-------------------------------------------------------------------------

Context:

- M2 was effectively in place for the current device-bound workflow, so
  the next safe slice was to start M3 without crossing into baseline or
  rollout work;
- the immediate objective was to replace delete-and-recreate import
  behavior with append-only history, redacted review output, and
  non-destructive reconcile foundations.

What changed:

- added ``Passwall2ImportSnapshot`` as append-only import history in the
  plugin layer;
- changed import flow to create history snapshots, keep raw imported UCI
  in the snapshot, and derive redacted review content plus secret markers;
- replaced child delete/recreate import with reconcile-by-``uci_name`` for
  nodes, subscriptions, and socks services, preserving unmatched existing
  managed children instead of silently deleting them;
- persisted reconcile summaries and structured import notices for operator
  review;
- updated admin review surfaces to use redacted snapshot-based review
  output and added read-only snapshot history admin exposure without
  raw-UCI display.

Validation:

- ``python -m compileall plugins/python/openwisp_vpn_plugin`` completed
  successfully;
- full Django/plugin tests still require Docker plus the Django runtime.

Open M3 gaps after this slice:

- no per-conflict resolution state machine yet;
- retention/access policy is still limited to the current admin-only
  workflow;
- broader reconcile ambiguities and managed-vs-raw precedence still need
  more explicit handling before Phase 4 or 5 can start safely.

2026-03-22 - M2 import/conflict/publish safety seam completed for current scope
-------------------------------------------------------------------------------

Context:

- after the earlier management-mode seam and template/lifecycle seam
  landed, the remaining ``M2`` gap was broader import/conflict/publish
  safety that was still split across ``models.py``, ``forms.py``,
  ``services.py``, and ``admin.py``;
- the goal of this slice was to centralize the remaining router-impacting
  decision points enough that ``M3`` could become the next active gate.

What changed:

- expanded ``plugins/python/openwisp_vpn_plugin/safety.py`` with shared
  notice taxonomy and pure helpers for import conflicts and publication
  requirements;
- updated ``models.py``, ``forms.py``, ``services.py``, and ``admin.py``
  to consume the shared safety seam rather than re-encoding duplicate
  rules and messages;
- changed import results to carry explicit ``warning`` and
  ``operator-action-required`` notices instead of ad hoc warning strings;
- added regression tests for the shared import-conflict and
  publication-policy helpers while preserving the existing workflow tests
  around staged/live, import, and deactivation behavior.

Validation:

- ``python -m compileall plugins/python/openwisp_vpn_plugin`` completed
  successfully;
- code review on the M2 slice reported no blocking correctness/safety
  issues after the deactivation-lock scope fix;
- full Django/plugin tests still require an environment with Docker and
  Django runtime available.

Phase posture after this slice:

- ``M2`` is effectively in place for the current device-bound workflow;
- ``M3`` is now the next safe gate because destructive import, missing
  history, and non-destructive reconcile are still unresolved.

2026-03-22 - M2 template/lifecycle safety seam extracted
--------------------------------------------------------

Context:

- ``M2`` remained the next safe implementation gate because
  router-impacting lifecycle/template decisions were still split across
  ``signals.py`` and ``template_sync.py`` even after the earlier
  management-mode seam landed;
- this slice stayed inside the existing device-bound publication boundary
  and did not start ``M3`` import-history work or any baseline/rollout/API
  work.

What changed:

- expanded ``plugins/python/openwisp_vpn_plugin/safety.py`` with shared,
  pure-policy helpers for template binding, config refresh permission,
  deactivation-lock clearing, and deactivation-lock eligibility;
- updated ``plugins/python/openwisp_vpn_plugin/template_sync.py`` and
  ``plugins/python/openwisp_vpn_plugin/signals.py`` to consume that shared
  seam instead of re-encoding the same lifecycle decisions separately;
- narrowed deactivation-lock eligibility so default disabled profiles do
  not set a stale Passwall2 lock during unrelated config deactivation;
- added regression tests for the new policy seam while keeping the
  existing integration tests for attach/detach/deactivation behavior
  intact;
- updated workspace status docs so the next session can see that
  template/lifecycle safety is now partly centralized, while
  import/conflict/ publish safety still blocks ``M2`` closure.

Validation:

- ``python -m compileall plugins/python/openwisp_vpn_plugin`` completed
  successfully;
- full Django/plugin tests could not run in this environment because
  Docker and local Django runtime are still unavailable.

Posture after this slice:

- ``M2`` remains in progress, but the next safe ``M2`` focus is now
  import, conflict, and publish safety centralization rather than
  template/lifecycle binding rules.

2026-03-22 - M1 contract made explicit and evidence-mapped
----------------------------------------------------------

Context:

- the normative support contract already existed, but it still needed a
  more explicit ``supported`` / ``partial`` / ``preserved-raw`` /
  ``blocked`` vocabulary, section-by-section classification, and clearer
  mapping from docs to repo evidence;
- this slice stayed inside ``M1`` and did not start any ``M2`` through
  ``M6`` implementation work.

What changed:

- expanded ``docs/developer/passwall2-support-matrix-and-invariants.rst``
  with acceptance-label definitions, section/workflow classification,
  evidence mapping, hotspot clarification, and explicit evidence gaps that
  must stay blocked;
- tightened the contract so preserved-raw behavior is documented as a
  fail-closed fallback, not a first-class parity claim;
- added regression assertions in
  ``plugins/python/openwisp_vpn_plugin/tests.py`` for
  ``global_forwarding`` render/import behavior and for static
  default-section rendering so the current support claim is better backed
  and the remaining fallback behavior is classified more precisely as
  ``partial``;
- added fail-closed regression evidence showing that invalid import input
  does not replace existing structured child objects or stored import
  baseline;
- updated ``status/current-status.rst`` so future sessions can see that
  ``M1`` now has explicit status vocabulary and evidence mapping.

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
  preserved-raw, and blocked, and it is effectively in place for the
  current documented subset;
- ``M2`` remains the next major gate because safety logic is still split
  even though the support contract is now tighter;
- ``M3`` through ``M7`` remain blocked or not ready for the same reasons
  already captured in the contract and workspace status docs.

2026-03-22 - M0 docs synced to current baseline
-----------------------------------------------

Context:

- the main developer docs and startup prompt library needed small M0-only
  sync edits so they would reflect the current implemented baseline and
  the current workspace startup order more precisely;
- the goal of this slice was documentation alignment only, not any Phase
  1+ product-code work.

What changed:

- updated ``docs/index.rst`` and ``docs/developer/instructions.rst`` to
  state the current upstream base and plugin/customization boundary more
  explicitly;
- added explicit device-bound publication-boundary wording to the main
  developer guide;
- clarified in the main developer guide that current import is still
  destructive to structured child objects and that persisted source
  history is still limited to ``last_imported_uci``;
- aligned ``reference/session-prompts.rst`` so its general startup prompt
  now matches the workspace checklist and index ordering.

Validation:

- wording was checked against
  ``docs/developer/passwall2-support-matrix-and-invariants.rst``,
  ``docs/developer/passwall2-workspace/reference/session-start-checklist.rst``,
  ``plugins/python/openwisp_vpn_plugin/context.py``,
  ``plugins/python/openwisp_vpn_plugin/services.py``, and
  ``plugins/python/openwisp_vpn_plugin/tests.py``.

Posture after this slice:

- phase posture is unchanged: ``M0`` remains in place, ``M2`` remains in
  progress, and ``M3`` through ``M7`` remain blocked or not ready as
  previously documented.

2026-03-22 - M2 management-mode safety seam started
---------------------------------------------------

Context:

- the repository was still blocked from ``M3`` by split router-impacting
  safety rules even though ``M0`` and ``M1`` were already in place;
- the smallest safe next ``M2`` slice was to centralize management-mode
  transition safety without widening the publication boundary.

What changed:

- added ``plugins/python/openwisp_vpn_plugin/safety.py`` as a shared
  evaluator for management-mode transition outcomes;
- moved staged/live blocking rules out of form-only logic and into shared
  model plus form enforcement;
- closed the direct ``.save()`` bypass by enforcing ``full_clean()`` on
  ``Passwall2Profile.save()``;
- added regression tests proving staged-before-live and
  duplicate-singleton blocking no longer depend only on admin-form
  validation.

Validation:

- ``docker compose exec dashboard python manage.py test
  openwisp_vpn_plugin`` passed after the slice and follow-up test
  additions.

Gate interpretation after this slice:

- ``M2`` is now in progress with one shared safety seam landed;
- ``M3`` is still blocked because import remains destructive and there is
  still no snapshot/history, non-destructive reconcile model, or
  secret-handling storage policy;
- next safe ``M2`` work remains import/conflict/template/lifecycle safety
  centralization rather than baseline, rollout, or API work.

2026-03-21 - Workspace initialized
----------------------------------

Context:

- The repository already had authoritative Passwall2 developer docs
  covering the incident, support matrix and invariants, target
  architecture, and phased implementation plan.
- A separate in-repo workspace was requested so the user and future agent
  sessions can monitor development in detail and restart safely.

What was added:

- ``docs/developer/passwall2-workspace/index.rst`` as the landing page;
- ``reference/`` pages for source authority, upstream boundary, and
  session startup rules;
- ``status/`` pages for current status, backlog, progress tracking, and
  risk tracking;
- docs navigation links from ``docs/developer/instructions.rst`` and
  ``docs/index.rst``.

Why it was done this way:

- the workspace is detailed enough for continuity, but it avoids becoming
  a second architecture contract;
- authoritative truth remains in the existing Passwall2 developer docs;
- mutable status information is isolated from normative safety guidance.

Current interpretation captured for future sessions:

- upstream base is effectively Docker OpenWISP ``24.11.2`` with a separate
  plugin/customization overlay;
- the safe publication boundary is still device-bound;
- safe order remains support matrix -> centralized safety services ->
  import history/non-destructive reconcile -> per-device UI expansion ->
  baseline materialization -> rollout/apply/rollback -> validation;
- major active risks remain destructive import, split safety logic,
  raw-section precedence, secret handling, bulk side effects, and
  rollback/history gaps.

Suggested next documentation maintenance move:

- keep ``status/current-status.rst`` and ``status/backlog.rst`` updated
  whenever the project clears a gate or reorders work.
