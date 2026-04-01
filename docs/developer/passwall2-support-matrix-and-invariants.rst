Passwall2 Support Matrix and Safety Invariants
==============================================

This document is the normative contract for future Passwall2/OpenWISP work
in this repository. If a future implementation idea conflicts with this
file, this file wins until the repository state, tests, and companion docs
are updated deliberately.

Purpose
-------

This contract exists to keep future work code-safe:

- it states the current publication boundary that is safe today;
- it records which workflows are supported, partial, or intentionally
  absent;
- it turns hidden safety assumptions into explicit invariants;
- it defines the only approved implementation order for deeper Passwall2
  work;
- it identifies stop conditions that must halt coding before router-facing
  risk is widened.

Evidence Base
-------------

The statements below are grounded in the current repository state,
especially:

- ``plugins/python/openwisp_vpn_plugin/constants.py``;
- ``plugins/python/openwisp_vpn_plugin/models.py``;
- ``plugins/python/openwisp_vpn_plugin/context.py``;
- ``plugins/python/openwisp_vpn_plugin/services.py``;
- ``plugins/python/openwisp_vpn_plugin/safety.py``;
- ``plugins/python/openwisp_vpn_plugin/forms.py``;
- ``plugins/python/openwisp_vpn_plugin/admin.py``;
- ``plugins/python/openwisp_vpn_plugin/parsers/uci.py``;
- ``plugins/python/openwisp_vpn_plugin/template_sync.py``;
- ``plugins/python/openwisp_vpn_plugin/signals.py``;
- ``plugins/python/openwisp_vpn_plugin/renderers/uci.py``;
- ``plugins/python/openwisp_vpn_plugin/utils.py``;
- ``plugins/python/openwisp_vpn_plugin/tests.py``.

Evidence decision rule
~~~~~~~~~~~~~~~~~~~~~~

- classify a surface as ``supported`` only when the current repository has
  both a real code path and at least one regression test that exercises
  the current device-bound workflow for the documented surface;
- if code exists but regression evidence is still thin, classify
  conservatively as ``partial`` or keep the behavior listed as an evidence
  gap rather than upgrading it to ``supported``;
- ``supported`` in this contract never means full Passwall2 or LuCI
  parity. It means the documented subset is implemented and exercised on
  the current per-device workflow.

Safety notice taxonomy
~~~~~~~~~~~~~~~~~~~~~~

- ``blocked`` means the workflow must stop before publish/promotion or
  save;
- ``warning`` means the workflow succeeded but surfaced a review-relevant
  safety condition;
- ``operator-action-required`` means an explicit human confirmation or
  review step is still required before the risky next step.

Current shared safety seams
~~~~~~~~~~~~~~~~~~~~~~~~~~~

- ``safety.py`` owns the current shared taxonomy plus decisions for
  management-mode transitions, publication requirements, import singleton
  conflict notices, config-refresh eligibility, deactivation-lock scope,
  and template/lifecycle binding decisions;
- ``models.py``, ``forms.py``, ``services.py``, ``signals.py``,
  ``template_sync.py``, and ``admin.py`` now consume that shared safety
  seam instead of re-encoding the same router-impacting rules
  independently.

Current Safe Publication Boundary
---------------------------------

The safe publication boundary is device-bound today:

``Passwall2Profile`` -> ``get_passwall2_context()`` -> managed OpenWISP
template.

In current code, that means:

- each ``Device`` owns one ``Passwall2Profile``;
- rendered output is derived from that profile and injected through
  ``get_passwall2_context()``;
- template publication is attached or detached by template-sync and signal
  code;
- publication target is chosen by ``management_mode`` and remains scoped
  to one device config at a time.

No shared baseline object, cohort rollout publisher, rollback job, or
external API currently sits on the safe side of this boundary.

Current Capability Matrix
-------------------------

Acceptance labels
~~~~~~~~~~~~~~~~~

- ``supported``: create/import/render/review/publish expectations are
  explicit for the documented surface and are exercised by current code
  plus regression tests on the current device-bound workflow;
- ``partial``: some current behavior exists, but coverage, workflow
  breadth, safety depth, or conflict/history semantics are incomplete;
- ``preserved-raw``: imported content is kept in ``raw_sections`` and
  rendered back out so that unsupported content is not silently lost, but
  there is no first-class structured modeling or parity claim for that
  content;
- ``blocked``: the repository does not currently provide that workflow, or
  the workflow is intentionally not allowed before later gates close.

Section-by-section support matrix
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``Passwall2Profile`` bootstrap and per-device ownership
    Status: ``supported``

    Expectations:

    - each device gets one server-side ``Passwall2Profile`` on create, and
      existing devices can be backfilled;
    - the profile remains the last reviewable publication unit.

    Evidence:

    - code: ``signals.py`` and ``models.py``;
    - tests: ``test_device_creation_creates_profile`` and
      ``test_existing_devices_are_backfilled_with_missing_profiles``.

