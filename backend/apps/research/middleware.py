"""CORS for the xAPI endpoints only.

Exported packages run inside the LMS's origin (any Moodle, Canvas…), so the
platform's CORS allow-list can't name them. The LRS endpoints authenticate
with an Authorization header (LRS credential or JWT) and never with cookies,
so allowing any origin here — without credentials — exposes nothing a
cross-site page could exploit. Everything else keeps the global CORS policy.
"""

from django.http import HttpResponse

XAPI_PREFIX = '/api/v1/xapi/'
ALLOW_HEADERS = 'Authorization, Content-Type, X-Experience-API-Version'
EXPOSE_HEADERS = 'X-Experience-API-Version, X-HP-Discarded'


class XAPICorsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith(XAPI_PREFIX):
            return self.get_response(request)
        if request.method == 'OPTIONS':
            response = HttpResponse(status=204)
        else:
            response = self.get_response(request)
        response['Access-Control-Allow-Origin'] = '*'
        response['Access-Control-Allow-Methods'] = 'GET, POST, PUT, OPTIONS'
        response['Access-Control-Allow-Headers'] = ALLOW_HEADERS
        response['Access-Control-Expose-Headers'] = EXPOSE_HEADERS
        response['Access-Control-Max-Age'] = '86400'
        return response
