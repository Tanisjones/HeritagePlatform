import time

from django.core.management.base import BaseCommand

from apps.ai_services.jobs import requeue_stale, run_one


class Command(BaseCommand):
    help = 'Process queued AI jobs (transcriptions) — the ai-worker container runs this.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='Process what is queued, then exit.')
        parser.add_argument('--interval', type=float, default=3.0)

    def handle(self, *args, once=False, interval=3.0, **options):
        requeue_stale()
        while True:
            worked = run_one()
            if once and not worked:
                return
            if not worked:
                time.sleep(interval)
