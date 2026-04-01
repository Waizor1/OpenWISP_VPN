from django.db import migrations


def _has_duplicate_global_forwarding_conflict(conflicts):
    for conflict in conflicts or []:
        if conflict.get("kind") != "duplicate-managed-singleton":
            continue
        if conflict.get("section_type") == "global_forwarding":
            return True
    return False


def _normalize_raw_sections(raw_sections, *, preserve_duplicate_conflicts=False):
    if preserve_duplicate_conflicts:
        return list(raw_sections or [])

    normalized_sections = list(raw_sections or [])
    forwarding_sections = [
        section
        for section in normalized_sections
        if isinstance(section, dict) and section.get("type") == "global_forwarding"
    ]
    if len(forwarding_sections) != 1:
        return normalized_sections

    normalized = []
    for section in normalized_sections:
        if section is not forwarding_sections[0]:
            normalized.append(section)
            continue

        filtered_entries = [
            entry
            for entry in section.get("entries", [])
            if entry.get("key") != "accept_icmp"
        ]
        if filtered_entries:
            normalized.append({**section, "entries": filtered_entries})
    return normalized


def _get_legacy_accept_icmp_value(raw_sections, *, preserve_duplicate_conflicts=False):
    if preserve_duplicate_conflicts:
        return None

    forwarding_sections = [
        section
        for section in (raw_sections or [])
        if isinstance(section, dict) and section.get("type") == "global_forwarding"
    ]
    if len(forwarding_sections) != 1:
        return None

    for entry in forwarding_sections[0].get("entries", []):
        if entry.get("key") != "accept_icmp":
            continue
        return str(entry.get("value", "")).strip() in {"1", "true", "yes", "on"}
    return None


def normalize_legacy_accept_icmp_raw_sections(apps, schema_editor):
    Passwall2Profile = apps.get_model("openwisp_vpn_plugin", "Passwall2Profile")
    Passwall2ImportSnapshot = apps.get_model(
        "openwisp_vpn_plugin", "Passwall2ImportSnapshot"
    )

    for profile in Passwall2Profile.objects.exclude(raw_sections=[]).iterator():
        latest_snapshot = (
            Passwall2ImportSnapshot.objects.filter(profile_id=profile.pk)
            .order_by("-created", "-pk")
            .first()
        )
        preserve_duplicate_conflicts = (
            latest_snapshot is not None
            and _has_duplicate_global_forwarding_conflict(
                latest_snapshot.unresolved_conflicts
            )
        )
        legacy_accept_icmp = _get_legacy_accept_icmp_value(
            profile.raw_sections,
            preserve_duplicate_conflicts=preserve_duplicate_conflicts,
        )
        normalized_raw_sections = _normalize_raw_sections(
            profile.raw_sections,
            preserve_duplicate_conflicts=preserve_duplicate_conflicts,
        )
        updated_fields = []
        if legacy_accept_icmp is not None and profile.accept_icmp != legacy_accept_icmp:
            profile.accept_icmp = legacy_accept_icmp
            updated_fields.append("accept_icmp")
        if normalized_raw_sections != profile.raw_sections:
            profile.raw_sections = normalized_raw_sections
            updated_fields.append("raw_sections")
        if not updated_fields:
            continue
        profile.save(update_fields=updated_fields)


class Migration(migrations.Migration):
    dependencies = [
        (
            "openwisp_vpn_plugin",
            "0013_passwall2profile_accept_icmp",
        ),
    ]

    operations = [
        migrations.RunPython(
            normalize_legacy_accept_icmp_raw_sections,
            migrations.RunPython.noop,
        )
    ]
