"""Demo-mode simulation of Odoo, used when DEMO_MODE=True and no ODOO_URL is set.

Lets a client click "Trigger Sync" in the dashboard and see a realistic result
without a real Odoo server.
"""

from __future__ import annotations

import random
import uuid
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.utils import timezone

from odoo_sync.models import OdooProduct, SyncLog


def is_demo() -> bool:
    return bool(getattr(settings, "DEMO_MODE", False)) and not getattr(settings, "ODOO_URL", "")


def demo_health() -> dict[str, Any]:
    return {"status": "ok", "latency_ms": random.randint(38, 95), "odoo_version": "17.0 (demo)"}


def simulate_sync(sync_type: str, triggered_by: str) -> SyncLog:
    """Create a finished, successful SyncLog and refresh product timestamps."""
    now = timezone.now()
    synced = OdooProduct.objects.filter(sync_status=OdooProduct.SyncStatus.SYNCED)
    total = OdooProduct.objects.count()
    is_full = sync_type == "full"
    fetched = total if is_full else max(1, min(3, synced.count()))

    synced.update(last_synced_at=now)

    log = SyncLog.objects.create(
        sync_type=SyncLog.SyncType.FULL if is_full else SyncLog.SyncType.DELTA,
        status=SyncLog.Status.SUCCESS,
        records_fetched=fetched,
        records_created=0,
        records_updated=fetched - (1 if is_full else 0),
        records_skipped=1 if is_full else 0,
        records_errored=0,
        triggered_by=triggered_by,
    )
    duration = random.uniform(4, 12) if is_full else random.uniform(1, 4)
    SyncLog.objects.filter(pk=log.pk).update(
        finished_at=log.started_at + timedelta(seconds=duration),
        duration_seconds=duration,
    )
    log.refresh_from_db()
    return log


def demo_task_id() -> str:
    return f"demo-{uuid.uuid4().hex[:12]}"
