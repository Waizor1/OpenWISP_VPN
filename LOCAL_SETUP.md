# OpenWISP local Docker setup

This workspace is pinned to Docker OpenWISP `25.10.2` and prepared for local
Passwall2/OpenWISP plugin development on Docker Desktop.

## What is already prepared

- `docker-compose.override.yml` mounts `plugins/python` into all Python-based
  OpenWISP containers.
- `customization/configuration/django/custom_django_settings.py` auto-loads
  `openwisp_vpn_plugin`.
- `plugins/python/openwisp_vpn_plugin` is the active Django extension for
  Passwall2 profile management in OpenWISP.

## Current Passwall2 baseline

What is implemented in this repository now:

- a `Passwall2Profile` is created for every OpenWISP device and exposed in the
  device admin;
- OpenWISP can render managed Passwall2 `global`, `global_forwarding`,
  `nodes`, `subscribe_list`, and `socks` sections from the server-side model;
- management modes are split into `disabled` (draft only), `staged`
  (`/etc/openwisp/passwall2.generated`), and `live` (`/etc/config/passwall2`);
- the admin UI can import an existing router `/etc/config/passwall2` into draft
  mode, preserve unsupported sections as raw UCI, and show an imported-vs-
  rendered diff;
- template attachment is opt-in and only happens when management mode is
  `staged` or `live`.

Current limitations:

- import is still admin-driven by pasting UCI text; there is no device-driven
  sync from routers yet;
- there is no reusable shared or baseline Passwall2 profile yet; the safe
  publication path is still per-device;
- unsupported sections are preserved, but most of them are not modeled as
  first-class OpenWISP objects yet;
- conflict resolution, rollback orchestration, and external API workflows are
  still planned work.

Recommended design direction documented in this repository:

- aim for progressive native-like Passwall UX, not raw config editing only and
  not premature promises of full parity;
- add any future baseline or global profile as a higher-level reusable source
  that materializes into device drafts;
- keep broad rollout canary-first, staged-first, and reviewable per device to
  avoid destructive takeover.

## Start the stack

```powershell
docker compose pull
docker compose up -d --no-build
docker compose ps
```

`25.10.2` is pinned through `OPENWISP_IMAGE_TAG` in `.env`.

In one local check on March 20, 2026, building from the upstream `24.11.2`
source tree failed in this workspace. The observed issue appeared consistent
with Alpine package revision availability in the Dockerfiles, but that should
be re-checked before treating it as a repository-wide fact. For a working local
stack, prefer the published `25.10.2` images unless we decide to patch and
maintain the image build chain ourselves.

## Verify without touching the hosts file

```powershell
curl.exe -k --resolve dashboard.openwisp.org:443:127.0.0.1 https://dashboard.openwisp.org/admin/login/
curl.exe -k --resolve api.openwisp.org:443:127.0.0.1 https://api.openwisp.org/api/v1/
```

Default credentials from the upstream developer docs:

- username: `admin`
- password: `admin`

## Browser access on Windows

OpenWISP expects fully qualified domain names. For normal browser access, run
the hosts helper below from an elevated PowerShell session:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\add-openwisp-hosts.ps1
```

When `SSL_CERT_MODE=SelfSigned`, the nginx container now generates a local
OpenWISP development root CA plus SAN certificates for
`dashboard.openwisp.org` and `api.openwisp.org`. Trust that root CA once in
your Windows user certificate store:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\trust-openwisp-dev-cert.ps1
```

If you delete the `openwisp_certs` Docker volume or rotate the development
certificate authority, run the trust script again.

Then open:

- `https://dashboard.openwisp.org/admin/`
- `https://api.openwisp.org/api/v1/`

## Useful development commands

```powershell
docker compose logs -f dashboard
docker compose exec dashboard python manage.py shell
docker compose exec dashboard python manage.py check
docker compose exec dashboard python manage.py showmigrations
docker compose exec dashboard python manage.py test openwisp_vpn_plugin
```

## Router bootstrap helpers

- Windows local helper:
  `powershell -ExecutionPolicy Bypass -File .\scripts\prepare-openwrt-router.ps1`
- Linux / server helper:
  `bash ./scripts/prepare-openwrt-router.sh --controller-host your.domain`
- Server env template:
  `.env.server.example`

The Linux helper reads the current OpenWISP organization `shared_secret`
from the running `dashboard` container and prints the OpenWrt bootstrap
commands for `openwisp-config` and `openwisp-monitoring`.

## Documentation and next planning step

The plugin is no longer a placeholder. The next documented step is expanding
the current baseline into robust OpenWISP-managed Passwall2 operations.

See:

- `plugins/README.md`
- `docs/developer/instructions.rst`
- `docs/developer/passwall2-openwisp-architecture.rst`
- `docs/developer/passwall2-openwisp-implementation-plan.rst`
