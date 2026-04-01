OpenWISP and PassWall Incident Report
=====================================

This document records the router-management incident that occurred on
2026-03-21 so future agents can understand what happened, what was
verified, what remains unresolved, and which guardrails must be followed.

Summary
-------

During an attempt to connect a Xiaomi router to OpenWISP for testing, a
server-side PassWall2 profile was pushed to the router and interfered with
the existing ``/etc/config/passwall2`` structure. The user reported that
PassWall appeared duplicated and stopped working.

The situation was later stabilized. The current safe state is:

- the OpenWISP agent is disabled in LuCI on the router;
- PassWall is running again;
- the server-side PassWall2 profile has been deleted; and
- OpenWISP now reports ``No configuration available`` for this device.

The device record still exists in OpenWISP and cannot currently be deleted
through the admin UI because the UI state is inconsistent.

Important Constraints
---------------------

These constraints came directly from the user and must be respected unless
the user explicitly changes them later:

- Do not use SSH for follow-up work on this incident.
- Use interactive Chrome / browser UI only for router and OpenWISP admin
  actions.
- Do not store secrets in the repository. Credentials were shared in the
  conversation and are intentionally not duplicated here.

Scope and Identifiers
---------------------

Verified non-secret identifiers that future agents may need:

- Router model: ``Xiaomi Mi Router AX3000T``
- Router OS observed in OpenWISP: ``OpenWrt 24.10.4 r28959-29397011cc``
- Router device name / MAC shown in UI: ``CC:D8:43:B1:BD:0C``
- OpenWISP device UUID: ``138c652b-bf2f-4531-a5ea-5e501cf57be6``
- Router LuCI base: ``http://192.168.1.1``
- OpenWISP dashboard used in this incident:
  ``https://dashboard.openwisp.org``

What Happened
-------------

Verified sequence of events:

1. The router was registered in OpenWISP for testing.
2. OpenWISP had a device-associated PassWall2 profile on the server side.
3. A configuration push affected the router's PassWall setup.
4. The user reported that PassWall became duplicated and stopped working.
5. Before the SSH ban was issued, emergency repair work had already been
   done outside the browser to remove duplicate anonymous PassWall2
   sections and stop/disable OpenWISP services on the router.
6. After that point, all further remediation was done only through the
   browser.
7. In router LuCI, ``OpenWISP -> Enable`` was set to ``Disabled``.
8. In OpenWISP admin, the device was deactivated.
9. In the OpenWISP VPN plugin, the device-specific ``Passwall2 profile``
   was deleted.
10. On the OpenWISP device page, ``Preview configuration`` later returned
    the dialog message ``No configuration available.``.
11. On the router PassWall page, ``Core RUNNING`` was confirmed.

Observed Impact
---------------

Verified impact:

- PassWall showed signs of duplicated global configuration in LuCI.
- Router-side PassWall behavior broke badly enough for the user to stop
  trusting direct automation.
- The user prohibited any further SSH usage because the incident happened
  during setup.

Root Cause
----------

High-confidence inference based on the verified UI state and remediation:

- The OpenWISP server had a PassWall2 profile bound to the device.
- That profile generated PassWall2 configuration intended for
  ``/etc/config/passwall2``.
- The generated config did not safely match the router's existing
  PassWall2 layout and resulted in duplicate anonymous ``global*`` style
  sections instead of a clean update.
- Once these duplicate sections existed, PassWall behavior became unstable
  or broken.

This root-cause explanation is an inference from the observed symptoms,
the server-side profile, and the effect of removing that profile. It is
not a line-by-line server trace.

Current Verified State
----------------------

As of the end of remediation on 2026-03-21:

- Router LuCI ``OpenWISP`` page shows ``Enable = Disabled``.
- Router LuCI ``PassWall 2`` page shows ``Core RUNNING``.
- OpenWISP device page shows the device as deactivated.
- The server-side ``Passwall2 profile`` for this router has been deleted.
- The OpenWISP PassWall2 profiles list showed ``0 Passwall2 profiles``
  immediately after deletion.
- ``Preview configuration`` on the device page showed the dialog ``No
  configuration available.``

Repository Follow-up Status
---------------------------

The incident history above remains accurate. Since the incident, the
repository has added follow-up safeguards and regression coverage intended
to reduce the chance of the same failure mode being reintroduced.

Implemented remediation in code and docs:

- Passwall2 management defaults to draft-only until an operator explicitly
  enables ``staged`` or ``live`` publication.
- Existing router UCI can be imported into draft mode before takeover,
  with an imported baseline and takeover diff shown in the admin.
- Duplicate imported managed singleton sections are preserved and block
  staged or live management until resolved.
- Live mode requires a staged transition first and an explicit
  confirmation in the admin form.
- Template detachment and deactivation handling now have automated
  regression tests covering managed-device deactivation and delete flows.

Still not fully remediated:

- The current workflow is still admin-driven and does not yet provide
  device-driven sync, automated conflict resolution, or automatic
  rollback.
- The original browser-only cleanup path from the incident has not been
  revalidated here end-to-end against a live router in this document.

Operational Meaning
-------------------

This is the most important practical conclusion for future agents:

- In the current state, OpenWISP is not generating any configuration for
  the device, so the specific server-side mechanism that broke PassWall is
  no longer present.
- Because the router-side OpenWISP agent is disabled, the server should
  not currently push anything back to the router.
- The remaining risk is mainly accidental re-enablement of the OpenWISP
  agent or reintroduction of a PassWall2 profile or other generated config
  on the server.

Unresolved Problem
------------------

The device record still exists in OpenWISP and could not be deleted
through the browser UI.

Verified UI inconsistency:

- The devices list showed the device as ``DEACTIVATED``.
- The delete workflow still responded with ``Cannot delete Device`` and
  claimed it was an active device.
- The list continued to show configuration status ``modified`` instead of
  reaching a clean ``deactivated`` config status.

As a result, the device remains registered in the server even though its
PassWall2 profile has been removed and its preview config is empty.

Status note for future readers:

- This section describes the state observed during the incident itself.
- It should not be read as a claim that the repository still lacks any
  fix.
- Current repository tests now cover the deactivation/delete regression
  path, but the exact browser-side scenario from the incident should still
  be rechecked during future validation work.

Guardrails for Future Agents
----------------------------

Until the user explicitly changes direction, future agents should follow
these rules:

- Do not use SSH for this router incident.
- Use interactive browser tooling only.
- Do not re-enable OpenWISP on the router casually.
- Do not recreate a PassWall2 profile for this device without a dedicated
  rollback plan.
- Before any future re-test, verify again that ``Preview configuration``
  stays empty or at minimum does not contain any PassWall2-related config.
- Do not write passwords, shared secrets, or private keys into repository
  files.

Safe Next Steps
---------------

If work resumes later, the safest sequence is:

1. Keep router-side OpenWISP disabled.
2. Investigate the server-side device deletion inconsistency from the
   OpenWISP admin UI or server logs.
3. Only after the device record is either removed or fully understood,
   consider any new enrollment or management test.
4. If management tests are resumed, capture the current PassWall state
   first and treat PassWall-related config as high-risk.
5. Use the implementation roadmap in
   ``docs/developer/passwall2-openwisp-implementation-plan.rst`` to
   separate immediate safety validation from broader product work.
