import difflib
import re
from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

from django.core.exceptions import ValidationError
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _

from .parsers import parse_passwall2_uci


UCI_OPTION_KEY_RE = re.compile(r"^[A-Za-z0-9_]+$")
SCALAR_UCI_TYPES = (str, int, float, bool)
SENSITIVE_UCI_KEY_MARKERS = (
    "password",
    "passwd",
    "token",
    "secret",
    "private_key",
    "api_key",
    "access_key",
    "cookie",
)
URL_CREDENTIAL_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://[^\s/]+@")
URL_TOKEN_RE = re.compile(r"([?&])(token|access_token|auth|api_key)=([^&]+)", re.I)


def split_line_values(raw_value):
    if not raw_value:
        return []
    return [line.strip() for line in raw_value.splitlines() if line.strip()]


def normalize_uci_text(value):
    if not value:
        return ""
    normalized = str(value).replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not normalized:
        return ""
    return normalized + "\n"


def build_text_diff(before_text, after_text, from_label="before", to_label="after"):
    before = normalize_uci_text(before_text)
    after = normalize_uci_text(after_text)
    if before == after:
        return ""
    diff = difflib.unified_diff(
        before.splitlines(),
        after.splitlines(),
        fromfile=from_label,
        tofile=to_label,
        lineterm="",
    )
    return "\n".join(diff)


def redact_uci_text(value):
    normalized = normalize_uci_text(value)
    if not normalized:
        return {
            "text": "",
            "contains_secrets": False,
            "secret_markers": [],
        }
    sections = parse_passwall2_uci(normalized)
    redacted_sections = []
    secret_markers = []
    for section in sections:
        redacted_entries = []
        for entry in section.get("entries", []):
            marker = _classify_sensitive_uci_entry(
                entry.get("key", ""), entry.get("value")
            )
            if marker is not None:
                secret_markers.append(marker)
            redacted_entries.append(
                {
                    **entry,
                    "value": _redact_sensitive_uci_value(entry.get("value"), marker),
                }
            )
        redacted_sections.append(
            {
                **section,
                "entries": redacted_entries,
            }
        )
    return {
        "text": render_uci_sections(redacted_sections),
        "contains_secrets": bool(secret_markers),
        "secret_markers": _deduplicate_secret_markers(secret_markers),
    }


def render_uci_sections(sections):
    rendered_sections = [_render_uci_section(section) for section in (sections or [])]
    rendered_sections = [section for section in rendered_sections if section]
    if not rendered_sections:
        return ""
    return "\n\n".join(rendered_sections).strip() + "\n"


