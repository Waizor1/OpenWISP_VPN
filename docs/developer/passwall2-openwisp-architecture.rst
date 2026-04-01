Passwall2 OpenWISP Architecture and Rollout Guidance
====================================================

This document describes the recommended target architecture for evolving
the current device-centric Passwall2 plugin into a safer, broader
OpenWISP-managed workflow without bypassing the safety controls that
already exist in this repository.

The normative support contract now lives in
``docs/developer/passwall2-support-matrix-and-invariants.rst``. This
architecture guide should be read together with that contract and must not
be used to justify coding work that the contract still blocks.

Purpose
-------

This guidance exists to answer four design questions explicitly:

- how closely OpenWISP should reproduce the Passwall UI;
- how to add a reusable global or baseline profile without breaking the
  current device-safety model;
- how broad rollouts should work in practice; and
- which OpenWISP practices from the official documentation should shape
  the design.

What Exists Today
-----------------

Current repository reality:

- one ``Passwall2Profile`` per OpenWISP ``Device``;
- draft, staged, and live management modes;
- admin-driven import of the router's current ``/etc/config/passwall2``
  into draft mode;
- rendered preview and imported-vs-rendered diff;
- raw-UCI preservation for unsupported imported sections;
- duplicate managed singleton blocking for imported ``global`` style
  sections;
- template attach/detach tied to management mode and device/config
  lifecycle;
- append-only per-device staged/live request records for staged/live
  intents, capturing accepted/blocked outcomes plus device-level gate
  snapshots only;
- minimal per-device staged apply jobs with status reporting; and
- minimal explicit-list rollout jobs with halt/resume and per-device
  results; plus append-only per-device recovery / rollback-preparation
  records for successful staged apply attempts only.

This means the current publish path is intentionally device-bound and
safety oriented. There is no reusable shared baseline entity yet, and
there is no approved architecture in this repository for a one-click
global live rollout.

Normative Guardrail
-------------------

Until the earlier gates in
``docs/developer/passwall2-support-matrix-and-invariants.rst`` are closed,
the following work is explicitly blocked:

- baseline materialization across multiple devices;
- rollout/apply/rollback job orchestration;
- external or shared API work that can trigger router-facing state
  changes.

This document therefore describes the target shape only. It does not
authorize skipping the current gated implementation order.

Recommended Target Architecture
-------------------------------

Native-like Passwall UI: progressive modeling, not parity theater
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

OpenWISP should aim for a native-feeling Passwall workflow, but it should
do so progressively instead of claiming full LuCI parity too early.

Recommended rule:

- treat ``native-like`` as matching the operator mental model of
  Passwall2, including familiar section groupings, validation, previews,
  and conflict visibility;
- do not claim ``full parity`` until a support matrix proves
  section-by-section support for create, import, render, diff, staged
  publish, live publish, and rollback handling;
- keep a controlled raw-UCI fallback for unsupported or version-specific
  sections until they are modeled first-class.

Recommended UI progression:

1. preserve the current safety workflow first;
2. publish a support matrix for what is modeled, imported, preserved raw,
   or blocked;
3. centralize safety rules before widening automation;
4. expand the structured UI around the most operationally important
   Passwall2 areas on the existing per-device workflow; and
5. only then close remaining parity gaps.

In practice, the UI should mirror Passwall2 concepts closely enough that
an operator can perform routine configuration without dropping into raw
config, but advanced or unmodeled features should still fail closed into
explicit fallback paths instead of being silently rewritten.

Baseline plus per-device overrides: materialize into device drafts
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The safest way to add a reusable global or baseline profile is not to
replace the current device profile with a global publisher. Instead, add a
higher-level, versioned baseline entity whose output is materialized into
the existing device-level workflow. That work must not begin until the
support matrix, centralized safety services, and non-destructive
import/reconcile gates are closed.

Current narrow M5 contract for this repository state:

- a minimal runtime baseline slice now exists for the current narrowed
  managed subset only and only for explicit caller-supplied-list
  draft-only materialization;
- current runtime evidence includes per-profile in-memory results that
  distinguish materialized targets from blocked targets on that path;