``global`` managed singleton
    Status: ``supported`` for the currently modeled singleton fields

    Current modeled fields:

    - ``enabled``, ``localhost_proxy``, ``client_proxy``,
      ``socks_enabled``, ``acl_enable``, ``node``,
      ``direct_dns_protocol``, ``direct_dns_query_strategy``,
      ``remote_dns_protocol``, ``remote_dns``,
      ``remote_dns_query_strategy``, ``dns_hosts``, and ``loglevel``.

    Expectations:

    - the first imported ``global`` section is mapped into structured
      profile state;
    - the structured singleton renders back into the managed config and
      appears in takeover diff review;
    - extra imported ``global`` sections are not treated as additional
      modeled support.

    Evidence:

    - code: ``services.py`` ``PROFILE_GLOBAL_FIELDS`` plus
      ``renderers/uci.py`` ``_render_global_section``;
    - tests: ``test_renderer_renders_global_nodes_and_subscriptions`` and
      ``test_import_adopts_existing_uci_and_preserves_raw_sections``.

``global_forwarding`` managed singleton
    Status: ``partial`` for the current narrowed managed scope

    Current modeled fields:

    - ``accept_icmp``.

    Expectations:

    - the first imported ``global_forwarding`` section is mapped into
      structured profile state for ``accept_icmp`` only;
    - the structured singleton renders that managed field into the current
      per-device publish path;
    - non-scoped ``global_forwarding`` defaults and fixed renderer
      defaults such as redir-port ranges remain current implementation
      defaults or preserved raw fallback, not a broader structured support
      claim.

    Evidence:

    - code: ``services.py`` ``PROFILE_FORWARDING_FIELDS`` plus
      ``renderers/uci.py`` ``_render_global_forwarding_section``;
    - tests: ``test_renderer_renders_global_nodes_and_subscriptions`` and
      ``test_import_adopts_existing_uci_and_preserves_raw_sections``.

``nodes`` sections
    Status: ``supported`` for the currently modeled fields plus
    per-section ``extra_options``

    Current modeled fields:

    - ``remarks``, ``type``/``client_type``, ``protocol``, ``address``,
      ``port``, and ``group``.

    Expectations:

    - nodes can be created and edited through the structured model;
    - imported ``nodes`` sections map into structured children;
    - ``extra_options`` provides raw option pass-through for node-level
      options that are not first-class fields.

    Evidence:

    - code: ``models.py`` ``Passwall2Node``, ``services.py``
      ``NODE_FIELDS``, and ``renderers/uci.py`` ``_render_node``;
    - tests: ``test_renderer_renders_global_nodes_and_subscriptions`` and
      ``test_import_adopts_existing_uci_and_preserves_raw_sections``.

``subscribe_list`` sections
    Status: ``supported`` for the currently modeled fields plus
    per-section ``extra_options``

    Current modeled fields:

    - ``remark``/``name``, ``url``, ``allowInsecure``, ``access_mode``,
      ``user_agent``, ``auto_update``, ``week_update``, ``time_update``,
      ``interval_update``, ``filter_keyword_mode``, ``filter_keep_list``,
      and ``filter_discard_list``.

    Expectations:

    - subscription rows can be created and edited through the structured
      model;
    - imported list filters are converted into newline-delimited admin
      fields and rendered back as UCI lists;
    - ``extra_options`` allows raw option pass-through without claiming
      full section parity.

    Evidence:

    - code: ``models.py`` ``Passwall2Subscription``, ``services.py``
      ``SUBSCRIPTION_FIELDS``, and ``renderers/uci.py``
      ``_render_subscription``;
    - tests: ``test_renderer_renders_global_nodes_and_subscriptions`` and
      ``test_import_adopts_existing_uci_and_preserves_raw_sections``.

``socks`` sections
    Status: ``supported`` for the currently modeled fields plus
    per-section ``extra_options``

    Current modeled fields:

    - ``enabled``, ``node``, and ``port``.

    Expectations:

    - socks listeners can be created and edited through the structured
      model;
    - imported socks sections map back to a profile node by imported UCI
      name;
    - the current admin form restricts node selection to nodes from the
      same profile.

    Evidence:

    - code: ``models.py`` ``Passwall2SocksService``, ``services.py``
      ``SOCKS_FIELDS``, ``renderers/uci.py`` ``_render_socks_service``,
      and ``forms.py`` ``Passwall2SocksServiceAdminForm``;
    - tests: ``test_renderer_renders_global_nodes_and_subscriptions``,
      ``test_import_adopts_existing_uci_and_preserves_raw_sections``, and
      ``test_socks_service_form_limits_node_choices_to_profile_nodes``.

``global_other`` managed subset
    Status: ``partial``

    Current modeled fields:

    - ``auto_detection_time``, ``show_node_info``, and
      ``packet_steering``.

    Expectations:

    - the managed profile now renders those three options through a
      structured, per-device admin workflow;
    - import maps only those three options into structured profile state;
    - all remaining ``global_other`` keys stay in explicit preserved-raw
      fallback behavior and are not upgraded into a broader parity claim.

    Evidence:

    - code: ``models.py`` ``Passwall2Profile``, ``services.py``
      ``SUPPORTED_GLOBAL_OTHER_FIELDS``, and ``renderers/uci.py``
      ``_render_global_other_section``;
    - tests: ``test_renderer_renders_global_nodes_and_subscriptions``,
      ``test_renderer_uses_static_default_sections_without_preserved_raw_content``,
      ``test_import_adopts_existing_uci_and_preserves_raw_sections``, and
      ``test_profile_form_exposes_managed_global_other_fields_only``.

