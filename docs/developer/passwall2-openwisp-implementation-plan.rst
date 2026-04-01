Passwall2 OpenWISP Implementation Plan
======================================

This document describes the planned next work for evolving the current
Passwall2/OpenWISP baseline into a robust management workflow.

The companion architecture guidance lives in
``docs/developer/passwall2-openwisp-architecture.rst``.

The normative gating contract lives in
``docs/developer/passwall2-support-matrix-and-invariants.rst``. If this
plan and that contract appear to disagree, the contract is authoritative.

Scope
-----

In scope:

- Passwall2 management inside this repository's OpenWISP extension;
- server-side domain, service, admin, and API work needed to manage
  Passwall2 safely through OpenWISP;
- rollout, validation, and operational readiness for the supported
  workflow.

Out of scope for this plan:

- replacing Passwall2 with another router proxy system;
- undocumented live-router shortcuts that bypass OpenWISP safety checks;
- promising full Passwall2 feature parity before the support matrix
  exists;
- baseline, rollout, or API shortcuts that begin before the earlier safety
  gates are closed.

Current Baseline
----------------

Implemented now:

- per-device ``Passwall2Profile`` creation and admin integration;
- managed rendering for core Passwall2 profile, node, subscription, and
  socks service objects;
- explicit ``disabled``, ``staged``, and ``live`` publication modes;
- import of existing ``/etc/config/passwall2`` into draft mode with
  preserved raw sections and an imported-vs-rendered diff;
- template attach/detach logic tied to management mode and device/config
  deactivation safeguards.

Known limitations:

- no device-driven import/sync pipeline yet;
- no broad import-history retention policy beyond the current append-only,
  admin-only snapshot workflow;
- no broad non-destructive reconcile workflow beyond the current
  conservative managed-child reconcile slice;
- no first-class conflict workflow beyond persisted unresolved conflict
  state, explicit latest-snapshot acknowledgement, raw-section
  preservation, shared staged/live blocking, read-only admin review, and
  manual diff review;
- no dedicated shared API/service contract for non-admin clients;
- no full apply/rollback orchestration with explicit job states;
- no end-to-end validation matrix for real router scenarios;
- no reusable shared or baseline profile that fans out safely into device
  drafts;
- no native-like Passwall workflow beyond the current model subset and
  import / diff / preview admin tooling.

Target End State
----------------

The desired end state is robust Passwall2 management through OpenWISP with
the following properties:

- OpenWISP can discover, import, diff, and reconcile router Passwall2
  state;
- supported and unsupported Passwall2 sections are explicitly documented;
- operators get a progressive native-like Passwall UI for supported
  sections, with explicit fallback for unsupported ones;
- reusable baseline revisions can be rolled out broadly without bypassing
  the existing per-device safety path;
- operators can resolve conflicts before OpenWISP takes over live config;
- business rules live in reusable services instead of only admin forms;
- staging, apply, live takeover, and rollback are explicit controlled
  steps;
- the workflow is backed by automated tests and operational runbooks.

Key target decisions:

- ``native-like`` should mean progressive modeling of real Passwall
  workflows, not a giant raw-config editor and not premature claims of
  full LuCI parity;
- a shared baseline should materialize into device-level drafts and staged
  revisions instead of publishing straight to routers;
- broad rollout should use cohort selection, staged promotion, and
  device-level halt signals rather than fleet-wide live replacement.

Non-negotiable sequencing rule:

- baseline materialization, rollout/apply/rollback jobs, and router-facing
  API work must not begin before the earlier contract gates are closed.

Architecture Direction
----------------------

The implementation should keep clear boundaries:

- domain layer: Passwall2 profile invariants, support matrix, conflict
  model, import snapshots, and apply state machine;
- application/service layer: import, diff, reconcile, publish, apply, and
  rollback orchestration;
- presentation layer: Django admin flows first, then a controlled API
  surface;
- infrastructure layer: OpenWISP config/template integration, background
  jobs, and device communication hooks.

This avoids pushing business rules into admin-only code and makes the
workflow testable outside the UI.

The recommended target architecture is:

- baseline layer: reusable shared or organization-scoped baseline
  revisions;
- device layer: preserved device-specific ``Passwall2Profile`` as the last
  reviewable publication unit;
- rollout layer: fan-out service that creates or updates device drafts and
  records which devices are blocked, staged, or promoted;
- UI layer: progressive Passwall-oriented forms and review UX backed by an
  explicit support matrix.

What should not be done:

- do not add a global publisher that bypasses device drafts, diffs, and
  staged review;
- do not promise full Passwall2 parity before the support matrix proves
  it;