- this path still does not provide cohort discovery, stored rollout jobs,
  staged/live publication, or router publication;
- this is not evidence of broad baseline support, fan-out, rollback
  readiness, or API support;
- if future implementation work and this design guidance disagree, the
  normative support contract in
  ``docs/developer/passwall2-support-matrix-and-invariants.rst`` remains
  authoritative.

Current narrowed M6 slice for this repository state:

- request creation now records device-level staged/live intent as an
  append-only per-device record only;
- those records capture accepted/blocked outcome plus the gate snapshot
  seen at creation time;
- minimal per-device staged apply jobs with status reporting now also
  exist;
- minimal explicit-list rollout jobs now also exist with halt/resume and
  per- device results;
- append-only per-device recovery / rollback-preparation records now also
  exist for successful staged apply attempts only;
- request creation does not auto-transition ``management_mode``, does not
  publish staged/live state, and does not execute router actions;
- this remains staged-only, explicit-list only, and device-level only and
  is not evidence of cohort discovery, a live router execution/publication
  worker, rollback execution, router-facing rollout APIs, or stronger
  rollback posture.

Recommended target shape:

- a reusable baseline object, likely shared or organization-scoped;
- optional targeting metadata aligned with OpenWISP concepts such as
  organizations, shared templates, default templates, and device groups;
- per-device materialization that creates or updates device drafts rather
  than writing directly to routers;
- explicit per-device override layers after baseline materialization.

Recommended precedence:

1. baseline defaults;
2. cohort or group-scoped adjustments;
3. device-specific overrides;
4. device-local preserved raw content only as non-shared fallback or
   conflict-review input.

Precedence guardrails for any future implementation:

- imported router secrets and other sensitive imported values must not be
  copied upward into a shared baseline revision;
- raw imported UCI must remain device-local review material and must not
  become shared baseline payload;
- unresolved conflicts must block baseline materialization for the
  affected device rather than being embedded into shared baseline state;
- device-local preserved raw content may inform device-draft review but
  must not be published as shared baseline content.

This preserves the current invariant that reviewable device state remains
the last controlled step before publication.

Rollout service: fan-out, review, then publish
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The rollout mechanism should be a service layer, not a shortcut around the
existing device workflow. It is intentionally a later-phase concern and
must not be implemented before baseline-to-device materialization is
proven safe.

Recommended responsibilities of the rollout service:

- select the target cohort;
- materialize the baseline revision into device drafts;
- record which devices have clean merges, warnings, or blocking conflicts;
- require explicit progression from draft to staged to live per device or
  per approved cohort;
- expose auditable job state, counts, and failures.

What the rollout service must not do:

- write a shared baseline directly to ``/etc/config/passwall2`` for many
  routers at once;
- write a shared baseline directly to staged or live router targets
  without an intervening per-device draft;
- skip device-level diff, conflict checks, or staged publication;
- allow a baseline revision to bypass duplicate singleton protections;
- treat ``global rollout`` as a separate path with weaker safeguards.

Before rollout service work starts at all, the repository must already
have:

- the normative support matrix and invariants documented;
- centralized router-impacting safety rules outside admin-only flows;
- import snapshot/history and non-destructive reconcile semantics;
- per-device native-like UI expansion that still preserves the same
  publication boundary.

OpenWISP-aligned usage model
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The official OpenWISP documentation strongly favors reusable configuration
templates, device groups, and scoped defaults for repeated configuration.
Within this repository, that translates into the following design
guidance:

- use shared or organization-scoped baseline definitions for broad
  reusable intent;
- use device groups, template assignment scope, or equivalent cohort
  selectors to limit rollout blast radius;
- keep device-specific overrides narrow and intentional;
- rely on OpenWISP status tracking and push-operation health as release
  gates, not just as after-the-fact observability.

Safe Rollout Practices
----------------------

OpenWISP best practice is to reuse configuration through templates and
groups, while allowing OpenWISP to report configuration status and revert
failed config tests on devices. For this plugin, that implies the
following rollout rules.

Preconditions
~~~~~~~~~~~~~

Before any broad Passwall2 rollout:

