"""Move evidence photos that predate private storage out of the public media
library: copy each into a private EvidenceFile, then delete the MediaFile and
its bytes (they were readable by anyone with the URL)."""

from pathlib import Path

from django.core.files.base import ContentFile
from django.db import migrations


def move_media(apps, schema_editor):
    from apps.heritage.imaging import strip_image_metadata

    FieldEvidence = apps.get_model('research', 'FieldEvidence')
    EvidenceFile = apps.get_model('research', 'EvidenceFile')
    for evidence in FieldEvidence.objects.prefetch_related('media'):
        for media in evidence.media.all():
            try:
                with media.file.open('rb') as fh:
                    content = ContentFile(fh.read(), name=Path(media.file.name).name)
            except (FileNotFoundError, OSError, ValueError):
                content = None
            if content is not None:
                if media.file_type == 'image':
                    content = strip_image_metadata(content) or content
                EvidenceFile.objects.create(evidence=evidence, file=content, file_type=media.file_type,
                                            mime_type=media.mime_type or '', size=content.size)
                media.file.delete(save=False)
            evidence.media.remove(media)
            media.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('research', '0003_consentrecord_credential_and_more'),
        ('heritage', '0020_heritageitem_client_uuid_and_more'),
    ]

    operations = [
        migrations.RunPython(move_media, migrations.RunPython.noop),
    ]
