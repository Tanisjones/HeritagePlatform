import threading
import time
from pathlib import Path

from django.core.management.base import BaseCommand

from apps.ai_services.jobs import requeue_stale, run_one

# Same budget requeue_stale() gives a running job before calling it dead.
JOB_MINUTES = 30


class Heartbeat:
    """Touches a file every few seconds for the container healthcheck
    (docker-compose.prod.yml: file must be < 2 min old) — but only until the
    deadline the loop last promised. Idle, that is one poll interval away, so a
    hung loop goes unhealthy within minutes; a long transcription gets the full
    JOB_MINUTES before it counts as hung."""

    def __init__(self, path: Path, period: float = 20.0):
        self.path, self.period = path, period
        self.deadline = 0.0
        threading.Thread(target=self._run, daemon=True, name='ai-worker-heartbeat').start()

    def expect_within(self, seconds: float):
        self.deadline = time.monotonic() + seconds
        self._touch()

    def _touch(self):
        if time.monotonic() < self.deadline:
            self.path.touch()

    def _run(self):
        while True:
            time.sleep(self.period)
            self._touch()


class Command(BaseCommand):
    help = 'Process queued AI jobs (transcriptions) — the ai-worker container runs this.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='Process what is queued, then exit.')
        parser.add_argument('--interval', type=float, default=3.0)
        parser.add_argument('--heartbeat-file', default='/tmp/ai-worker-heartbeat',
                            help='Touched while the loop is alive (healthcheck); empty to disable.')

    def handle(self, *args, once=False, interval=3.0, heartbeat_file='', **options):
        heartbeat = Heartbeat(Path(heartbeat_file)) if heartbeat_file and not once else None
        requeue_stale(minutes=JOB_MINUTES)
        while True:
            if heartbeat:
                heartbeat.expect_within(JOB_MINUTES * 60)
            worked = run_one()
            if once and not worked:
                return
            if not worked:
                if heartbeat:
                    heartbeat.expect_within(interval + 60)
                time.sleep(interval)