Static default sections rendered when ``raw_sections`` is empty
    Status: ``partial``

    Current section set:

    - ``global_haproxy``, ``global_delay``, ``global_xray``,
      ``global_rules``, ``global_app``, ``global_subscribe``, and
      ``global_singbox``.

    Expectations:

    - these sections are renderer-provided implementation defaults used
      when preserved raw content is absent;
    - they are rendered into the current config output, but they are not
      yet a first-class import/edit/diff support surface in the structured
      model.

Current narrowed M4 closeout interpretation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

- ``M4`` is effectively complete only for the current narrowed per-device
  slice: ``global_other.auto_detection_time``,
  ``global_other.show_node_info``, ``global_other.packet_steering``, and
  ``global_forwarding.accept_icmp``;
- all other ``global_other`` keys remain out of scope for this closeout
  and must stay explicit preserved-raw fallback rather than broadened
  structured support;
- non-scoped ``global_forwarding`` defaults remain out of scope for this
  closeout and must stay fixed-default or preserved-raw behavior rather
  than new managed coverage;
- static default sections remain implementation defaults only and are not
  part of this ``M4`` closure claim;
- this interpretation does not widen the publication boundary beyond
  ``Passwall2Profile`` -> ``get_passwall2_context()`` -> managed template;
- baseline/materialization, fleet behavior, rollout/apply/rollback, and
  API widening remain blocked.

      Evidence:

      - code: ``constants.py`` ``DEFAULT_STATIC_SECTIONS`` and
        ``renderers/uci.py`` fallback behavior;
      - tests:
        ``test_renderer_uses_static_default_sections_without_preserved_raw_content``.

Unsupported imported section types
    Status: ``preserved-raw``

    Expectations:

    - imported section types outside the managed set remain stored in
      ``raw_sections``;
    - those sections are rendered back out so unsupported content is not
      silently dropped;
    - preserved-raw content does not become a first-class support claim or
      a reason to describe the UI as native-like parity.

    Evidence:

    - code: ``services.py`` ``MANAGED_SECTION_TYPES`` and
      ``_build_raw_sections`` plus ``renderers/uci.py``
      ``_render_raw_section``;
    - tests:
      ``test_import_adopts_existing_uci_and_preserves_raw_sections``.

Extra imported managed singleton sections beyond the first
    Status: ``preserved-raw`` on import and ``blocked`` for staged/live
    promotion until acknowledged or replaced by a newer clean snapshot

    Expectations:

    - the first imported singleton maps into structured state for the
      currently modeled subset;
    - extra imported singleton sections are preserved raw with a warning;
    - unresolved import conflict state for these duplicate managed
      singleton cases is now persisted on the latest import snapshot for
      later review;
    - staged/live remains blocked through the shared validation path while
      those unresolved conflicts remain unacknowledged on the latest
      snapshot;
    - any acknowledgement must stay admin-only and record actor,
      timestamp, and reason on that latest snapshot.

    Evidence:

    - code: ``services.py`` ``import_passwall2_uci()`` and
      ``_build_raw_sections``, and ``safety.py``
      ``evaluate_management_mode_transition``;
    - tests:
      ``test_import_warns_and_deduplicates_managed_global_sections``,
      ``test_duplicate_imported_global_forwarding_sections_are_preserved_and_blocked``,
      ``test_duplicate_imported_global_other_sections_are_preserved_and_blocked``,
      ``test_duplicate_managed_singletons_block_staged_or_live_management``,
      and ``test_save_blocks_staged_with_duplicate_managed_singletons``.

Workflow-level classification
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Admin-side text import of existing ``/etc/config/passwall2``
    Status: ``partial``

    Expectations:

    - the current admin workflow accepts pasted UCI text and maps
      supported surfaces into the structured profile;
    - unsupported sections are preserved raw instead of being silently
      dropped;
    - successful import appends a snapshot/history record for later
      review;
    - new imports no longer duplicate raw imported UCI into profile-level
      fallback storage;
    - parse/validation errors fail closed and surface back to the
      operator;
    - the workflow resets publication back to draft-only and now
      reconciles managed children without silent destructive replacement.

    Evidence:

    - code: ``admin.py`` import view, ``services.py``
      ``import_passwall2_uci()``, ``safety.py``, ``models.py``, and
      ``parsers/uci.py``;
    - tests:
      ``test_import_adopts_existing_uci_and_preserves_raw_sections``,
      ``test_import_creates_append_only_snapshots_and_redacts_sensitive_review``,
      ``test_import_reconciles_existing_children_without_destructive_replacement``,
      ``test_import_view_shows_validation_errors_instead_of_500``, and
      ``test_invalid_import_fails_closed_without_replacing_existing_children``.

Admin-triggered live router import of ``/etc/config/passwall2``
    Status: ``partial`` for the current per-device SSH-backed fetch/import
    workflow

    Expectations:

    - the current admin workflow can queue an OpenWISP
      ``connection.Command(type="custom")`` record that reads
      ``/etc/config/passwall2`` from one router through an enabled SSH
      device connection;
    - when that command succeeds, the plugin extracts the fetched UCI text
      and feeds it into the same ``import_passwall2_uci()`` safety path
      used by manual text import;
    - successful fetch/import creates the usual append-only import
      snapshot/history record and resets publication back to draft-only;
    - failures stay per-device and reviewable through the linked command
      output and readonly import-operation record;
    - this is still not continuous sync, fleet polling, or automatic
      bidirectional reconciliation.

    Evidence:

    - code: ``Passwall2RouterConfigImportOperation``,
      ``create_passwall2_router_config_import_operation``,
      ``process_passwall2_router_config_import_operation``, ``signals.py``
      command post-save hook, and
      ``Passwall2ProfileAdmin.import_live_uci_view``;
    - tests: targeted regression coverage validates command creation,
      missing-connection guards, duplicate in-progress blocking,
      success/failure result processing, and the admin POST path.

