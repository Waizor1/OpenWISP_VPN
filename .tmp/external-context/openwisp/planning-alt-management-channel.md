---
source: OpenWISP docs + upstream sources
library: OpenWISP
package: openwisp
topic: alternative-management-channel-planning
fetched: 2026-03-22T00:00:00Z
official_docs: https://openwisp.io/docs/dev/
---

Key evidence gathered for planning an alternative management channel for OpenWrt routers:

1. Push operations / SSH connection behavior
- OpenWISP push operations use SSH.
- `AbstractDeviceConnection.get_addresses()` uses `device.management_ip`, then optionally `device.last_ip` when `OPENWISP_CONTROLLER_MANAGEMENT_IP_ONLY=False`.
- SSH connector schema allows `username` + `password` or `username` + `key`, and optional `port`.
- `AbstractDeviceConnection.get_params()` merges credential params with per-device local params, so per-device port override is possible.
- SSH schema sets `additionalProperties: False`, so arbitrary extra SSH parameters are not accepted.
- SSH connector calls `paramiko.SSHClient.connect(address, ..., **params)` with addresses coming from management_ip/last_ip; no host override, bastion, ProxyJump, or proxy command support is present.

2. ZeroTier support / management IP
- OpenWISP docs list ZeroTier as an official VPN backend.
- VPN backend settings include ZeroTier.
- Management-network docs explicitly list ZeroTier as a supported management tunnel option.
- The OpenWrt config agent `management_interface` setting is used to collect the interface IP and send it to the controller as `management_ip`.

3. Reverse-SSH / FRP-style bastion-port pattern limitations
- Standard OpenWISP expects a device-reachable address in `management_ip` (or optionally `last_ip`), not a logical host+port mapping service.
- Shared management IPs conflict with the default shared management-IP-address-space assumption.
- A reverse tunnel setup would likely require external automation to keep `management_ip`/port aligned with bastion allocations.

Primary URLs:
- https://openwisp.io/docs/dev/controller/user/push-operations.html
- https://openwisp.io/docs/dev/controller/user/settings.html
- https://openwisp.io/docs/dev/user/vpn.html
- https://openwisp.io/docs/dev/controller/user/zerotier.html
- https://openwisp.io/docs/dev/openwrt-config-agent/user/settings.html
- https://raw.githubusercontent.com/openwisp/openwisp-controller/master/openwisp_controller/connection/base/models.py
- https://raw.githubusercontent.com/openwisp/openwisp-controller/master/openwisp_controller/connection/connectors/ssh.py
- https://raw.githubusercontent.com/openwisp/openwisp-config/master/openwisp-config/files/openwisp.agent
