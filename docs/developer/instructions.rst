Developer Docs
==============

.. include:: ../partials/developer-docs.rst

.. contents:: **Table of Contents**:
    :depth: 2
    :local:

Incident Reports
----------------

.. toctree::
    :maxdepth: 1

    ./openwisp-passwall-incident-2026-03-21.rst
    ./passwall2-support-matrix-and-invariants.rst
    ./passwall2-openwisp-architecture.rst
    ./passwall2-openwisp-implementation-plan.rst
    ./passwall2-workspace/index.rst

Passwall2 Workspace
-------------------

For ongoing session continuity, detailed status tracking, and safe restart
of future work, use the dedicated workspace in
``docs/developer/passwall2-workspace/``.

This workspace is for reference and execution tracking only. It must stay
aligned with the authoritative Passwall2 developer docs and must not
become a second source of truth for support claims or architecture
decisions.

For a developer or AI-agent takeover, start with
``docs/developer/passwall2-workspace/reference/handoff-summary.rst`` and
then follow the workspace startup order from
``docs/developer/passwall2-workspace/reference/session-start-checklist.rst``.

Passwall2 OpenWISP Baseline
---------------------------

This repository is no longer documenting a placeholder Passwall2
extension. It is effectively based on Docker OpenWISP ``25.10.2``, with
``plugins/python/openwisp_vpn_plugin`` providing the current Passwall2
behavior through a separate plugin/customization layer.

Implemented now
~~~~~~~~~~~~~~~

- Every OpenWISP device gets a server-side ``Passwall2 profile``.
- The device admin includes inline Passwall2 controls and links to the
  full profile editor.
- The plugin renders managed Passwall2 ``global``, ``global_forwarding``,
  ``nodes``, ``subscribe_list``, and ``socks`` sections.
- Publication is gated by explicit ``management_mode`` values:

  - ``disabled`` keeps the profile as draft only.
  - ``staged`` publishes to ``/etc/openwisp/passwall2.generated``.
  - ``live`` publishes to ``/etc/config/passwall2``.

- The current safe publication boundary remains device-bound:
  ``Passwall2Profile`` -> ``get_passwall2_context()`` -> managed template.
- Existing router UCI can be imported into draft mode from the admin UI.
- Unsupported imported sections are preserved as raw UCI so the rendered
  draft does not silently drop them.
- The admin shows both a rendered preview and an imported-vs-rendered
  diff.
- Latest import conflicts now have an explicit admin-only acknowledgement
  state with actor, timestamp, and reason; staged/live stays blocked until
  the latest snapshot is clean or that acknowledgement is recorded.
- Template binding is opt-in and detached again when management is
  disabled or the device/config is deactivated.

Current limitations
~~~~~~~~~~~~~~~~~~~

- Import is still operator-driven by pasting ``/etc/config/passwall2``
  into the admin form; there is no device-driven pull/sync path yet.
- Import now keeps append-only snapshots plus conservative reconcile for
  managed children, but conflict handling is still intentionally narrow
  and admin-led.
- Conflict handling remains limited to the currently persisted snapshot
  slice: duplicate managed singletons, preserved-existing managed
  children, selected main-node ambiguity, and explicit admin
  acknowledgement of the latest stored conflict state.
- Imported router state may contain sensitive operational data, so widened
  storage, sharing, and router-facing API exposure remain blocked until
  the current redaction/access rules are broadened into a fuller retention
  and access policy.
- Rollback remains an operational procedure, not a complete
  OpenWISP-managed transaction with automatic restore.
- The current domain model covers the main profile, node, subscription,
  and socks-service workflows, but not the full Passwall2 feature surface.
- There is no reusable shared or baseline Passwall2 profile yet; rollout
  is still bounded to one device profile at a time.
- The current exposed workflow is Django-admin-centric; a stable shared
  service and API surface is still planned work.

Planned next work
~~~~~~~~~~~~~~~~~

The normative contract for future Passwall2/OpenWISP coding is tracked in
``docs/developer/passwall2-support-matrix-and-invariants.rst``.

That document records the safe publication boundary, current support
status, explicit invariants, file-level hotspots, and the mandatory gated
order for new implementation work.

The implementation roadmap is tracked in
``docs/developer/passwall2-openwisp-implementation-plan.rst``.

The recommended target architecture and rollout guidance are tracked in
``docs/developer/passwall2-openwisp-architecture.rst``.

What must happen first:

- support matrix and invariants;
- centralized safety services;
- import snapshot/history plus conservative conflict handling closure for
  the current device-bound workflow;
- per-device native-like UI expansion.

What must not be coded yet:

- baseline materialization across devices before the earlier gates close;
- rollout/apply/rollback jobs before baseline-to-device drafts are safe;
- router-facing baseline or rollout API entry points before the same gates
  close.