- ensure router enrollment and management reachability are stable;
- ensure push operations and access credentials are intentionally
  configured;
- keep the device agent's config testing enabled unless there is a
  compelling, documented reason to disable it;
- confirm the management network and ``management_interface`` are correct
  so OpenWISP does not test on the wrong path;
- import current live Passwall2 UCI for routers that already have working
  local state.

Recommended rollout order
~~~~~~~~~~~~~~~~~~~~~~~~~

1. baseline revision is created but not published live;
2. candidate routers are selected by safe cohort, not the whole fleet;
3. target devices receive draft materialization;
4. blocking conflicts stay in draft until reviewed;
5. clean devices move to staged publication first;
6. staged results are validated on canary routers;
7. only successful canaries are promoted to live;
8. broader cohorts are promoted gradually while watching config status.

Promotion gates
~~~~~~~~~~~~~~~

Promotion to live should require, at minimum:

- imported-vs-rendered diff review for takeovers;
- no unresolved duplicate singleton sections;
- no unresolved unsupported-section conflict that changes live semantics;
- staged publication already saved and reviewed;
- rollback notes or previous known-good config snapshot recorded;
- device status free of recent ``error`` state before widening rollout.

Rollback posture
~~~~~~~~~~~~~~~~

Until explicit rollback orchestration exists in product code,
documentation and operations should assume rollback remains
execution-incomplete and must still be planned before live promotion even
though rollback-preparation/history records now exist for successful
staged apply attempts.

That means:

- keep known-good imported baselines and staged output reviewable;
- roll out in canaries and cohorts small enough to stop safely;
- never make fleet-wide Passwall2 changes the first time a baseline
  revision is exercised;
- document the recovery path for routers that become unreachable or lose
  working proxy behavior.

What Should Not Be Done
-----------------------

The following approaches are specifically discouraged:

- building a giant raw-config editor and calling that ``native Passwall
  UI``;
- promising full Passwall2 parity before a support matrix exists;
- introducing a global baseline that publishes directly to routers without
  creating per-device reviewable state;
- using default or shared scope as a reason to skip canary rollout;
- broad live rollout without import, diff review, staged publication, and
  explicit operator confirmation;
- silently dropping unsupported Passwall2 sections during import or
  render;
- weakening existing safeguards just to make bulk operations easier.

Additionally, this repository should not begin baseline, rollout, or API
coding while earlier contract gates remain open. The correct action in
that situation is to stop and finish the earlier safety work first.

Research Basis and Evidence
---------------------------

The recommendations above are grounded in the current repository state and
in the following OpenWISP documentation:

- OpenWISP ``Configuration Templates`` documents that templates are
  reusable, template ordering matters, device configuration can override
  template state, and shared or default templates affect broad device
  populations.
- OpenWISP ``Device Groups`` documents that group templates and variables
  are a first-class way to scope shared configuration and that group
  changes are propagated in background tasks.
- OpenWISP ``Configuring Push Operations`` documents that push updates
  depend on deliberate SSH credential and authorized-key setup; this
  should be treated as an operational prerequisite, not assumed
  infrastructure.
- OpenWISP ``Device Configuration Status`` documents explicit states such
  as ``modified``, ``applied``, ``error``, ``deactivating``, and
  ``deactivated``; rollout guidance in this repository should use those
  states as promotion and halt signals.
- OpenWISP ``Configure Your OpenWrt Device`` and OpenWrt config agent
  settings document ``management_interface``, ``merge_config``, and
  ``test_config``; these settings reinforce the need for reachability
  checks, config tests, and careful treatment of local-vs-remote
  configuration behavior.

For convenience, the relevant sources are:

- https://openwisp.io/docs/25.10/controller/user/templates.html
- https://openwisp.io/docs/25.10/controller/user/device-groups.html
- https://openwisp.io/docs/25.10/controller/user/push-operations.html
- https://openwisp.io/docs/25.10/controller/user/device-config-status.html
- https://openwisp.io/docs/dev/user/configure-device.html
- https://openwisp.io/docs/25.10/openwrt-config-agent/user/settings.html
