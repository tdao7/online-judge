# -*- coding: utf-8 -*-
from __future__ import annotations

import json

from django.core.management.base import BaseCommand

from arena import hub_sync
from arena.models import PaymentOrder


class Command(BaseCommand):
    help = 'Verify Hub Revenue connection or backfill PAID/OVERPAID Arena orders to VCoderLog Hub.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--check',
            action='store_true',
            help='Only check authenticated HMAC-SHA256 connection to Hub Revenue API.',
        )
        parser.add_argument(
            '--limit',
            type=int,
            default=200,
            help='Maximum number of paid orders to backfill.',
        )

    def handle(self, *args, **options):
        if options['check']:
            ok, status, resp = hub_sync.check_connection()
            self.stdout.write(json.dumps({'ok': ok, 'http_status': status, 'response': resp}, ensure_ascii=False, indent=2))
            if not ok:
                raise SystemExit(1)
            return

        if not hub_sync.is_configured():
            self.stderr.write('Hub revenue sync is not configured (.hub_revenue.env missing or incomplete).')
            raise SystemExit(1)

        qs = (
            PaymentOrder.objects.filter(status__in=('PAID', 'OVERPAID'))
            .select_related('plan', 'user')
            .order_by('paid_at', 'id')[: options['limit']]
        )
        total = 0
        synced = 0
        failed = 0
        for order in qs:
            total += 1
            ok, status, resp = hub_sync.sync_order_now(order.pk)
            if ok:
                synced += 1
                self.stdout.write(f'[OK] {order.payment_code} -> HTTP {status}')
            else:
                failed += 1
                self.stderr.write(f'[FAIL] {order.payment_code} -> HTTP {status}: {resp}')

        self.stdout.write(json.dumps({'total': total, 'synced': synced, 'failed': failed}, ensure_ascii=False))
        if failed > 0:
            raise SystemExit(1)