Superuser-only full raw UCI editor for one device draft
    Status: ``supported`` for the current per-device admin round-trip
    workflow

    Expectations:

    - the current admin workflow exposes a full unredacted
      ``/etc/config/passwall2`` textarea for one device draft only;
    - the editor is superuser-only because it may expose secrets and other
      sensitive imported values;
    - saving feeds the entire textarea back through
      ``import_passwall2_uci()`` so the existing snapshot, reconcile,
      diff, and staged/live safety gates remain in force;
    - this path can preserve unsupported sections plus explicit omission
      of renderer-provided static default sections for the current device
      draft, but it is still not a claim of full structured Passwall2 or
      LuCI parity.

    Evidence:

    - code: ``Passwall2ProfileAdmin.edit_full_uci_view``,
      ``Passwall2FullConfigForm``, ``import_passwall2_uci()``,
      ``renderers/uci.py``, and the raw-section suppression marker in
      ``constants.py``;
    - tests: ``test_profile_admin_exposes_full_uci_editor_control``,
      ``test_full_uci_editor_view_prefills_rendered_config_for_superuser``,
      ``test_full_uci_editor_view_requires_superuser``,
      ``test_full_uci_editor_view_imports_full_config_into_draft``,
      ``test_full_uci_editor_view_can_suppress_default_static_sections``,
      and
      ``test_full_uci_editor_view_shows_validation_errors_instead_of_500``.

``management_mode`` draft/staged/live publication path
    Status: ``supported`` on the current per-device admin workflow

    Expectations:

    - ``disabled`` stays draft-only;
    - ``staged`` publishes to ``/etc/openwisp/passwall2.generated``;
    - ``live`` publishes to ``/etc/config/passwall2`` only after a prior
      staged save and explicit live confirmation in the admin workflow.

    Evidence:

    - code: ``models.py`` ``target_path`` and validation logic,
      ``context.py``, ``forms.py``, and ``safety.py``;
    - tests: ``test_context_function_returns_rendered_passwall2_file``,
      ``test_live_management_uses_live_passwall2_path``,
      ``test_model_validation_blocks_live_without_staged_transition``,
      ``test_save_blocks_live_without_staged_transition``,
      ``test_live_mode_requires_staged_transition_first``,
      ``test_live_mode_requires_explicit_takeover_confirmation_after_staging``,
      and
      ``test_live_mode_accepts_explicit_takeover_confirmation_after_staging``.

Router package status review or upgrade of Passwall2/Xray/sing-box
    Status: ``supported`` for the current per-device plus explicit-list
    admin-triggered ``opkg`` workflow

    Expectations:

    - current repo evidence includes per-device admin actions that create
      append-only package-status snapshots and package-upgrade audits,
      each linked to an underlying OpenWISP
      ``connection.Command(type="custom")`` record;
    - the status-refresh action runs ``opkg update`` and records installed
      plus upgradable state for the fixed targets on one router so the
      operator can review the latest result before requesting an upgrade;
    - the router-side command runs ``opkg update`` and upgrades only the
      installed fixed targets ``luci-app-passwall2``, ``passwall2``,
      ``xray-core``, ``xray``, and ``sing-box``;
    - the current admin changelist also exposes explicit-list batch jobs
      and per-profile result records for selected-device status refreshes
      and upgrades;
    - explicit-list batch upgrade remains intentionally stricter than the
      single-device button: it requires the latest status snapshot for
      each selected profile to be successful, non-stale, and to report at
      least one supported update before that profile can be queued;
    - the current admin surface still does not provide background polling,
      automatic version detection across the park, or autonomous
      fleet-wide package policy.

    Evidence:

    - code: ``Passwall2PackageStatusSnapshot``,
      ``Passwall2PackageUpgradeOperation``, ``Passwall2PackageBatchJob``,
      ``Passwall2PackageBatchResult``,
      ``create_passwall2_package_status_snapshot``,
      ``create_passwall2_package_upgrade_operation``,
      ``create_passwall2_package_batch_job``,
      ``Passwall2ProfileAdmin.refresh_package_status_view``,
      ``Passwall2ProfileAdmin.upgrade_packages_now_view``, and changelist
      batch actions integrate with the existing OpenWISP connection
      command subsystem;
    - tests: targeted regression coverage validates command creation,
      package-status parsing, missing-connection guards, duplicate
      in-progress blocking, append-only behavior, stale-status handling,
      and both the per-device admin POST paths plus the explicit-list
      batch admin actions.

