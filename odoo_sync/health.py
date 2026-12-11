"""Health checks: liveness, readiness, and the Odoo connection probe.

``healthz_view`` / ``readyz_view`` are wired under the odoo-sync prefix in
``odoo_sync.urls`` and are also importable for root-level routes, e.g.::

    from odoo_sync.health import healthz_view, readyz_view
    path("healthz/", healthz_view, name="healthz")
    path("readyz/", readyz_view, name="readyz")
"""

from __future__ import annotations

import time
from typing import Any

import structlog
from django.core.cache import cache
from django.db import connection
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from odoo_sync.connector import get_connector

logger = structlog.get_logger(__name__)


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def healthz_view(request: Request) -> Response:
    """Liveness probe: process is up. Touches no dependencies."""
    return Response({"status": "ok"}, status=status.HTTP_200_OK)


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def readyz_view(request: Request) -> Response:
    """Readiness probe: database and cache (Redis when configured) reachable.

    Deliberately does not call Odoo — that probe is staff-only
    (``odoo_health_view``) because it performs a live Odoo authentication.
    """
    checks: dict[str, str] = {}

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        checks["database"] = "ok"
    except Exception:
        logger.exception("readyz_database_check_failed")
        checks["database"] = "error"

    try:
        cache.set("readyz", "ok", timeout=5)
        if cache.get("readyz") != "ok":
            raise RuntimeError("cache round-trip failed")
        checks["cache"] = "ok"
    except Exception:
        logger.exception("readyz_cache_check_failed")
        checks["cache"] = "error"

    ready = all(value == "ok" for value in checks.values())
    return Response(
        {"status": "ok" if ready else "error", "checks": checks},
        status=status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE,
    )


def check_odoo_connection() -> dict[str, Any]:
    """Check the connection to Odoo and return health status."""
    start_time = time.time()
    try:
        connector = get_connector()
        # authenticate will test the connection
        connector.authenticate()
        # call version on common endpoint
        version_info = connector._common.version()
        latency_ms = int((time.time() - start_time) * 1000)
        return {
            "status": "ok",
            "latency_ms": latency_ms,
            "odoo_version": version_info.get("server_version", "unknown"),
        }
    except Exception as exc:
        latency_ms = int((time.time() - start_time) * 1000)
        logger.warning("odoo_health_check_failed", error=str(exc))
        return {
            "status": "down",
            "latency_ms": latency_ms,
            "odoo_version": "unknown",
        }
