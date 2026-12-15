"""Seed a demo catalog, demo users and Odoo sync history.

Safe to run on every start: existing records are updated, never duplicated.
Usage: python manage.py seed_demo
"""

import shutil
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from myapp.models import Product
from odoo_sync.models import OdooProduct, SyncConfig, SyncLog

DEMO_IMAGE_DIR = Path(settings.BASE_DIR) / 'static' / 'demo'

# Marketplace listings from sellers (myapp.Product)
LOCAL_PRODUCTS = [
    {
        'name': 'Patchwork Denim Backpack',
        'category': 'fashion',
        'description': 'Mini backpack stitched from five pairs of reclaimed jeans. Every piece is one of a kind.',
        'price': Decimal('49.00'), 'discount': 20, 'qty': 12,
        'materials': 'Reclaimed denim, cotton lining', 'image': 'denim-bag.webp',
    },
    {
        'name': 'Restored Oak Console Table',
        'category': 'furniture',
        'description': 'Solid oak console rescued from a 1970s office, sanded and finished in matte charcoal.',
        'price': Decimal('189.00'), 'discount': 15, 'qty': 3,
        'materials': 'Reclaimed oak, eco wax finish', 'image': 'console-table.webp',
    },
    {
        'name': 'Hand-Blown Recycled Glass Vase',
        'category': 'decor',
        'description': 'Teal vase hand-blown from recycled bottle glass. Bubbles and ripples make each one unique.',
        'price': Decimal('35.00'), 'discount': 10, 'qty': 20,
        'materials': '100% recycled glass', 'image': 'glass-vase.webp',
    },
    {
        'name': 'Chunky Knit Throw Blanket',
        'category': 'decor',
        'description': 'Heavy chunky-knit throw made from upcycled textile fibres. Machine washable.',
        'price': Decimal('79.00'), 'discount': 25, 'qty': 8,
        'materials': 'Upcycled textile yarn', 'image': 'knit-throw.webp',
    },
    {
        'name': 'Farmhouse Dining Set (Table + 4 Chairs)',
        'category': 'furniture',
        'description': 'Reclaimed pine dining table with four restored spindle chairs, painted in chalk white.',
        'price': Decimal('549.00'), 'discount': 10, 'qty': 2,
        'materials': 'Reclaimed pine, low-VOC paint', 'image': 'dining-set.webp',
    },
    {
        'name': 'Minimalist Hex Watch',
        'category': 'fashion',
        'description': 'Matte black hexagon watch with a strap made from recycled ocean plastic.',
        'price': Decimal('129.00'), 'discount': 5, 'qty': 15,
        'materials': 'Recycled steel case, ocean-plastic strap', 'image': 'hex-watch.webp',
    },
]

# Products "synced" from the Odoo ERP (odoo_sync.OdooProduct)
ODOO_PRODUCTS = [
    {'odoo_id': 1001, 'name': 'Eco Power Bank 10,000 mAh', 'sku': 'RX-PB-010', 'price': '39.99',
     'qty': 64, 'categ_id': 11, 'categ': 'Electronics', 'image': 'power-bank.webp', 'link': None},
    {'odoo_id': 1002, 'name': 'Reclaimed Wood Dining Table', 'sku': 'RX-FUR-204', 'price': '459.00',
     'qty': 4, 'categ_id': 12, 'categ': 'Furniture', 'image': 'dining-set.webp',
     'link': 'Farmhouse Dining Set (Table + 4 Chairs)'},
    {'odoo_id': 1003, 'name': 'Hex Watch - Recycled Strap', 'sku': 'RX-ACC-031', 'price': '119.00',
     'qty': 25, 'categ_id': 13, 'categ': 'Accessories', 'image': 'hex-watch.webp',
     'link': 'Minimalist Hex Watch'},
    {'odoo_id': 1004, 'name': 'Denim Crossbody Bag', 'sku': 'RX-BAG-118', 'price': '45.00',
     'qty': 30, 'categ_id': 14, 'categ': 'Bags', 'image': 'denim-bag.webp', 'link': None},
    {'odoo_id': 1005, 'name': 'Navy Knit Blanket', 'sku': 'RX-TEX-077', 'price': '69.00',
     'qty': 18, 'categ_id': 15, 'categ': 'Home Textiles', 'image': 'knit-throw.webp', 'link': None},
    {'odoo_id': 1006, 'name': 'Teal Glass Vase', 'sku': 'RX-DEC-052', 'price': '29.50',
     'qty': 40, 'categ_id': 16, 'categ': 'Home Decor', 'image': 'glass-vase.webp', 'link': None},
    # Not shown in the shop - they show the conflict / error states in the admin dashboard
    {'odoo_id': 1007, 'name': 'Oak Console Table (price mismatch)', 'sku': 'RX-FUR-205', 'price': '199.00',
     'qty': 2, 'categ_id': 12, 'categ': 'Furniture', 'image': 'console-table.webp', 'link': None,
     'status': OdooProduct.SyncStatus.CONFLICT,
     'error': 'Local price $189.00 differs from Odoo price $199.00 - manual review needed.'},
    {'odoo_id': 1008, 'name': 'Solar Lantern (discontinued)', 'sku': 'RX-OUT-009', 'price': '24.00',
     'qty': 0, 'categ_id': 17, 'categ': 'Garden', 'image': None, 'link': None,
     'status': OdooProduct.SyncStatus.ERROR,
     'error': 'Odoo product is archived; skipped until it is re-activated.'},
]