Imported-vs-rendered diff and takeover review
    Status: ``supported`` for the current admin takeover workflow

    Expectations:

    - imported source UCI is retained in append-only snapshot history;
    - review surfaces use redacted imported baseline content and redacted
      diff output by default;
    - stored unresolved import conflict state from the latest snapshot is
      available read-only in admin review with explicit acknowledgement
      state;
    - rendered output can be reviewed against the stored import baseline
      before staged/live takeover.

    Evidence:

    - code: ``models.py`` ``imported_config_diff`` and snapshot helpers
      plus ``admin.py`` takeover review helpers;
    - tests:
      ``test_import_adopts_existing_uci_and_preserves_raw_sections``,
      ``test_import_creates_append_only_snapshots_and_redacts_sensitive_review``,
      and ``test_import_view_shows_validation_errors_instead_of_500``.

Lifecycle attach/detach and deactivation behavior
    Status: ``supported`` for the current one-device workflow

    Expectations:

    - staged/live management attaches the managed template;
    - disabling management detaches it again;
    - device/config deactivation keeps the template detached and avoids
      unsafe reattachment during deactivation.

    Evidence:

    - code: ``safety.py``, ``template_sync.py``, and ``signals.py``;
    - tests:
      ``test_staged_management_attaches_template_and_marks_config_modified``,
      ``test_disabling_management_detaches_template``,
      ``test_deactivating_managed_device_keeps_config_deactivated_and_allows_delete``,
      ``test_deactivating_config_does_not_reattach_template_or_become_modified``,
      ``test_explicit_reenable_clears_deactivation_lock_and_reattaches_template``,
      ``test_deleting_profile_detaches_managed_template``,
      ``test_default_disabled_profile_does_not_set_passwall2_deactivation_lock``,
      ``test_template_binding_policy_attaches_only_for_active_managed_profile``,
      ``test_template_binding_policy_detaches_and_deactivates_empty_config``,
      ``test_config_refresh_policy_blocks_while_deactivation_lock_is_set``,
      ``test_reenable_policy_clears_deactivation_lock_only_from_disabled``,
      and
      ``test_config_deactivation_lock_policy_requires_managed_profile_or_template``.

Import safety depth, conflict breadth, and raw precedence
    Status: ``partial``

    Current limits:

    - snapshot history, non-destructive child reconcile, and persisted
      unresolved import conflict state now exist, and the latest-snapshot
      slice has explicit admin acknowledgement state, but the workflow
      still lacks a full per-conflict resolution state machine;
    - conflict handling is still limited to duplicate managed singletons,
      snapshot-persisted unresolved conflict records, preserved raw
      sections, preserve-vs-update reconcile notices, selected-main-node
      ambiguity, parser/validation failures, and operator diff review;
    - precedence between managed rendering and preserved raw sections
      remains a hotspot rather than a closed contract.

    Evidence:

    - code: ``services.py``, ``safety.py``, ``parsers/uci.py``,
      ``admin.py``, and ``renderers/uci.py``;
    - tests:
      ``test_import_adopts_existing_uci_and_preserves_raw_sections``,
      ``test_import_creates_append_only_snapshots_and_redacts_sensitive_review``,
      ``test_import_reconciles_existing_children_without_destructive_replacement``,
      ``test_import_view_shows_validation_errors_instead_of_500``,
      ``test_invalid_import_fails_closed_without_replacing_existing_children``,
      ``test_import_warns_and_deduplicates_managed_global_sections``, and
      ``test_duplicate_imported_global_forwarding_sections_are_preserved_and_blocked``.

``device-driven import or sync from routers``
    Status: ``partial`` for the current per-device admin-triggered fetch
    only

    Current limits:

    - the repo now has a per-device admin-triggered SSH fetch/import path
      for ``/etc/config/passwall2`` on one router at a time;
    - the repo still does not have automatic polling, continuous
      reconciliation, fleet fan-out, or realtime bidirectional sync
      semantics.

``non-destructive reconcile with snapshot/history semantics``
    Status: ``partial``

``baseline or shared profile materialized across many devices``
    Status: ``blocked``

``append-only per-device staged/live request records``
    Status: ``partial``

    Expectations:

    - request creation may record a single device's staged/live intent as
      an append-only per-device record only;
    - the record stores only accepted/blocked outcome plus the current
      device- level gate snapshot at creation time;
    - request creation must not auto-transition ``management_mode``,
      publish staged/live state, or execute router actions;
    - this is not evidence of fleet/cohort rollout jobs, an apply worker,
      or live router execution.

    Evidence:

    - code: ``models.py`` ``Passwall2ProfileRequest`` and ``services.py``
      ``create_passwall2_profile_request()``;
    - tests:
      ``test_create_profile_request_records_accepted_staged_intent_without_transition``,
      ``test_create_profile_request_records_blocked_live_intent_without_bypass``,
      ``test_create_profile_request_records_blocked_unresolved_import_conflicts``,
      and ``test_profile_request_records_are_append_only``.

``per-device staged apply jobs with status reporting``
    Status: ``partial``

    Expectations:

    - the current apply slice may create per-device staged apply jobs
      only;
    - job state is limited to status reporting for that staged-only path;
    - this must not be read as live router execution, a live publication
      worker, or rollback execution support.

``minimal explicit-list rollout jobs``
    Status: ``partial``

    Expectations:

    - the current rollout slice may create rollout jobs only for an
      explicit caller-supplied list of devices/profiles;
    - current rollout state includes halt/resume controls and per-device
      results;
    - this must not be read as cohort discovery, fleet rollout support,
      live router execution, rollback execution, or router-facing rollout
      APIs.

