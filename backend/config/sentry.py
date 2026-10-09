"""Sentry event scrubbing: only what's needed to debug — exception type,
message and stack (file/line/function) — never personal data."""

import re

_EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')


def _redact(text):
    return _EMAIL.sub('[email]', text) if isinstance(text, str) else text


def scrub_sentry_event(event, hint=None):
    event.pop('user', None)
    event.pop('extra', None)
    request = event.get('request')
    if isinstance(request, dict):
        for key in ('data', 'cookies', 'env', 'query_string'):
            request.pop(key, None)
        headers = request.get('headers')
        if isinstance(headers, dict):
            request['headers'] = {k: v for k, v in headers.items()
                                  if k.lower() in ('user-agent', 'accept', 'content-type', 'x-city')}
        if 'url' in request:
            request['url'] = str(request['url']).split('?', 1)[0]
    for exception in (event.get('exception') or {}).get('values') or []:
        exception['value'] = _redact(exception.get('value'))
        for frame in (exception.get('stacktrace') or {}).get('frames') or []:
            frame.pop('vars', None)
    if 'logentry' in event and isinstance(event['logentry'], dict):
        event['logentry']['message'] = _redact(event['logentry'].get('message'))
        event['logentry'].pop('params', None)
    for crumb in (event.get('breadcrumbs') or {}).get('values') or []:
        crumb.pop('data', None)
        crumb['message'] = _redact(crumb.get('message'))
    return event
