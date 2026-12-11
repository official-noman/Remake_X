"""URL routes for Odoo synchronization APIs.

Mounted at ``api/v1/odoo-sync/`` in ``upcycle.urls``, so the probes below are
``/api/v1/odoo-sync/healthz/`` and ``/api/v1/odoo-sync/readyz/``. The root
``/healthz/`` and ``/readyz/`` routes point at the same views
(``odoo_sync.health.healthz_view`` / ``readyz_view``).
"""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from odoo_sync.health import healthz_view, readyz_view
from odoo_sync.views import (
    OdooProductViewSet,
    SyncConfigViewSet,
    SyncLogViewSet,
    SyncTriggerViewSet,
    odoo_health_view,
)

router = DefaultRouter()
router.register("products", OdooProductViewSet, basename="odoo-product")
router.register("logs", SyncLogViewSet, basename="sync-log")
router.register("config", SyncConfigViewSet, basename="sync-config")
router.register("sync", SyncTriggerViewSet, basename="sync-trigger")

urlpatterns = [
    path("healthz/", healthz_view, name="odoo-sync-healthz"),
    path("readyz/", readyz_view, name="odoo-sync-readyz"),
    # Staff-only live Odoo probe (authenticates against Odoo on every hit).
    path("health/", odoo_health_view, name="odoo-health"),
    path("", include(router.urls)),
]
