# Local plugin workspace

The Docker override mounts `plugins/python` into the OpenWISP Python containers
and adds it to `PYTHONPATH`.

Use this directory for local extension code that must stay outside of the
vendor-managed `images/` tree.

Current active package:

- `plugins/python/openwisp_vpn_plugin`

`openwisp_vpn_plugin` is already a real OpenWISP extension focused on
Passwall2/OpenWrt management. The current baseline includes:

- automatic per-device `Passwall2Profile` creation;
- Django admin integration on the device page and dedicated profile admin;
- server-side rendering for managed Passwall2 profile, node, subscription, and
  socks-service data;
- draft, staged, and live publication modes;
- import of existing `/etc/config/passwall2` into draft mode with raw-section
  preservation and takeover diff review;
- safety logic for template attachment, config deactivation, and managed-device
  cleanup.

Current limitations remain important:

- management is still centered on the admin workflow, not a dedicated
  device-driven sync pipeline;
- there is no shared or baseline Passwall2 profile yet; publication is still a
  per-device workflow;
- only a subset of Passwall2 sections is modeled directly;
- conflict resolution, rollback orchestration, and broader API support are
  still planned.

Recommended target direction:

- expand toward a native-like Passwall workflow progressively, with explicit
  support-matrix boundaries;
- add reusable baseline revisions only if they materialize into per-device
  drafts and staged reviews;
- keep broad rollout cohort-based and device-safe.

Planning for the next implementation stages lives in:

- `docs/developer/instructions.rst`
- `docs/developer/passwall2-openwisp-architecture.rst`
- `docs/developer/passwall2-openwisp-implementation-plan.rst`
