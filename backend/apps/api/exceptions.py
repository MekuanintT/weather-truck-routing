"""Maps service-layer errors and validation errors to a consistent JSON shape:
{"error": "<readable message>", "details": {...optional}}"""
import logging

from django.conf import settings
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

from apps.services.errors import (ConfigError, InvalidTripError, NoRouteError,
                                  PlaceNotFoundError, UpstreamError)


logger = logging.getLogger(__name__)


def handler(exc, context):
    if isinstance(exc, InvalidTripError):
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, (NoRouteError, PlaceNotFoundError)):
        return Response({"error": str(exc)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
    if isinstance(exc, ConfigError):
        return Response({"error": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    if isinstance(exc, UpstreamError):
        return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
    response = exception_handler(exc, context)
    if response is not None and isinstance(exc, ValidationError):
        response.data = {"error": "Invalid request", "details": response.data}
    if response is None:
        # An unexpected bug: log the full traceback, return JSON instead of an HTML error page.
        logger.error("Unhandled error in %s", context["view"].__class__.__name__, exc_info=exc)
        message = "Unexpected server error."
        if settings.DEBUG:   # reveal the cause in development only, never in production
            message += f" ({type(exc).__name__}: {exc})"
        return Response({"error": message}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    return response