The target end state is robust Passwall2 management through OpenWISP with:

- progressive native-like Passwall UI for supported sections rather than
  raw config editing only;
- a reusable baseline layer that materializes into device drafts instead
  of bypassing device safety;
- device-driven sync and import;
- an explicit support matrix and unsupported-section policy;
- conflict detection and resolution workflows;
- a shared service layer with a controlled API surface;
- staged/apply/live/rollback orchestration; and
- end-to-end validation plus operational readiness guidance.

Passwall2 Safety Workflow
-------------------------

The Passwall2 plugin now uses an explicit safety workflow to avoid
repeating the incident documented above.

When testing or operating Passwall2 management, follow this order:

1. Keep the profile in ``Draft only`` while editing or importing.
2. If the router already has a working ``/etc/config/passwall2``, use the
   admin-side ``Import live UCI`` action first so the profile adopts the
   current config into the server-side model.
3. Review both the stored redacted import baseline and the ``Imported vs
   rendered diff`` after import. This makes takeover-visible changes
   explicit before anything is published back to the router.
4. Review the rendered preview after import and confirm that unsupported
   sections were preserved.
5. If the latest snapshot still records unresolved conflicts, either keep
   the profile in draft mode or record an explicit admin acknowledgement
   with actor, timestamp, and reason before staged/live review proceeds.
6. Use ``Publish to a safe staging file on the router`` before any live
   takeover. This writes the generated file to
   ``/etc/openwisp/passwall2.generated`` instead of replacing the active
   Passwall2 config.
7. Use ``Replace /etc/config/passwall2 on the router`` only after the
   staged preview has been reviewed, the diff is understood, and a
   rollback plan exists. In the current admin workflow, the form requires
   an explicit confirmation checkbox before switching a profile into
   ``live`` mode, and that workflow only allows ``live`` after an
   already-saved ``staged`` profile.

Architecture guidance for future work
-------------------------------------

Recommended direction:

- Keep the current device-specific ``Passwall2Profile`` as the last
  reviewable publication boundary.
- Treat ``docs/developer/passwall2-support-matrix-and-invariants.rst`` as
  the normative contract before widening scope.
- Add any future shared or baseline profile as a higher-level source that
  fans out into device drafts, not as a direct global publisher.
- Pursue native-like Passwall UX progressively by modeling the most
  important sections first and keeping raw-UCI fallback for unsupported
  features.
- Align broad rollout with OpenWISP reuse primitives such as shared
  templates, default templates, and device groups, but keep staged and
  live promotion device-safe.

What should not be done:

- Do not implement a bulk path that writes baseline output straight to
  ``/etc/config/passwall2`` for many routers at once.
- Do not weaken staged-vs-live separation, takeover review, or duplicate
  singleton blocking in order to simplify rollout.
- Do not advertise full Passwall2 parity until a section-by-section
  support matrix exists.
- Do not start baseline, rollout, or router-facing API work before the
  earlier contract gates are closed.

OpenWISP-informed rollout practice
----------------------------------

The official OpenWISP documentation emphasizes reusable templates, device
groups, device configuration status, deliberate push setup, and safe
config testing. For Passwall2 work in this repository, that implies:

- use baseline revisions and cohort targeting to reduce repetition, but
  roll them out in canary-first batches rather than fleet-wide live
  updates;
- treat ``modified``, ``applied``, and ``error`` device status as rollout
  gate signals, not passive observability;
- keep the device agent's config testing enabled unless there is a
  documented, reviewed reason to disable it;
- verify management reachability and ``management_interface`` before
  trusting automated push behavior;
- import live router UCI before takeover whenever a router already has a
  working Passwall2 setup.

Important operational rule:

- The Passwall2 template is no longer attached automatically to every
  OpenWrt config. Publication happens only when the profile
  ``management_mode`` is set to ``staged`` or ``live``.
- Live takeover is intentionally a second step in the current admin
  workflow. There, a profile is first saved in ``staged`` mode and then
  explicitly confirmed before switching to ``live``.
- If imported raw sections still contain duplicate managed singleton
  sections such as extra ``global`` or ``global_forwarding`` blocks, keep
  the profile in draft mode until they are reviewed, or record an explicit
  acknowledgement for the latest snapshot when the current narrow
  device-bound workflow allows it.
- The current repo manages Passwall2 configuration and also provides a
  per-device admin action that queues OpenWISP SSH commands to refresh
  router package status and to run ``opkg update`` plus ``opkg upgrade``
  for installed Passwall2/Xray/sing-box package targets on that router.