``append-only per-device recovery / rollback-preparation records``
    Status: ``partial``

    Expectations:

    - the current narrow slice may record per-device recovery /
      rollback-preparation history only for successful staged apply
      attempts;
    - these records are append-only and device-level only;
    - this must not be read as rollback execution support or a broader
      recovery orchestration workflow.

``fleet or cohort rollout jobs``
    Status: ``blocked``

``explicit apply, rollback, or history orchestration``
    Status: ``blocked``

``stable service/API surface for non-admin clients``
    Status: ``blocked``

``full Passwall2 parity claim``
    Status: ``blocked``

Known evidence gaps and ambiguities that remain blocked
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

- the repository does not yet have an option-by-option acceptance suite
  for every modeled field, so support claims remain intentionally
  surface-level and conservative;
- the current fail-closed import evidence is strong for parser/validation
  failure and now includes snapshot history plus non-destructive reconcile
  foundation, but there is still no full conflict-resolution workflow;
- mixed precedence behavior between managed output and preserved raw
  sections is not closed beyond the current duplicate-singleton
  protections, so broader automation and parity claims must stay blocked;
- imported secret classification/redaction and safe review display now
  exist, but retention and access policy remain limited to the current
  admin-only workflow;
- no non-admin client contract or router-facing API contract is present or
  tested.

Normative Invariants
--------------------

These invariants must continue to hold unless the repository deliberately
adds a new contract, migration plan, tests, and rollback strategy.

Publication invariants
~~~~~~~~~~~~~~~~~~~~~~

- The final reviewable publication unit is the per-device
  ``Passwall2Profile``.
- No feature may publish shared Passwall2 intent directly to many routers
  without first materializing device-level state.
- Any future shared baseline or baseline revision may materialize only
  into per-device drafts and may not publish directly to staged or live
  router targets.
- ``management_mode`` remains the publication gate. Draft must stay
  non-live, staged must stay non-live, and live must stay explicit.
- Any future baseline, API, or rollout path must preserve staged-vs-live
  separation instead of bypassing it.

Current narrow runtime baseline contract
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

- ``M5`` now has a minimal runtime slice for the current narrow managed
  subset only: ``global_other.auto_detection_time``,
  ``global_other.show_node_info``, ``global_other.packet_steering``, and
  ``global_forwarding.accept_icmp``;
- runtime baseline behavior currently means only a single baseline
  revision that materializes into an explicit caller-supplied list of
  per-device drafts through the existing ``Passwall2Profile`` boundary;
- the current narrow runtime slice now also includes fail-closed scope
  metadata for explicit-list targeting only: baseline revisions may be
  shared/global or organization-scoped, narrow baseline revisions may
  optionally pin a ``DeviceGroup`` allow-list on that explicit-list path,
  and out-of-scope or out-of-group targets must return blocked per-device
  results with no writes;
- current runtime evidence includes per-profile in-memory results for
  materialized versus blocked targets on that draft-only path;
- append-only per-device audit/provenance now exists for baseline draft
  materialization attempts on both the single-profile path and the
  explicit-list batch path, and current audit status remains limited to
  ``blocked`` and ``materialized``;
- an admin-only control plane now exposes baseline revisions and
  explicit-list draft materialization for that same narrow slice only;
- current repo evidence must not be read as broad baseline fan-out,
  baseline admin flow, rollout/apply/rollback readiness, or router-facing
  API support;
- future baseline broadening must continue to update this contract,
  companion docs, and regression tests together.

Current minimal M6 orchestration contract
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

- ``M6`` is effectively complete for the current narrowed scope only as a
  staged-only, device-level slice;
- append-only per-device request records now exist for staged/live
  intents;
- request creation records only accepted/blocked outcomes and device-level
  gate snapshots at creation time;
- minimal per-device staged apply jobs with status reporting now also
  exist;
- minimal explicit-list rollout jobs now also exist with halt/resume and
  per- device results;
- append-only per-device recovery / rollback-preparation records now also
  exist for successful staged apply attempts only;
- an admin-only control plane now exposes per-profile request /
  staged-apply actions plus explicit rollout creation / execute / halt /
  resume actions for that same narrow slice only;
- request creation does not auto-transition ``management_mode``, does not
  publish staged/live state, and does not execute router actions;
- current repo evidence must not be read as cohort discovery, a live
  router execution/publication worker, rollback execution, router-facing
  rollout APIs, or stronger rollback/history semantics.

Baseline precedence and forbidden-data invariants
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

- Any future baseline precedence must remain explicit:

  1. baseline defaults;
  2. cohort or group-scoped adjustments;
  3. device-specific overrides;
  4. device-local preserved raw content only as local fallback or review
     input.

- Imported secrets or other sensitive imported values must never be
  embedded in a shared baseline revision.
- Raw imported UCI must never be embedded in a shared baseline revision.
- Unresolved conflicts must never be embedded in a shared baseline
  revision.
- Device-local preserved raw content must never be embedded in a shared
  baseline revision.
- Any future baseline materialization must fail closed for affected
  devices when forbidden data or unresolved conflicts would otherwise
  cross into shared state.

Import and reconcile invariants
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