- do not use bulk rollout as justification to weaken singleton blocking,
  imported raw preservation, or deactivation safeguards.

Phased Delivery Plan
--------------------

Phase 0 - Documentation sync
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Milestone: ``M0``

Goals:

- remove placeholder wording that contradicts the current codebase;
- document implemented behavior, current limitations, and planned next
  work;
- keep the incident record historically accurate while marking repository
  follow-up status carefully.

Deliverables:

- synced developer and local setup docs;
- this implementation plan linked into the docs tree;
- the support matrix/invariants contract linked as the normative gate.

Phase 1 - Support matrix and invariants
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Milestone: ``M1``

Goals:

- define the Passwall2 support matrix by section, option, and workflow;
- define acceptance rules for ``supported``, ``partial``,
  ``preserved-raw``, and ``blocked`` states;
- decide which Passwall2 surfaces get progressive native-like modeling
  first and which stay raw-fallback for now;
- document explicit invariants for publication boundary, import,
  rendering, lifecycle, and secret handling.

Deliverables:

- support matrix document and test-backed acceptance rules;
- UI progression document describing what qualifies as supported,
  partially-supported, preserved-raw, or blocked;
- explicit invariants for singleton sections, imported snapshots, and
  managed versus preserved content;
- file-level hotspot inventory for future safety work.

Phase 2 - Centralized safety services
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Milestone: ``M2``

Goals:

- move scattered router-impacting rules into reusable services or domain
  boundaries;
- reduce dependence on admin-form-only gating for live-safety decisions;
- define blocked, warning, and operator-action-required states
  consistently.

Deliverables:

- service/domain contract for import, publish, conflict, and template
  safety;
- cleanup plan for naming, state handling, and error taxonomy;
- tests proving critical safety rules no longer depend only on admin
  flows.

Current repo posture:

- M2 is effectively in place for the current device-bound workflow: shared
  seams now centralize management-mode transitions, publication
  requirements, import/conflict notices, config-refresh eligibility, and
  template/lifecycle binding decisions;
- M3 then added append-only import snapshots, conservative managed-child
  reconcile, explicit latest-snapshot conflict acknowledgement, shared
  staged/live gating, and redacted review surfaces for the current
  narrowed scope;
- broader conflict workflows, retention policy, and future-phase semantics
  are still intentionally out of scope for this conservative posture.

Phase 3 - Import snapshot/history and non-destructive reconcile
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Milestone: ``M3``

Goals:

- persist import snapshots and metadata needed for later reconciliation;
- replace destructive child replacement with non-destructive reconcile
  rules;
- define secret redaction/classification requirements for imported state;
- make takeover conflicts explicit and reviewable.

Deliverables:

- import snapshot/history model or equivalent persistence for source state
  and timing;
- reconcile workflow for managed children and preserved raw content;
- conflict classification and operator review path;
- validation around ambiguous imports, unsupported content, and secret
  handling.

Phase 4 - Per-device native-like UI expansion
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Milestone: ``M4``

Current repo posture:

- ``M4`` is effectively complete for the current narrowed managed slice
  only;
- the current structured subset is limited to
  ``global_forwarding.accept_icmp``, ``global_other.auto_detection_time``,
  ``global_other.show_node_info``, and ``global_other.packet_steering`` on
  the existing per-device workflow;
- all other ``global_other`` keys and other ``global_forwarding`` defaults
  remain explicit preserved-raw fallback or fixed managed defaults rather
  than a broader structured support claim;
- static default sections remain implementation defaults rather than part
  of the ``M4`` support claim;
- the device-bound publication boundary remains unchanged, and this slice
  does not start baseline materialization, fleet/cohort behavior,
  rollout/apply/ rollback, or API widening.

Goals:

- expand the structured Passwall UI around the existing per-device
  workflow;
- model the highest-value Passwall2 surfaces first;
- keep unsupported or version-specific areas in explicit fallback paths.

Deliverables:

- progressive UI/model coverage backed by the support matrix;
- docs and tests for supported, partial, preserved-raw, and blocked
  behavior;
- proof that UI expansion does not bypass the current publication
  boundary.

Phase 5 - Baseline materialization into device drafts
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Milestone: ``M5``

Current repo posture:

- ``M5`` is effectively complete for the current narrowed scope only: a
  minimal runtime slice now exists for the current narrow managed subset
  only: ``global_other.auto_detection_time``,
  ``global_other.show_node_info``, ``global_other.packet_steering``, and
  ``global_forwarding.accept_icmp`` can be stored on a
  ``Passwall2BaselineRevision`` and materialized into an explicit caller-
  supplied list of per-device drafts only;
