from django.apps import AppConfig


class ResearchConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.research'
    verbose_name = 'Research & data collection'

    def ready(self):
        from . import dataversion, files  # noqa: F401 — files registers the file-erasure signal
        dataversion.connect()