- Import must fail closed; unsupported or ambiguous content must not be
  silently discarded.
- Imported router state must remain reviewable against rendered output
  before live takeover.
- Future reconcile work must not replace existing structured children
  destructively unless a snapshot/history and operator-review path exists.
- Unresolved import conflict state that is persisted on snapshots must
  remain reviewable before takeover.
- Duplicate managed singleton sections and other unresolved import
  conflicts wired into the shared validation path must continue to block
  staged/live publication until resolved or explicitly acknowledged on the
  latest snapshot by an admin with actor, timestamp, and reason.

Rendering invariants
~~~~~~~~~~~~~~~~~~~~

- Managed rendering plus preserved raw sections must not silently change
  live semantics.
- ``raw_sections`` handling must stay explicit about precedence and
  conflict rules.
- Unsupported sections may be preserved raw, but they must not be used to
  make support claims that the structured model does not actually provide.

Lifecycle invariants
~~~~~~~~~~~~~~~~~~~~

- Device/config deactivation must remain able to detach managed templates
  safely.
- Signal and template-sync behavior must not be widened in ways that
  reattach templates during deactivation or bulk operations unexpectedly.
- Bulk or automated actions must be audited for config status side
  effects, especially transitions to ``modified``, ``deactivating``, and
  ``deactivated``.

Security invariants
~~~~~~~~~~~~~~~~~~~

- Imported router configuration may contain secrets or sensitive
  endpoints; it must not be widened into shared baseline state, logs, or
  external APIs without explicit redaction and classification rules.
- Review surfaces for the normal admin workflow must stay redacted-only,
  and raw snapshot history access must remain as narrow as practical
  inside the current admin-only flow.
- Rollout, baseline, and API work must fail closed if secret handling is
  still undefined.

Approved Implementation Order
-----------------------------

Future coding must follow this order. Later work is blocked until the
earlier gate is closed.

Gate 1 - Support matrix and invariants
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Must deliver first:

- a maintained section-by-section support matrix;
- explicit create/import/render/diff/staged/live expectations per surface;
- acceptance criteria for ``supported``, ``partial``, ``preserved-raw``,
  and ``blocked`` states.

File-level touchpoints to analyze before coding:

- ``plugins/python/openwisp_vpn_plugin/models.py``;
- ``plugins/python/openwisp_vpn_plugin/renderers/uci.py``;
- ``plugins/python/openwisp_vpn_plugin/tests.py``.

Stop conditions:

- do not start baseline, rollout, or API work while support claims still
  depend on tribal knowledge;
- do not advertise native-like or full parity without section-level
  evidence.

Gate 2 - Centralized safety services
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Must deliver next:

- a clearer service/domain contract for publish, import, conflict, and
  template safety rules;
- reduced dependence on admin-form-only enforcement for router-impacting
  rules;
- explicit error taxonomy for blocked, warning, and
  operator-action-required states.

Current repo posture:

- effectively in place for the current device-bound workflow: shared
  safety seams now cover management-mode transitions, publication
  requirements, import/conflict notices, config-refresh eligibility,
  deactivation-lock scope, and template/lifecycle binding decisions;
- Phase 3 remains the next gate because snapshot/reconcile foundations are
  now present but conflict resolution, retention, and broader ambiguity
  handling are still not closed enough for later phases.

Primary touchpoints:

- ``plugins/python/openwisp_vpn_plugin/services.py``;
- ``plugins/python/openwisp_vpn_plugin/safety.py``;
- ``plugins/python/openwisp_vpn_plugin/models.py``;
- ``plugins/python/openwisp_vpn_plugin/forms.py``;
- ``plugins/python/openwisp_vpn_plugin/admin.py``;
- ``plugins/python/openwisp_vpn_plugin/signals.py``;
- ``plugins/python/openwisp_vpn_plugin/template_sync.py``.

Stop conditions:

- do not expose new API entry points while business rules are still
  scattered;
- do not widen automation if admin-only validation remains the only live
  guard.

Gate 3 - Import snapshot/history and non-destructive reconcile
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Must deliver next:

- persisted snapshot/history for imported router state;
- non-destructive reconcile semantics for managed children and preserved
  raw content;
- explicit review workflow for takeover conflicts and merge outcomes;
- secret redaction/classification rules for imported content.

Primary touchpoints:

- ``plugins/python/openwisp_vpn_plugin/services.py``;
- ``plugins/python/openwisp_vpn_plugin/models.py``;
- ``plugins/python/openwisp_vpn_plugin/parsers/uci.py``;
- ``plugins/python/openwisp_vpn_plugin/tests.py``.

Stop conditions:

- do not start baseline materialization or rollout jobs while import
  remains a destructive replace path;
- do not persist or fan out imported state without snapshot/history and
  secret handling rules.

Gate 4 - Per-device native-like UI expansion
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Must deliver next:

- progressive modeling of the most important Passwall2 surfaces on the
  existing per-device workflow;
- explicit fallback behavior for unsupported or version-specific sections;
- tests showing the expanded UI still respects the same publication
  boundary.

Primary touchpoints:

- ``plugins/python/openwisp_vpn_plugin/admin.py``;
- ``plugins/python/openwisp_vpn_plugin/forms.py``;
- ``plugins/python/openwisp_vpn_plugin/models.py``;
- ``plugins/python/openwisp_vpn_plugin/renderers/uci.py``;
- ``plugins/python/openwisp_vpn_plugin/tests.py``.

