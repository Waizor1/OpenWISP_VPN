Sources and Authority
=====================

This page defines which documents and code locations are authoritative for
Passwall2 / OpenWISP work.

Authority order
---------------

Use this order when deciding what is true:

1. current repository code and tests;
2. normative developer documents in ``docs/developer``;
3. incident history and operational constraints;
4. this workspace's reference notes;
5. this workspace's status notes.

If two sources disagree, the lower item must be updated or treated as
stale.

Primary authoritative documents
-------------------------------

Normative Passwall2 contract:

- ``docs/developer/passwall2-support-matrix-and-invariants.rst``
- Why it matters: this is the gating contract for safe implementation
  order, support claims, invariants, and stop conditions.

Target architecture and rollout guidance:

- ``docs/developer/passwall2-openwisp-architecture.rst``
- Why it matters: this records the intended design direction and
  explicitly says what is blocked until earlier gates close.

Roadmap and phased delivery plan:

- ``docs/developer/passwall2-openwisp-implementation-plan.rst``
- Why it matters: this provides the milestone sequence, deliverables, and
  phase dependencies used to plan work.

Incident record and router-safety constraints:

- ``docs/developer/openwisp-passwall-incident-2026-03-21.rst``
- Why it matters: this records the real router failure that created the
  current fail-closed posture and browser-only constraint for that
  incident path.

Code evidence hotspots
----------------------

When documentation and code need to be checked together, start here:

- ``plugins/python/openwisp_vpn_plugin/models.py``
- ``plugins/python/openwisp_vpn_plugin/context.py``
- ``plugins/python/openwisp_vpn_plugin/services.py``
- ``plugins/python/openwisp_vpn_plugin/forms.py``
- ``plugins/python/openwisp_vpn_plugin/admin.py``
- ``plugins/python/openwisp_vpn_plugin/template_sync.py``
- ``plugins/python/openwisp_vpn_plugin/signals.py``
- ``plugins/python/openwisp_vpn_plugin/renderers/uci.py``
- ``plugins/python/openwisp_vpn_plugin/tests.py``

Working rule for this workspace
-------------------------------

Use this workspace to answer:

- where the project stands today;
- what is safe to do next;
- what remains blocked;
- which risks need active attention;
- what changed across sessions.

Do not use this workspace to invent alternate support claims,
architecture, or incident history.

Update rules
------------

- Update ``reference/`` only when a durable rule, authority mapping, or
  safety boundary changes.
- Update ``status/`` whenever progress, blockers, sequencing, or risks
  change.
- When changing a status note, link it back to the authoritative document
  that justifies the statement.

Authoritative statements that should not be rephrased loosely
-------------------------------------------------------------

Keep these exact ideas stable across future edits:

- the safe publication boundary is device-bound today;
- upstream base is effectively Docker OpenWISP ``25.10.2`` with a separate
  plugin/customization overlay;
- baseline materialization, rollout/apply/rollback, and router-facing API
  work must not start before earlier safety gates close;
- current repo evidence supports Passwall2 config management, not router
  package upgrades for Passwall2/Xray/sing-box;
- imported router state may include secrets and must fail closed until
  redaction, access, and retention rules exist;
- unsupported or ambiguous imported content must not be silently
  discarded.
