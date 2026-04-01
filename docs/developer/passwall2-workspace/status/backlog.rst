Backlog
=======

This backlog tracks the next practical work in the order that remains
safest for the repository and for managed routers.

Priority order
--------------

P0 - Keep the contract current
------------------------------

Status: ``active``

Goals:

- keep ``docs/developer/passwall2-support-matrix-and-invariants.rst``
  aligned with real code/tests;
- prevent future sessions from drifting into unsupported parity or rollout
  claims;
- keep this workspace aligned with the authoritative contract.

Exit criteria:

- support claims remain traceable to code/tests;
- workspace status pages do not contradict authoritative docs.

P1 - Centralize safety services
-------------------------------

Status: ``effectively-complete-for-current-scope``

Why this mattered:

- safety logic was still split across admin, forms, services, signals, and
  template-sync paths;
- later API, baseline, and rollout work were unsafe until router-impacting
  rules stopped depending on scattered enforcement.

Expected outputs:

- clearer service/domain contract for publish, import, conflict, and
  template safety;
- reduced dependence on admin-only live-safety enforcement;
- explicit blocked/warning/operator-action-required semantics.

Current position:

- shared seams now exist for management-mode transition safety,
  publication requirements, import/conflict notices, config-refresh
  eligibility, and template/lifecycle binding decisions;
- broader future work must still extend the shared seam rather than bypass
  it, but split router-impacting safety is no longer the main blocker for
  the current narrow workflow.

P2 - Import snapshot/history and non-destructive reconcile
----------------------------------------------------------

Status: ``effectively-complete-for-current-scope``

Why this matters:

- destructive import was one of the biggest blockers to safe baseline and
  rollout work;
- imported state may include secrets and unsupported content that need
  explicit lifecycle rules.

Expected outputs:

- persisted snapshot/history model for imported state;
- non-destructive reconcile semantics for managed children and preserved
  raw content;
- explicit review workflow for conflicts and secret handling.

Current position:

- append-only import snapshots, redacted review output, and
  non-destructive reconcile foundation are now present in the plugin
  layer;
- latest-snapshot conflict acknowledgement and shared staged/live blocking
  now exist for the current narrowed workflow;
- unresolved broader future work is now limited to per-conflict resolution
  state, retention/access policy hardening, and ambiguity handling for
  wider reconcile cases rather than the current narrow M4/M5/M6 slices.

P3 - Per-device native-like UI expansion
----------------------------------------

Status: ``effectively-complete-for-current-scope``

Guardrail:

- UI expansion is allowed only if it stays inside the same device-bound
  review boundary and does not become a shortcut around unresolved
  reconcile or safety logic.

Current position:

- the current structured per-device slice now covers only
  ``global_forwarding.accept_icmp``, ``global_other.auto_detection_time``,
  ``global_other.show_node_info``, and ``global_other.packet_steering``;
- a separate superuser-only full raw UCI editor now exists for one-device
  whole-config round-trip review/editing through the same draft/import
  safety path;
- all remaining ``global_other`` keys, broader ``global_forwarding``
  defaults, static default sections, baseline widening,
  rollout/apply/rollback widening, and API widening remain out of scope or
  blocked.

P4 - Baseline materialization into device drafts
------------------------------------------------

Status: ``effectively-complete-for-current-narrow-scope``

Must not start before:

- support matrix is maintained;
- safety services are centralized enough for reuse;
- import/reconcile is non-destructive and reviewable.

Expected shape once unblocked:

- baseline intent materializes into per-device drafts;
- no direct broad publication to routers;
- no direct publication to staged/live router targets from shared baseline
  state;
- precedence and secret-handling rules are explicit.

Design-only contract already recorded:

- any future shared baseline revision must exclude imported secrets, raw
  imported UCI, unresolved conflicts, and device-local preserved raw
  content;
- device-local preserved raw content may remain local review/fallback
  input but must not become shared baseline payload.

Current position:

- the current narrowed ``M5`` slice is effectively complete for explicit
  caller-supplied-list draft-only materialization on the managed
  four-field subset;
- narrow baseline revisions may be shared/global or organization-scoped
  and may optionally pin a ``DeviceGroup`` allow-list on that
  explicit-list path;
- append-only per-device audit/provenance now exists for both the
  single-profile and explicit-list batch draft-materialization paths;
- this still does not establish cohort discovery, stored rollout jobs,
  staged/live publication, router publication, broad baseline persistence
  semantics, rollback readiness, or API support.

P5 - Rollout / apply / rollback orchestration
---------------------------------------------

Status: ``effectively-complete-for-current-narrow-scope``

Entry gates that were required before this slice:

- baseline-to-device materialization is safe;
- ``M5`` is no longer design-only;
- auditable history exists;
- device halt, resume, and failure semantics are designed explicitly.

Current position:

- append-only per-device staged/live request records now exist for
  staged/live intents, storing accepted/blocked outcomes plus gate
  snapshots only;
- minimal per-device staged apply jobs now exist with status reporting;
- minimal explicit-list rollout jobs now exist with halt/resume and
  per-device results;
- append-only per-device recovery / rollback-preparation history records
  now exist for successful staged apply attempts only;
- this slice remains staged-only, explicit-list only, and device-level
  only and does not auto-transition ``management_mode``, publish live
  state, execute live router actions, or provide broader rollback
  execution semantics.

Broader blocked work:

- no cohort discovery;
- no live router execution/publication worker;
- no rollback execution;
- no router-facing rollout API;
- no fleet/cohort live-publisher claim.

Expected broader shape before P5 can begin safely:

- canary-first and cohort-aware workflow;
- explicit apply and rollback state tracking;
- no bulk live shortcuts.

P6 - Operational validation and runbooks
----------------------------------------

Status: ``next-safe-step``

This remains necessary before any strong production-safety claims, but it
should validate the earlier phases rather than replace them.

Current position:

- ``M7`` is not ready for broad claims even though the current narrow
  ``M6`` slice exists in code/tests and the latest recorded workspace
  validation notes a green plugin-suite run for the narrowed workflow with
  ``214 tests`` and ``5 skipped`` plus a green full ``python3
  tests/runtests.py`` run;
- the repo now has a router scenario matrix for takeover, deactivation,
  delete, canary rollout, and recovery cases;
- the repo now has runbooks for apply, halt, rollback posture, and
  incident response;
- the current workspace validation now also includes a green
  ``run-qa-checks`` pass for code/doc validators;
- the next safe work here is therefore execution of the new ``M7``
  precheck bundle on representative routers plus conservative result
  recording, not broader rollout/live/API implementation;
- automatic version detection, background polling, and policy-driven
  package-management support beyond the current per-device plus
  explicit-list status-refresh and package-upgrade surface for
  Passwall2/Xray/sing-box remains separate product work if needed.

Do-not-start list
-----------------

Do not begin these items while earlier gates remain open:

- shared baseline that uses imported device state without secret rules;
- multi-device live publisher;
- router-facing rollout API;
- rollback promises without stored history and tested restore procedure.
