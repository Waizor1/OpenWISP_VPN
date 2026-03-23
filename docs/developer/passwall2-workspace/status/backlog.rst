Backlog
=======

This backlog tracks the next practical work in the order that remains safest for
the repository and for managed routers.

Priority order
--------------

P0 - Keep the contract current
------------------------------

Status: ``active``

Goals:

- keep ``docs/developer/passwall2-support-matrix-and-invariants.rst`` aligned
  with real code/tests;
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

- clearer service/domain contract for publish, import, conflict, and template
  safety;
- reduced dependence on admin-only live-safety enforcement;
- explicit blocked/warning/operator-action-required semantics.

Current position:

- shared seams now exist for management-mode transition safety,
  publication requirements, import/conflict notices, config-refresh
  eligibility, and template/lifecycle binding decisions;
- remaining risk has moved to ``P2`` because destructive import/history/
  reconcile problems are now the next major blocker rather than split
  router-impacting safety rules.

P2 - Import snapshot/history and non-destructive reconcile
----------------------------------------------------------

Status: ``active``

Why this matters:

- destructive import is still one of the biggest blockers to safe baseline and
  rollout work;
- imported state may include secrets and unsupported content that need explicit
  lifecycle rules.

Expected outputs:

- persisted snapshot/history model for imported state;
- non-destructive reconcile semantics for managed children and preserved raw
  content;
- explicit review workflow for conflicts and secret handling.

Current position:

- append-only import snapshots, redacted review output, and non-destructive
  reconcile foundation are now present in the plugin layer;
- unresolved blockers still include per-conflict resolution state,
  retention/access policy hardening, and ambiguity handling for broader
  reconcile cases.

P3 - Per-device native-like UI expansion
----------------------------------------

Status: ``blocked-by-P1-and-P2``

Guardrail:

- UI expansion is allowed only if it stays inside the same device-bound review
  boundary and does not become a shortcut around unresolved reconcile or safety
  logic.

P4 - Baseline materialization into device drafts
------------------------------------------------

Status: ``blocked``

Must not start before:

- support matrix is maintained;
- safety services are centralized enough for reuse;
- import/reconcile is non-destructive and reviewable.

Expected shape once unblocked:

- baseline intent materializes into per-device drafts;
- no direct broad publication to routers;
- precedence and secret-handling rules are explicit.

P5 - Rollout / apply / rollback orchestration
---------------------------------------------

Status: ``blocked``

Must not start before:

- baseline-to-device materialization is safe;
- auditable history exists;
- device halt, resume, and failure semantics are designed explicitly.

Expected shape once unblocked:

- canary-first and cohort-aware workflow;
- explicit apply and rollback state tracking;
- no bulk live shortcuts.

P6 - Operational validation and runbooks
----------------------------------------

Status: ``later``

This remains necessary before any strong production-safety claims, but it should
validate the earlier phases rather than replace them.

Do-not-start list
-----------------

Do not begin these items while earlier gates remain open:

- shared baseline that uses imported device state without secret rules;
- multi-device live publisher;
- router-facing rollout API;
- rollback promises without stored history and tested restore procedure.
