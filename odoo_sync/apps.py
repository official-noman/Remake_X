"""Django app configuration for Odoo synchronization."""

import logging
import os

from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

logger = logging.getLogger(__name__)


class OdooSyncConfig(AppConfig):
    """Application configuration for the Odoo sync service."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "odoo_sync"

    def ready(self) -> None:
        """Validate required Odoo settings when Django starts."""
        required_settings = (
            "ODOO_URL",
            "ODOO_DB",
            "ODOO_USERNAME",
            "ODOO_PASSWORD",
        )
        missing_settings = [
            setting_name
            for setting_name in required_settings
            if not getattr(settings, setting_name, None)
        ]

        if missing_settings:
            missing = ", ".join(missing_settings)
            message = (
                "Missing Odoo configuration setting(s): "
                f"{missing}. Odoo sync will not run until they are set "
                "as environment variables."
            )
            # The storefront must be able to launch (e.g. COD-only) before
            # an Odoo instance exists, so missing config is a warning by
            # default. Set ODOO_SYNC_REQUIRED=True to fail fast instead.
            if os.environ.get("ODOO_SYNC_REQUIRED", "").lower() in ("1", "true", "yes"):
                raise ImproperlyConfigured(message)
            logger.warning(message)
