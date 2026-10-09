from importlib import import_module

from django.core.management.base import BaseCommand, CommandError

from apps.cities.branding import sync_branding
from apps.cities.models import City


class Command(BaseCommand):
    help = (
        "Fill in per-city branding (hero image, accent color, description) from "
        "data/cities/<slug>.py for cities that already exist. Content-free and "
        "idempotent — unlike seed_city it inserts no heritage items, so it is "
        "safe to run on every boot in production."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--city",
            dest="slug",
            help="Only sync this city slug (default: every city with a dataset).",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Overwrite branding that is already set (default: fill blanks only, "
                 "so admin edits survive).",
        )
        parser.add_argument(
            "--skip-media-downloads",
            action="store_true",
            help="Sync text branding only; never fetch remote hero images.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would change without writing anything.",
        )

    def handle(self, *args, **options):
        cities = City.objects.all()
        if options["slug"]:
            cities = cities.filter(slug=options["slug"])
            if not cities.exists():
                raise CommandError(f'No city with slug "{options["slug"]}".')

        downloader = (
            (lambda url, timeout=15: None)
            if options["skip_media_downloads"]
            else None
        )
        synced = missing = 0

        for city in cities.order_by("order", "name"):
            city_def = self._load_city_def(city.slug)
            if city_def is None:
                # Admin-created cities have no dataset — expected, not an error.
                # They fall back to a slug-derived gradient in the SPA.
                missing += 1
                self.stdout.write(
                    f'  – {city.slug}: no data/cities/{city.slug}.py, skipped'
                )
                continue

            if options["dry_run"]:
                pending = self._pending_fields(city, city_def, options["force"])
                if pending:
                    synced += 1
                    self.stdout.write(f'  ~ {city.slug}: would set {", ".join(pending)}')
                else:
                    self.stdout.write(f'  ✓ {city.slug}: already branded')
                continue

            kwargs = {"force": options["force"], "log": self._warn}
            if downloader is not None:
                kwargs["downloader"] = downloader
            changed = sync_branding(city, city_def, **kwargs)
            if changed:
                synced += 1
                self.stdout.write(
                    self.style.SUCCESS(f'  ✓ {city.slug}: set {", ".join(changed)}')
                )
            else:
                self.stdout.write(f'  ✓ {city.slug}: already branded')

        verb = "would update" if options["dry_run"] else "updated"
        self.stdout.write(
            self.style.SUCCESS(
                f"City branding: {verb} {synced} city(ies)"
                + (f", {missing} without a dataset" if missing else "")
            )
        )

    # ---------------------------------------------------------------- helpers

    def _warn(self, message):
        self.stdout.write(self.style.WARNING(f"    {message}"))

    @staticmethod
    def _load_city_def(slug):
        try:
            module = import_module(f"data.cities.{slug.replace('-', '_')}")
        except ImportError:
            return None
        return getattr(module, "CITY", None)

    @staticmethod
    def _pending_fields(city, city_def, force):
        """Field names sync_branding would write — kept in step with it."""
        from apps.cities.branding import BRANDING_TEXT_FIELDS

        pending = [
            field for field in BRANDING_TEXT_FIELDS
            if city_def.get(field) and (force or not getattr(city, field, ""))
        ]
        if city_def.get("hero_image_url") and (force or not city.hero_image):
            pending.append("hero_image")
        return pending