class Command(BaseCommand):
    help = 'Seed demo users, products and Odoo sync history (idempotent).'

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        now = timezone.now()

        # ── Users ────────────────────────────────────────────────────────────
        demo_user, _ = User.objects.get_or_create(
            email=settings.DEMO_USER_EMAIL,
            defaults={'username': 'demo', 'full_name': 'Demo Client', 'user_type': 'buyer'},
        )
        demo_user.set_password(settings.DEMO_USER_PASSWORD)
        # Staff + superuser so the client can open the Odoo sync dashboard
        demo_user.is_staff = True
        demo_user.is_superuser = True
        demo_user.save()

        seller, created = User.objects.get_or_create(
            email='seller@remakex.com',
            defaults={'username': 'remakex-studio', 'full_name': 'RemakeX Studio', 'user_type': 'seller'},
        )
        if created:
            seller.set_unusable_password()
            seller.save()

        # ── Images: copy into MEDIA_ROOT so ImageField URLs resolve ──────────
        media_demo = Path(settings.MEDIA_ROOT) / 'demo'
        media_demo.mkdir(parents=True, exist_ok=True)
        for img in DEMO_IMAGE_DIR.glob('*.webp'):
            target = media_demo / img.name
            if not target.exists():
                shutil.copyfile(img, target)

        # ── Marketplace products ────────────────────────────────────────────
        local_by_name = {}
        for p in LOCAL_PRODUCTS:
            product, _ = Product.objects.update_or_create(
                name=p['name'],
                defaults={
                    'seller': seller,
                    'category': p['category'],
                    'description': p['description'],
                    'price': p['price'],
                    'discount_percentage': p['discount'],
                    'quantity': p['qty'],
                    'materials': p['materials'],
                    'shipping_info': 'Free carbon-neutral shipping, 3-5 business days',
                    'image': f"demo/{p['image']}",
                    'is_available': True,
                    'is_upcycled': True,
                },
            )
            local_by_name[p['name']] = product

        # ── Odoo products ────────────────────────────────────────────────────
        for i, o in enumerate(ODOO_PRODUCTS):
            status = o.get('status', OdooProduct.SyncStatus.SYNCED)
            OdooProduct.objects.update_or_create(
                odoo_id=o['odoo_id'],
                defaults={
                    'odoo_name': o['name'],
                    'odoo_sku': o['sku'],
                    'odoo_price': Decimal(o['price']),
                    'odoo_qty_available': o['qty'],
                    'odoo_active': status != OdooProduct.SyncStatus.ERROR,
                    'odoo_categ_id': o['categ_id'],
                    'odoo_categ_name': o['categ'],
                    'local_product': local_by_name.get(o['link']),
                    'raw_data': {
                        'id': o['odoo_id'],
                        'name': o['name'],
                        'default_code': o['sku'],
                        'list_price': float(o['price']),
                        'qty_available': o['qty'],
                        'categ_id': [o['categ_id'], o['categ']],
                        'image': f"demo/{o['image']}" if o['image'] else None,
                    },
                    'last_synced_at': now - timedelta(minutes=12 + i),
                    'sync_status': status,
                    'sync_error_message': o.get('error', ''),
                },
            )

        SyncConfig.objects.get_or_create(pk=1)

        # ── Sync history (only once, so the dashboard isn't flooded) ────────
        if not SyncLog.objects.filter(triggered_by__startswith='demo').exists():
            history = [
                # (sync_type, status, started minutes ago, duration s, fetched, created, updated, skipped, errored)
                (SyncLog.SyncType.FULL, SyncLog.Status.SUCCESS, 26 * 60, 84, 8, 8, 0, 0, 0, 'demo-celery-beat'),
                (SyncLog.SyncType.DELTA, SyncLog.Status.SUCCESS, 6 * 60, 9, 3, 0, 3, 0, 0, 'demo-celery-beat'),
                (SyncLog.SyncType.MANUAL, SyncLog.Status.PARTIAL, 3 * 60, 21, 8, 0, 6, 1, 1, 'demo-admin'),
                (SyncLog.SyncType.WEBHOOK, SyncLog.Status.SUCCESS, 90, 2, 1, 0, 1, 0, 0, 'demo-odoo-webhook'),
                (SyncLog.SyncType.DELTA, SyncLog.Status.SUCCESS, 12, 7, 2, 0, 2, 0, 0, 'demo-celery-beat'),
            ]
            for sync_type, status, ago, dur, fetched, created_n, updated, skipped, errored, by in history:
                log = SyncLog.objects.create(
                    sync_type=sync_type,
                    status=status,
                    records_fetched=fetched,
                    records_created=created_n,
                    records_updated=updated,
                    records_skipped=skipped,
                    records_errored=errored,
                    triggered_by=by,
                    error_detail=(
                        {'1008': 'Odoo product is archived; skipped until it is re-activated.'}
                        if errored else {}
                    ),
                )
                started = now - timedelta(minutes=ago)
                SyncLog.objects.filter(pk=log.pk).update(
                    started_at=started,
                    finished_at=started + timedelta(seconds=dur),
                    duration_seconds=dur,
                )

        self.stdout.write(self.style.SUCCESS(
            f'Demo data ready: {Product.objects.count()} products, '
            f'{OdooProduct.objects.count()} Odoo products, login {settings.DEMO_USER_EMAIL}'
        ))
