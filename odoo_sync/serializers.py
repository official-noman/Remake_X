"""DRF serializers for Odoo synchronization APIs.

Field lists are explicit on purpose: internal payloads such as
``OdooProduct.raw_data`` and ``SyncLog.error_detail`` are never exposed.
"""

from __future__ import annotations

from typing import Any

from rest_framework import serializers

from odoo_sync.models import OdooProduct, SyncConfig, SyncLog


class LocalProductSummarySerializer(serializers.Serializer):
    """Small nested representation of the local product mapped to Odoo."""

    id = serializers.CharField(read_only=True)
    name = serializers.CharField(read_only=True)
    sku = serializers.SerializerMethodField()
    price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    quantity = serializers.IntegerField(read_only=True)

    def get_sku(self, obj: Any) -> str:
        return str(getattr(obj, "sku", "") or "")


class OdooProductSerializer(serializers.ModelSerializer):
    """Read-only serializer for synchronized Odoo product records."""

    local_product = LocalProductSummarySerializer(read_only=True)

    class Meta:
        model = OdooProduct
        fields = (
            "id",
            "odoo_id",
            "local_product",
            "odoo_name",
            "odoo_sku",
            "odoo_price",
            "odoo_qty_available",
            "odoo_active",
            "odoo_categ_id",
            "odoo_categ_name",
            "last_synced_at",
            "sync_status",
            "sync_error_message",
            "created_at",
            "updated_at",
        )

    def get_fields(self) -> dict[str, serializers.Field]:
        fields = super().get_fields()
        for field in fields.values():
            field.read_only = True
        return fields


class SyncLogSerializer(serializers.ModelSerializer):
    """Serializer for Odoo synchronization run logs (no error_detail)."""

    get_duration = serializers.SerializerMethodField()

    class Meta:
        model = SyncLog
        fields = (
            "id",
            "sync_type",
            "status",
            "started_at",
            "finished_at",
            "records_fetched",
            "records_created",
            "records_updated",
            "records_skipped",
            "records_errored",
            "triggered_by",
            "duration_seconds",
            "get_duration",
        )

    def get_fields(self) -> dict[str, serializers.Field]:
        fields = super().get_fields()
        for field in fields.values():
            field.read_only = True
        return fields

    def get_get_duration(self, obj: SyncLog) -> str:
        return obj.get_duration()


class SyncConfigSerializer(serializers.ModelSerializer):
    """Writeable singleton configuration serializer for Odoo sync settings."""

    class Meta:
        model = SyncConfig
        fields = (
            "id",
            "sync_interval_minutes",
            "full_sync_interval_hours",
            "batch_size",
            "odoo_product_domain",
            "odoo_fields_to_sync",
            "auto_create_local_products",
            "conflict_resolution",
            "updated_at",
        )
        read_only_fields = ("id", "updated_at")


class TriggerSyncSerializer(serializers.Serializer):
    """Input serializer for queueing manual Odoo sync jobs."""

    sync_type = serializers.ChoiceField(choices=("full", "delta"))
    triggered_by = serializers.CharField(required=False, allow_blank=True, max_length=128)

    def validate_triggered_by(self, value: str) -> str:
        return value.strip() or "manual"
