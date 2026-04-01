from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


def parse_passwall2_uci(text):
    sections = []
    current_section = None
    pending = None

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.rstrip('\r')
        stripped = line.strip()
        if pending is not None:
            pending['buffer'].append(line)
            if _value_is_closed('\n'.join(pending['buffer']), pending['quote']):
                value = _decode_uci_value(
                    '\n'.join(pending['buffer']), pending['quote']
                )
                current_section['entries'].append(
                    {'kind': pending['kind'], 'key': pending['key'], 'value': value}
                )
                pending = None
            continue
        if not stripped or stripped.startswith('#'):
            continue
        directive, remainder = _split_directive(stripped, line_number)
        if directive == 'config':
            current_section = _parse_config_line(remainder, line_number)
            sections.append(current_section)
            continue
        if current_section is None:
            raise ValidationError(
                _('Found %(directive)s before any config section at line %(line)s.')
                % {'directive': directive, 'line': line_number}
            )
        if directive not in {'option', 'list'}:
            raise ValidationError(
                _('Unsupported UCI directive "%(directive)s" at line %(line)s.')
                % {'directive': directive, 'line': line_number}
            )
        key, value_text = _split_key_and_value(remainder, line_number)
        if value_text[:1] in {"'", '"'} and not _value_is_closed(
            value_text, value_text[0]
        ):
            pending = {
                'kind': directive,
                'key': key,
                'quote': value_text[0],
                'buffer': [value_text],
            }
            continue
        current_section['entries'].append(
            {
                'kind': directive,
                'key': key,
                'value': _parse_inline_value(value_text),
            }
        )
    if pending is not None:
        raise ValidationError(_('Unterminated UCI value in imported configuration.'))
    return sections


def _split_directive(stripped, line_number):
    parts = stripped.split(None, 1)
    if not parts:
        raise ValidationError(_('Empty UCI line at %(line)s.') % {'line': line_number})
    if len(parts) == 1:
        return parts[0], ''
    return parts[0], parts[1]


def _parse_config_line(remainder, line_number):
    parts = remainder.split(None, 1)
    if not parts:
        raise ValidationError(
            _('Invalid config line at %(line)s.') % {'line': line_number}
        )
    section_type = parts[0]
    section_name = ''
    if len(parts) == 2:
        section_name = _parse_inline_value(parts[1].strip())
    return {'type': section_type, 'name': section_name, 'entries': []}


def _split_key_and_value(remainder, line_number):
    parts = remainder.split(None, 1)
    if len(parts) != 2:
        raise ValidationError(
            _('Invalid option/list line at %(line)s.') % {'line': line_number}
        )
    return parts[0], parts[1].lstrip()


def _parse_inline_value(value_text):
    if value_text[:1] in {"'", '"'}:
        return _decode_uci_value(value_text, value_text[0])
    return value_text.strip()


def _value_is_closed(value_text, quote):
    if not value_text.startswith(quote):
        return True
    escaped = False
    for index, char in enumerate(value_text[1:], start=1):
        if escaped:
            escaped = False
            continue
        if char == '\\':
            escaped = True
            continue
        if char == quote:
            return index == len(value_text) - 1
    return False


def _decode_uci_value(value_text, quote):
    if not value_text.startswith(quote):
        return value_text.strip()
    inner = value_text[1:-1]
    return inner.replace(f'\\{quote}', quote).replace('\\\\', '\\')
