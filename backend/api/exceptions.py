"""API-wide exception handling."""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError
from rest_framework.views import exception_handler as drf_exception_handler


def exception_handler(exc, context):
    # A malformed id in a body/query lookup (e.g. get_object_or_404 with a
    # non-UUID) raises Django's ValidationError, which DRF would turn into a
    # 500. It is the client's mistake: answer 400.
    if isinstance(exc, DjangoValidationError):
        exc = ValidationError(exc.message_dict if hasattr(exc, 'error_dict') else exc.messages)
    return drf_exception_handler(exc, context)