Stop conditions:

- do not use UI expansion as a reason to weaken raw fallback or conflict
  review;
- do not claim parity before the support matrix is updated and tested.

Gate 5 - Baseline materialization into device drafts
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Must deliver next:

- a higher-level baseline contract that fans out into per-device drafts
  only;
- explicit precedence rules for baseline defaults, group adjustments,
  device-specific overrides, and preserved raw content;
- conflict and secret-handling rules that prevent unsafe reuse of imported
  device state.

Current repo posture:

- minimal narrow runtime slice only;
- a narrow runtime-safe readiness gate now exists on the current
  device-bound profile path and fails closed for future shared-baseline
  eligibility when the latest snapshot is sensitive or conflicted, only
  legacy ``last_imported_uci`` review fallback remains without snapshot
  evidence, preserved raw content exists, duplicate/raw-vs-managed
  ambiguity remains, or current rendering still depends on device-local
  imported/raw state;
- a minimal ``Passwall2BaselineRevision`` runtime concept now exists only
  for the current four-field managed subset and only for explicit
  caller-supplied- list draft-only materialization;
- current repo evidence for that slice also includes per-profile in-memory
  materialized-versus-blocked results plus append-only per-device audit/
  provenance for draft materialization attempts, plus optional
  ``DeviceGroup`` allow-list targeting on the same explicit-list path, but
  not cohort discovery or stored rollout jobs;
- Phase 6 remains blocked until runtime baseline materialization exists
  and is proven safe by code and tests.

Primary touchpoints:

- ``plugins/python/openwisp_vpn_plugin/context.py``;
- ``plugins/python/openwisp_vpn_plugin/services.py``;
- ``plugins/python/openwisp_vpn_plugin/template_sync.py``;
- ``plugins/python/openwisp_vpn_plugin/signals.py``;
- ``plugins/python/openwisp_vpn_plugin/tests.py``.

Stop conditions:

- do not publish baseline output directly to routers;
- do not publish baseline output directly to staged or live router
  targets;
- do not allow imported secrets, raw imported UCI, unresolved conflicts,
  or device-local preserved raw content to become shared baseline state;
- do not start rollout, apply, rollback, or API work before device-draft
  materialization is proven safe.

Gate 6 - Rollout, apply, and rollback jobs
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Must deliver next:

- auditable rollout/apply job models and status reporting;
- halt, resume, canary, and per-device failure handling;
- explicit rollback/history strategy rather than best-effort operator
  memory.

Current repo posture:

- effectively complete for the current narrowed scope only as a
  staged-only, device-level slice with append-only per-device staged/live
  request recording, per-device staged apply job status reporting, minimal
  explicit-list rollout jobs with halt/resume and per-device results, and
  append-only per-device rollback-preparation/history records for
  successful staged apply attempts;
- broader rollout/apply/rollback job orchestration remains blocked.

Primary touchpoints:

- ``plugins/python/openwisp_vpn_plugin/context.py``;
- ``plugins/python/openwisp_vpn_plugin/template_sync.py``;
- ``plugins/python/openwisp_vpn_plugin/signals.py``;
- ``plugins/python/openwisp_vpn_plugin/tests.py``;
- future job/task modules once introduced.

Stop conditions:

- do not enable fleet or cohort rollout before rollback/history exists;
- do not widen live publication while conflict or device-status halt
  semantics are still incomplete.

Gate 7 - Operational validation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Must deliver last:

- scenario coverage for takeover, deactivation, delete, canary rollout,
  and recovery;
- runbooks for apply, halt, rollback, and incident response;
- evidence that earlier gates remain closed under representative router
  states.

Stop conditions:

- do not call the workflow production-safe before router scenario
  validation and operational recovery documentation exist.

Explicit Non-Goals Until Earlier Gates Close
--------------------------------------------

The following work must not start yet:

- direct global or organization-wide live Passwall2 publisher;
- public or semi-public API for baseline fan-out or live takeover;
- shared baseline built from imported device secrets or opaque raw
  sections;
- bulk rollout shortcuts that bypass per-device diff, staged review, or
  conflict blocking;
- rollback claims without stored history and tested restore procedure.

Hotspots Requiring Extra Review
-------------------------------

These areas deserve extra scrutiny in any future Passwall2 change set:

- boot and integration: ``apps.py``, ``signals.py``, and
  ``template_sync.py``;
- publication boundary and target-path choice: ``context.py`` and
  ``constants.py``;
- destructive import, section mapping, and raw preservation boundaries:
  ``services.py`` and ``parsers/uci.py``;
- render/publish path plus managed-vs-raw precedence:
  ``renderers/uci.py``, ``models.py``, and ``utils.py``;
- lifecycle/template sync and config-status side effects: ``signals.py``
  and ``template_sync.py``;
- admin workflow, operator confirmation, and validation messaging:
  ``admin.py``, ``forms.py``, and ``safety.py``;
- regression evidence and scope policing: ``tests.py``.

Required Decision Rule
----------------------

If future work cannot prove that it preserves the device-bound publication
boundary and the invariants above, the correct action is to stop coding,
update the contract, add missing tests, and reduce scope before any
router-facing code is merged.