- baseline revisions now carry fail-closed explicit-list targeting
  metadata for either shared/global use or organization-scoped use, and
  narrow baseline revisions may now optionally pin a ``DeviceGroup``
  allow-list constraint on that explicit-list path;
- out-of-group or otherwise out-of-scope targets are blocked per device
  without writing draft changes, and caller-supplied targets still remain
  required;
- shared-baseline eligibility is a hard precondition, and materialization
  forces each target back to draft mode instead of publishing directly to
  staged, live, or routers;
- current runtime evidence also includes per-profile in-memory results for
  materialized versus blocked targets on that explicit-list batch path;
- append-only per-device audit/provenance now exists for baseline draft
  materialization attempts on both the single-profile path and the
  explicit-list batch path, and current recorded statuses remain only
  ``blocked`` and ``materialized``;
- an admin-only control plane now also exposes baseline revisions and
  explicit- list materialization for that same narrow slice only;
- this path still does not provide cohort discovery, stored rollout jobs,
  staged/live publication, or router publication;
- current runtime evidence includes a successful full ``docker compose
  exec dashboard python manage.py test openwisp_vpn_plugin`` run for this
  narrowed slice;
- this phase is still not ready for Phase 6 execution, broad fan-out,
  rollout, apply/rollback orchestration, or API widening.

Goals:

- add a reusable baseline concept without replacing the device profile as
  the final publication boundary;
- define baseline scope and targeting rules for shared, organization, or
  cohort use cases;
- ensure baseline output materializes into device drafts instead of direct
  live writes.

Deliverables:

- architecture and persistence design for baseline revisions and device
  materialization;
- precedence rules for baseline defaults, group or cohort adjustments,
  device overrides, and preserved raw content;
- explicit forbidden-data rules for any future shared baseline revision:
  no imported secrets, no raw imported UCI, no unresolved conflicts, and
  no device-local preserved raw content embedded as shared baseline
  payload;
- test-backed rules preventing baseline materialization from bypassing
  existing device safeguards.

Mandatory design-only contract:

- any future baseline revision may materialize only into per-device
  drafts;
- no future baseline revision may publish directly to staged or live
  router targets;
- any affected device with unresolved conflicts must remain blocked at
  draft review rather than being force-published through shared baseline
  logic;
- precedence must remain explicit and conservative:

  1. baseline defaults;
  2. cohort or group-scoped adjustments;
  3. device-specific overrides;
  4. device-local preserved raw content only as local fallback or review
     input, never as shared baseline state.

Phase 6 - Rollout, apply, live, and rollback orchestration
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Milestone: ``M6``

Current repo posture:

- effectively complete for the current narrowed scope only as a
  staged-only, device-level slice: append-only per- device request records
  now exist for staged/live intents, with request creation storing only
  accepted/blocked outcomes plus device-level gate snapshots at creation
  time;
- minimal per-device staged apply jobs with status reporting now also
  exist;
- minimal explicit-list rollout jobs now also exist with halt/resume and
  per- device results;
- append-only per-device recovery / rollback-preparation records now also
  exist for successful staged apply attempts, but only as
  rollback-preparation / history evidence;
- an admin-only control plane now also exposes per-profile request /
  staged-apply actions plus explicit rollout create / execute / halt /
  resume controls for that same narrow slice only;
- request creation does not auto-transition ``management_mode``, does not
  publish staged/live state, and does not execute router actions;
- this remains staged-only, explicit-list only, and device-level only and
  does not provide cohort discovery, a live router execution/publication
  worker, rollback execution, or router-facing rollout APIs;
- broader ``M6`` rollout/apply/rollback work must stay blocked while repo
  evidence still lacks cohort discovery, live/router execution workers,
  rollback execution, and broader orchestration proven safe by code and
  tests.

Goals:

- turn staging/live publication into an explicit operational state
  machine;
- support apply verification, rollback preparation, and recovery paths;
- make router impact visible before a live takeover happens;
- support safe cohort rollout for baseline revisions without weakening the
  device-level publish gate.

Deliverables:

- apply job model and status reporting;
- rollout job model for cohort fan-out, halt, resume, and per-device
  results;
- rollback snapshot strategy and operator workflow;
- safer coordination between OpenWISP config state, Passwall2 staging
  files, and live replacement.

Blocked work until this phase starts:

- no router-facing rollout API;
- no fleet or cohort live publisher;
- no rollback claims stronger than the actual stored history.

Phase 7 - Validation, rollout, and operational readiness
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Milestone: ``M7``

Goals:

