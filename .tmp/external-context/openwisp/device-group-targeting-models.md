---
source: OpenWISP 24.11 docs + current openwisp-controller source
library: OpenWISP Controller
package: openwisp
topic: device-group-targeting-models
fetched: 2026-03-24T00:00:00Z
official_docs: https://openwisp.io/docs/24.11/controller/user/device-groups.html
---

# Device-group targeting models

## Concrete model paths

- `openwisp_controller.config.models.Device`
- `openwisp_controller.config.models.DeviceGroup`

Current source defines both as concrete, swappable models in `openwisp_controller/config/models.py`:

- `class Device(AbstractDevice)`
- `class DeviceGroup(AbstractDeviceGroup)`

## Abstract/base model paths

- `openwisp_controller.config.base.device.AbstractDevice`
- `openwisp_controller.config.base.device_group.AbstractDeviceGroup`

## Device → device-group relation

In `openwisp_controller.config.base.device.AbstractDevice`:

- `group = models.ForeignKey(get_model_name("config", "DeviceGroup"), on_delete=models.SET_NULL, blank=True, null=True, verbose_name=_("group"))`

So the device-side link is:

- nullable `ForeignKey`
- field name: `group`
- DB column: `group_id`
- cardinality: many devices → one device group
- no M2M between devices and groups

## Reverse relation from DeviceGroup

`AbstractDeviceGroup.manage_group_templates()` iterates:

- `for device in device_group.device_set.iterator():`

So the default reverse accessor is:

- `DeviceGroup.device_set`

## Other device-group-targeting relations

In `openwisp_controller.config.base.device_group.AbstractDeviceGroup`:

- `templates = SortedManyToManyField(get_model_name("config", "Template"), related_name="device_group_relations", ...)`

This is how a group targets templates to all devices linked through `Device.group`.

## Behavior documented in 24.11 docs

OpenWISP 24.11 docs confirm Device Groups are a first-class controller feature and state:

- groups can carry templates, configuration variables, and metadata;
- changing a device's group removes old-group templates and applies new-group templates;
- changing group templates updates devices in that group;
- if a device without config is assigned to a group with templates, config is auto-created with the default backend.

## Cautions

- Default stack path is `openwisp_controller.config.models.DeviceGroup`, but the model is **swappable** (`swapper.swappable_setting("config", "DeviceGroup")`), so custom deployments may override the concrete app/model path.
- Device membership is **single-group only** via `Device.group`; if you need one device in multiple targeting buckets, that is not modeled as a native M2M here.
- The FK is nullable with `SET_NULL`, so ungrouped devices are valid.
- `AbstractDevice.clean()` validates org consistency for `group`, so a device and its group must belong to the same organization.
- Group changes have side effects beyond the FK update: template reassignment, background updates, and possible auto-creation of config objects.

## Source URLs used

- Docs: `https://openwisp.io/docs/24.11/controller/user/device-groups.html`
- Current source: `https://raw.githubusercontent.com/openwisp/openwisp-controller/master/openwisp_controller/config/models.py`
- Current source: `https://raw.githubusercontent.com/openwisp/openwisp-controller/master/openwisp_controller/config/base/device.py`
- Current source: `https://raw.githubusercontent.com/openwisp/openwisp-controller/master/openwisp_controller/config/base/device_group.py`
