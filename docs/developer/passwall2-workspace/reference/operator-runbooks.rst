Operator Runbooks
=================

Purpose
-------

These runbooks describe how to operate the current narrow Passwall2 /
OpenWISP workflow safely during focused testing.

Global safety rules
-------------------

- keep the device profile in draft-only while editing or importing;
- import the current router ``/etc/config/passwall2`` before any staged or
  live takeover when the router already has a working local config;
- do not treat baseline materialization or rollout as live publication;
- do not treat recovery records as rollback execution;
- do not present router package status refresh or package upgrades as an
  automatic version-detection, background-polling, or autonomous
  fleet-policy feature.

Runbook 1 - Safe staged apply on one router
-------------------------------------------

Use this for the first router-impacting test on a device.

1. Confirm local validators are green:

   - ``bash ./run-qa-checks``
   - ``docker compose exec dashboard python manage.py check``
   - ``docker compose exec dashboard python manage.py test
     openwisp_vpn_plugin``

2. Open the device's Passwall2 profile in admin and keep
   ``management_mode`` in draft-only.
3. If the router already has a live Passwall2 config, run ``Import live
   UCI`` and paste the current ``/etc/config/passwall2`` content.
4. Review:

   - the stored redacted imported baseline;
   - the imported-vs-rendered diff;
   - the unresolved-conflict state on the latest snapshot.

5. If the latest snapshot still has unresolved conflicts, either keep the
   profile in draft-only or record explicit acknowledgement as a staff
   admin with a reason.
6. Switch the profile to ``staged`` only after the draft preview looks
   correct.
7. Record or create the staged request/apply action from admin.
8. Confirm the resulting apply job completed successfully and that the
   device now exposes only ``/etc/openwisp/passwall2.generated``.
9. Capture the linked recovery record ID if the staged apply succeeded.

Runbook 2 - Controlled live takeover on one router
--------------------------------------------------

Use this only after Runbook 1 succeeded on the same device.

1. Re-open the device profile and verify the last successful staged result
   still matches the current profile state.
2. Re-review the staged preview and the imported-vs-rendered diff.
3. Confirm there is a rollback plan available outside the product.
4. Use the explicit admin confirmation required for live takeover.
5. Save the profile into ``live`` mode only after the confirmation is
   checked.
6. Confirm on the router that ``/etc/config/passwall2`` now matches the
   intended managed outcome for that one device.
7. If the router behavior is not as expected, stop immediately and follow
   Runbook 4.

Runbook 3 - Explicit-list rollout halt and resume
-------------------------------------------------

Use this for the current narrow staged-only rollout slice.

1. Build explicit staged apply jobs only from devices that already passed
   the single-device staged workflow.
2. Create the rollout from the explicit list only; do not treat it as
   cohort discovery or live publication.
3. Start rollout execution and watch the per-device results.
4. If any device becomes blocked or errors, halt the rollout before
   allowing later devices to continue.
5. Inspect the blocked device:

   - if the profile changed, record a fresh staged request;
   - if import conflict state changed, re-import or re-acknowledge the
     latest snapshot as appropriate;
   - if device lifecycle or config-refresh state changed, resolve that
     condition first.

6. Resume only after the blocking device has a valid staged path again.
7. Keep the resulting evidence: rollout job ID, first blocked device, halt
   reason, and successful resume note.

Runbook 4 - Recovery and rollback posture
-----------------------------------------

Current boundary:

- the repo records recovery provenance for successful staged apply
  attempts;
- the repo does not execute rollback for the operator.

Use this runbook when a staged or live change must be unwound.

1. Stop further router-impacting actions in OpenWISP for the device.
2. Capture the relevant evidence before changing anything else:

   - latest import snapshot ID;
   - last accepted request ID;
   - last apply job ID;
   - recovery record ID and rendered-config hash.

3. Restore the router using the operator's out-of-band method:

   - local console;
   - SSH session;
   - previously saved known-good config file;
   - device image rollback process outside this repo.

4. After the router is stable again, import the restored
   ``/etc/config/passwall2`` back into the profile while staying in
   draft-only mode.
5. Re-run the staged workflow before considering another live takeover.

Runbook 5 - Incident response for a broken router after Passwall2 change
------------------------------------------------------------------------

Use this when the router loses expected traffic behavior, management
reachability, or proxy correctness after a Passwall2 operation.

1. Halt any active rollout touching related devices.
2. Freeze the affected profile in draft-only unless a forensic reason
   requires preserving the current state temporarily.
3. Collect:

   - router hostname / device name;
   - latest import snapshot ID;
   - request/apply/rollout/recovery record IDs;
   - rendered diff or preview used before the change;
   - exact time of the last staged or live operation.

4. Restore router service using Runbook 4.
5. Record the symptom, recovery path, and whether the issue came from:

   - takeover mismatch;
   - unresolved import ambiguity;
   - blocked-but-bypassed operator workflow outside product rules;
   - router-local package/runtime drift unrelated to config shape.

6. Do not resume testing on similar routers until the cause is understood
   well enough to update tests, docs, or safeguards.

Package version management boundary
-----------------------------------

The current product surface in this repo manages Passwall2 configuration
and also provides a per-device admin-triggered router package upgrade
action.

Implications:

- there are current admin buttons that queue OpenWISP SSH ``custom``
  commands to refresh package status and to run ``opkg update`` plus
  ``opkg upgrade`` for installed Passwall2/Xray/sing-box package targets
  on one router;
- version comparison remains review-based through the latest
  package-status snapshot or explicit-list batch result; the admin surface
  does not offer automatic stale-version detection or background polling
  before the action;
- the explicit-list batch upgrade path is intentionally stricter than the
  one-device button: each selected profile must already have a latest
  successful non-stale status snapshot that reports at least one supported
  update, otherwise that profile is recorded as blocked in the batch
  result;
- do not label package management as autonomous or fleet-policy-driven
  until dedicated real-router evidence exists for that wider scope.

Runbook 6 - Explicit-list router package refresh and upgrade
------------------------------------------------------------

Use this when the operator needs a controlled multi-router package check
or upgrade across a selected list of devices.

1. Select the target Passwall2 profiles explicitly from the profile
   changelist; do not treat this as cohort discovery.
2. Run the package-status refresh batch first and wait for the linked
   command records to complete.
3. Review the batch job plus per-profile results:

   - confirm each router has a latest successful status snapshot;
   - confirm the snapshot is fresh enough for the current maintenance
     window;
   - confirm the reported upgradable packages match the intended router
     action.

4. Start the package-upgrade batch only for the selected profiles after
   that review.
5. If any selected profile is recorded as blocked, stop and inspect the
   reason before retrying:

   - missing status snapshot;
   - in-progress or failed latest refresh;
   - stale latest snapshot;
   - latest snapshot reporting no supported updates.

6. Keep the resulting evidence: batch job ID, blocked-count or
   partial-count, per-profile result rows, and linked command outputs.