- validate the workflow end to end against representative router states;
- prove incident-related regressions stay closed;
- document rollout constraints, support boundaries, and recovery
  procedures.

Deliverables:

- unit, integration, and E2E coverage for the supported workflow;
- router scenario matrix, including takeover, deactivation, delete, canary
  rollout, and recovery cases;
- operational documentation for rollout, rollback, monitoring, support,
  and canary-first rollout practice.

Milestones Overview
-------------------

``M0``
    Documentation matches the current baseline and points to the contract.

``M1``
    Support matrix and invariants are explicit and test-backed.

``M2``
    Centralized safety services exist for router-impacting rules.

``M3``
    Import history, conservative reconcile, explicit latest-conflict
    acknowledgement, and shared staged/live gating exist for the current
    narrowed scope.

``M4``
    Per-device native-like UI is effectively complete for the current
    narrowed four-field scope only: ``global_forwarding.accept_icmp``,
    ``global_other.auto_detection_time``, ``global_other.show_node_info``,
    and ``global_other.packet_steering``. All other ``global_other`` keys,
    non-scoped ``global_forwarding`` defaults, static default sections,
    baseline/materialization, fleet behavior, rollout/apply/rollback, and
    API widening remain out of scope or blocked.

``M5``
    Effectively complete for the current narrowed scope only: a minimal
    narrow runtime baseline slice exists for explicit-list batch
    draft-only materialization only, now with optional ``DeviceGroup``
    allow-list targeting on that explicit-list path and append-only
    per-device audit/ provenance for draft materialization attempts.
    Broader baseline behavior remains blocked, and any future
    implementation must continue to materialize only into device drafts.

``M6``
    Effectively complete for the current narrowed scope only as a
    staged-only, device-level slice: append-only per-device staged/live
    request recording exists, plus minimal per-device staged apply jobs
    with status reporting and minimal explicit-list rollout jobs with
    halt/resume and per-device results, plus append-only per-device
    recovery / rollback-preparation records for successful staged apply
    attempts only. Broader live/rollback/router-facing workflow remains
    blocked.

``M7``
    Validation, rollout, and operational readiness are complete.

Dependencies and Risks
----------------------

Key dependencies:

- OpenWISP extension points for config generation, device state, and job
  execution;
- a reliable and supportable way to read current router Passwall2 state;
- a clear mapping between OpenWISP reuse primitives and the planned
  Passwall2 baseline concept;
- representative Passwall2 configuration samples from real devices;
- operator feedback on acceptable takeover, staging, and rollback
  behavior.

Key risks:

- Passwall2 UCI diversity may exceed the current modeled structure;
- a baseline layer could accidentally recreate the original incident if it
  is allowed to bypass device-level review;
- a future shared baseline could become unsafe if imported secrets, raw
  imported UCI, unresolved conflicts, or device-local preserved raw
  content are allowed to leak into shared revision state;
- incomplete conflict handling could recreate unsafe takeover behavior;
- split safety rules could make API or automation work unsafe even when
  admin flows look correct;
- destructive import semantics could undermine later baseline or rollout
  work;
- insufficient rollback semantics could undermine trust even if staging
  exists;
- lack of E2E validation could leave real router edge cases undiscovered.

Recommended order of execution
------------------------------

1. finish documentation sync and support inventory first;
2. close the support matrix and invariants gate before broadening
   automation;
3. centralize router-impacting safety services before any new API or
   rollout entry point is considered;
4. add import snapshot/history and non-destructive reconcile before
   baseline or rollout work;
5. expand the per-device native-like UI before introducing shared
   baselines;
6. design the shared baseline to materialize into device drafts before
   adding rollout mechanics;
7. start rollout/apply/rollback only after all earlier gates are closed.

Mandatory stop conditions:

- baseline, rollout, and API work must not start while support rules are
  still undocumented or admin-only;
- baseline materialization must not start while import still destroys
  existing structured child state without snapshot/history;
- rollout/apply/rollback must not start before baseline-to-device drafts
  are safe, auditable, and conflict-aware.
- Phase 6 must not start while M5 remains only a minimal narrow runtime
  slice or while broader baseline runtime behavior still lacks repo-backed
  evidence.

Definition of Done for the roadmap
----------------------------------

The roadmap should be considered complete only when:

- the documented support matrix matches real behavior;
- the baseline rollout path still preserves per-device reviewable state;
- takeover from an existing router config is explicit, reviewable, and
  tested;
- staged and live operations have rollback-aware orchestration;
- the incident regression paths are covered by automated validation;
- operator documentation is sufficient to run the workflow without hidden
  tribal knowledge.
