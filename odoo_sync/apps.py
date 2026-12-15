"""Django app configuration for Odoo synchronization."""

from django.apps import AppConfig
from django.conf import settings
import logging

logger = logging.getLogger(__name__)


class OdooSyncConfig(AppConfig):
    """Application configuration for the Odoo sync service."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "odoo_sync"

    def ready(self) -> None:
        """Warn (instead of crashing) when Odoo settings are missing.

        The rest of the site works without Odoo; only sync features need it.
        """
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
            logger.warning(
                "Odoo sync disabled - missing setting(s): %s. "
                "Define them as environment variables to enable syncing.",
                missing,
            )
