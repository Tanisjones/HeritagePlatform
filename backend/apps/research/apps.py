from django.apps import AppConfig


class ResearchConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.research'
    verbose_name = 'Research & data collection'

    def ready(self):
        from . import files  # noqa: F401 — registers the file-erasure signal
