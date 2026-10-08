"""Validation of participant answers against instruments and campaign forms."""

from rest_framework.exceptions import ValidationError

from .models import Campaign, InstrumentItem


def _choice_values(options):
    return {str(o.get('value')) for o in options or [] if isinstance(o, dict) and 'value' in o}


def validate_instrument_answers(instrument, answers):
    """Return cleaned {item_code: value}; raise ValidationError on bad input."""
    if not isinstance(answers, dict):
        raise ValidationError({'answers': 'Must be an object keyed by item code.'})
    items = {item.code: item for item in instrument.items.all()}
    unknown = set(answers) - set(items)
    if unknown:
        raise ValidationError({'answers': f'Unknown items: {", ".join(sorted(unknown))}'})
    clean, errors = {}, {}
    for code, item in items.items():
        value = answers.get(code)
        if value in (None, '', []):
            if item.required:
                errors[code] = 'Required.'
            continue
        try:
            clean[code] = _clean_value(item, value)
        except ValueError as exc:
            errors[code] = str(exc)
    if errors:
        raise ValidationError({'answers': errors})
    return clean


def _clean_value(item, value):
    if item.item_type == InstrumentItem.TYPE_LIKERT:
        low, high = int(item.scale.get('min', 1)), int(item.scale.get('max', 5))
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f'Must be an integer between {low} and {high}.')
        return value
    if item.item_type == InstrumentItem.TYPE_SINGLE:
        if str(value) not in _choice_values(item.options):
            raise ValueError('Not one of the options.')
        return str(value)
    if item.item_type == InstrumentItem.TYPE_MULTIPLE:
        if not isinstance(value, list) or not {str(v) for v in value} <= _choice_values(item.options):
            raise ValueError('Must be a list of options.')
        return sorted({str(v) for v in value})
    if item.item_type == InstrumentItem.TYPE_NUMBER:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError('Must be a number.')
        return value
    if not isinstance(value, str) or len(value) > 5000:
        raise ValueError('Must be text (max 5000 characters).')
    return value.strip()


def validate_observation_form(form):
    """The campaign's form definition itself."""
    if not isinstance(form, list):
        raise ValidationError('Must be a list of fields.')
    codes = set()
    for field in form:
        if not isinstance(field, dict) or not field.get('code') or not field.get('label'):
            raise ValidationError('Each field needs a code and a label.')
        if field.get('type') not in Campaign.FIELD_TYPES:
            raise ValidationError(f"Field {field['code']}: type must be one of {', '.join(Campaign.FIELD_TYPES)}.")
        if field['type'] in ('single_choice', 'multiple_choice') and not _choice_values(field.get('options')):
            raise ValidationError(f"Field {field['code']}: choice fields need options.")
        if field['code'] in codes:
            raise ValidationError(f"Duplicate field code {field['code']}.")
        codes.add(field['code'])
    return form


def validate_observations(campaign, observations):
    if not isinstance(observations, dict):
        raise ValidationError({'observations': 'Must be an object keyed by field code.'})
    fields = {f['code']: f for f in campaign.observation_form or []}
    unknown = set(observations) - set(fields)
    if unknown:
        raise ValidationError({'observations': f'Unknown fields: {", ".join(sorted(unknown))}'})
    clean, errors = {}, {}
    for code, field in fields.items():
        value = observations.get(code)
        if value in (None, '', []):
            if field.get('required'):
                errors[code] = 'Required.'
            continue
        kind = field['type']
        if kind == 'boolean' and isinstance(value, bool):
            clean[code] = value
        elif kind == 'number' and isinstance(value, (int, float)) and not isinstance(value, bool):
            clean[code] = value
        elif kind == 'single_choice' and str(value) in _choice_values(field.get('options')):
            clean[code] = str(value)
        elif kind == 'multiple_choice' and isinstance(value, list) and {str(v) for v in value} <= _choice_values(field.get('options')):
            clean[code] = sorted({str(v) for v in value})
        elif kind == 'text' and isinstance(value, str) and len(value) <= 2000:
            clean[code] = value.strip()
        else:
            errors[code] = f'Invalid value for a {kind} field.'
    if errors:
        raise ValidationError({'observations': errors})
    return clean