def make_json_safe(value):
    if isinstance(value, Promise):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {str(key): make_json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [make_json_safe(item) for item in value]
    return value


def validate_uci_options(value, field_name):
    if not isinstance(value, dict):
        raise ValidationError({field_name: _("Enter a JSON object.")})
    for key, item in value.items():
        if not isinstance(key, str) or not UCI_OPTION_KEY_RE.match(key):
            raise ValidationError(
                {
                    field_name: _(
                        "UCI option keys must contain only letters, numbers and underscores."
                    )
                }
            )
        if item is None or isinstance(item, SCALAR_UCI_TYPES):
            _validate_uci_scalar_text(item, field_name)
            continue
        if isinstance(item, list) and all(
            element is None or isinstance(element, SCALAR_UCI_TYPES) for element in item
        ):
            for element in item:
                _validate_uci_scalar_text(element, field_name)
            continue
        raise ValidationError(
            {field_name: _("UCI option values must be scalars or lists of scalars.")}
        )


def validate_raw_sections(value, field_name):
    if not isinstance(value, list):
        raise ValidationError({field_name: _("Enter a JSON array of sections.")})
    for section in value:
        if not isinstance(section, dict):
            raise ValidationError(
                {field_name: _("Each raw section must be a JSON object.")}
            )
        if not UCI_OPTION_KEY_RE.match(section.get("type", "")):
            raise ValidationError(
                {field_name: _("Each raw section needs a valid type.")}
            )
        name = section.get("name", "")
        if name is not None and not isinstance(name, str):
            raise ValidationError({field_name: _("Raw section names must be strings.")})
        if isinstance(name, str) and name:
            if not UCI_OPTION_KEY_RE.match(name):
                raise ValidationError(
                    {
                        field_name: _(
                            "Raw section names must contain only letters, numbers and underscores."
                        )
                    }
                )
            _validate_uci_scalar_text(name, field_name)
        entries = section.get("entries", [])
        if not isinstance(entries, list):
            raise ValidationError(
                {field_name: _("Raw section entries must be provided as a list.")}
            )
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValidationError(
                    {field_name: _("Each raw section entry must be a JSON object.")}
                )
            if entry.get("kind") not in {"option", "list"}:
                raise ValidationError(
                    {
                        field_name: _(
                            "Raw section entries must use option or list directives."
                        )
                    }
                )
            key = entry.get("key", "")
            if not isinstance(key, str) or not UCI_OPTION_KEY_RE.match(key):
                raise ValidationError(
                    {field_name: _("Raw entry keys must be valid UCI keys.")}
                )
            item = entry.get("value")
            if item is None or isinstance(item, SCALAR_UCI_TYPES):
                _validate_uci_scalar_text(item, field_name)
                continue
            if isinstance(item, list) and all(
                element is None or isinstance(element, SCALAR_UCI_TYPES)
                for element in item
            ):
                for element in item:
                    _validate_uci_scalar_text(element, field_name)
                continue
            raise ValidationError(
                {field_name: _("Raw entry values must be scalars or lists of scalars.")}
            )


def _validate_uci_scalar_text(value, field_name):
    if not isinstance(value, str):
        return
    if "\n" in value or "\r" in value:
        raise ValidationError(
            {
                field_name: _(
                    "UCI values must not contain newline or carriage-return characters."
                )
            }
        )


def _classify_sensitive_uci_entry(key, value):
    key = str(key or "").lower()
    if any(marker in key for marker in SENSITIVE_UCI_KEY_MARKERS):
        return {"kind": "key", "key": key}
    if isinstance(value, str):
        if URL_CREDENTIAL_RE.match(value):
            return {"kind": "url-credentials", "key": key or "url"}
        if URL_TOKEN_RE.search(value):
            return {"kind": "url-token", "key": key or "url"}
    if isinstance(value, list):
        for item in value:
            marker = _classify_sensitive_uci_entry(key, item)
            if marker is not None:
                return marker
    return None


def _redact_sensitive_uci_value(value, marker):
    if marker is None:
        return value
    if isinstance(value, list):
        return [_redact_sensitive_uci_value(item, marker) for item in value]
    if isinstance(value, str) and marker["kind"] == "url-token":
        return URL_TOKEN_RE.sub(r"\1\2=[redacted]", value)
    if isinstance(value, str) and marker["kind"] == "url-credentials":
        scheme, separator, remainder = value.partition("://")
        host_separator = remainder.find("@")
        if separator and host_separator >= 0:
            return f"{scheme}://[redacted]@{remainder[host_separator + 1 :]}"
    return "[redacted]"


def _deduplicate_secret_markers(markers):
    unique = []
    seen = set()
    for marker in markers:
        identity = (marker.get("kind"), marker.get("key"))
        if identity in seen:
            continue
        seen.add(identity)
        unique.append(marker)
    return unique


def _render_uci_section(section):
    lines = [
        "config {0}{1}".format(
            section["type"],
            f" '{section['name']}'" if section.get("name") else "",
        )
    ]
    for entry in section.get("entries", []):
        value = entry.get("value")
        if value is None:
            continue
        directive = entry.get("kind", "option")
        if isinstance(value, list):
            for item in value:
                if item is None:
                    continue
                lines.append(
                    f"\t{directive} {entry['key']} '{_escape_uci_value(item)}'"
                )
            continue
        lines.append(f"\t{directive} {entry['key']} '{_escape_uci_value(value)}'")
    return "\n".join(lines)


def _escape_uci_value(value):
    if isinstance(value, bool):
        rendered = "1" if value else "0"
    else:
        rendered = str(value)
    return rendered.replace("\\", "\\\\").replace("'", "\\'")