- The current admin surface can now manually refresh installed and
  upgradable status for those fixed package targets on one router before
  the upgrade action is requested, but it still does not provide automatic
  version detection or fleet-wide package orchestration.

.. include:: ../partials/updating-host-file.rst

When ``SSL_CERT_MODE=SelfSigned`` is used for local browser testing, the
nginx container generates an ``OpenWISP Dev Local CA`` root certificate
plus SAN server certificates for the configured dashboard and API domains.
Trust that root CA on the host OS before validating browser flows,
otherwise dashboard charts, API fetches, and websocket notifications may
fail with certificate authority errors even though the application stack
itself is healthy.

Building and Running Images
---------------------------

1. Install Docker.
2. In the root directory of the repository, run ``make develop``. Once the
   containers are ready, you can test them by accessing the domain names
   of the modules.

.. important::

    - The default username and password are ``admin``.
    - The default domains are ``dashboard.openwisp.org`` and
      ``api.openwisp.org``.
    - You will need to repeat step 2 each time you make changes and want
      to rebuild the images.
    - If you want to perform actions such as cleaning everything produced
      by ``docker-openwisp``, please refer to the :ref:`makefile options
      <docker_make_options>`.

Running Tests
-------------

You can run tests using either ``geckodriver`` (Firefox) or
``chromedriver`` (Chromium).

**Chromium is preferred as it also checks for console log errors.**

Using Chromedriver
~~~~~~~~~~~~~~~~~~

Install WebDriver for Chromium for your browser version from
https://chromedriver.chromium.org/home and extract ``chromedriver`` to one
of directories from your ``$PATH`` (example: ``~/.local/bin/``).

Using Geckodriver
~~~~~~~~~~~~~~~~~

Install Geckodriver for Firefox for your browser version from
https://github.com/mozilla/geckodriver/releases and extract
``geckodriver`` to one of directories from your ``$PATH`` (example:
``~/.local/bin/``).

Finish Setup and Run Tests
~~~~~~~~~~~~~~~~~~~~~~~~~~

1. Install test requirements:

   .. code-block:: bash

       python3 -m pip install -r requirements-test.txt

2. (Optional) Modify configuration options in ``tests/config.json``:

   .. code-block:: yaml

       driver: Name of the driver to use for tests, "chromium" or "firefox"
       logs: Print container logs if an error occurs
       logs_file: Location of the log file for saving logs generated during tests
       headless: Run Selenium Chrome driver in headless mode
       load_init_data: Flag for running tests/data.py, only needs to be done once after database creation
       app_url: URL to reach the admin dashboard
       username: Username for logging into the admin dashboard
       password: Password for logging into the admin dashboard
       services_max_retries: Maximum number of retries to check if services are running
       services_delay_retries: Delay time (in seconds) for each retry when checking if services are running

3. Run tests with:

   .. code-block:: bash

       make runtests

4. To run a single test suite, use the following command:

   .. code-block:: bash

       python3 tests/runtests.py <TestSuite>.<TestCase>

Run Quality Assurance Checks
----------------------------

We use `shfmt <https://github.com/mvdan/sh#shfmt>`__ to format shell
scripts and `hadolint <https://github.com/hadolint/hadolint#install>`__ to
lint Dockerfiles.

To format all files, run:

.. code-block:: bash

    ./qa-format

To run quality assurance checks, use the ``run-qa-checks`` script:

.. code-block:: bash

    # Run QA checks before committing code
    ./run-qa-checks

.. _docker_make_options:

Makefile Options
----------------

Most commonly used:

- ``make start [USER=docker-username] [TAG=image-tag]``: Start OpenWISP
  containers on your server.
- ``make pull [USER=docker-username] [TAG=image-tag]``: Pull images from
  the registry.
- ``make stop``: Stop OpenWISP containers on your server.
- ``make develop``: Bundle all the commands required to build the images
  and run containers.
- ``make runtests``: Start containers and run test cases to ensure all
  services are working. It stops containers after the test suite passes.
- ``make clean``: Aggressively purge all containers, images, volumes, and
  networks related to ``docker-openwisp``.

Other options:

- ``make publish [USER=docker-username] [TAG=image-tag]``: Build, test,
  and publish images.
- ``make python-build``: Generate a random Django secret and set it in the
  ``.env`` file.
- ``make nfs-build``: Build the OpenWISP NFS server image.
- ``make base-build``: Build the OpenWISP base image. The base image is
  used in other OpenWISP images.
- ``make compose-build``: (default) Build OpenWISP images for development.
- ``make develop-runtests``: Similar to ``runtests``, but it doesn't stop
  the containers after running the tests, which may be desired for
  debugging and analyzing failing container logs.
- ``make develop-pythontests``: Similar to ``develop-runtests``, but it
  requires containers to be already running.
