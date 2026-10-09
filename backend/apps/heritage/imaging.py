"""Server-side image hygiene: every uploaded image loses its metadata.

Phones embed EXIF (GPS position, device, capture time) in photos. The client
strips it when it can, but not always (HEIC, undecodable files, raw API
uploads), and research evidence must never carry a participant's location by
accident. The pixels are re-encoded without metadata; the EXIF orientation is
applied first so the picture still looks right.
"""

import io
import logging
from pathlib import Path

from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

logger = logging.getLogger(__name__)

_FORMATS = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp', 'GIF': 'gif'}


def strip_image_metadata(uploaded):
    """Return a ContentFile of `uploaded` re-encoded without metadata, or
    None when it isn't an image Pillow can rewrite (the caller keeps the
    original then — e.g. SVG, or a format Pillow can't read)."""
    try:
        uploaded.seek(0)
        image = Image.open(uploaded)
        fmt = image.format
        if fmt not in _FORMATS:
            return None
        if fmt == 'GIF' and getattr(image, 'is_animated', False):
            return None  # re-encoding would drop frames; GIFs carry no GPS EXIF
        image = ImageOps.exif_transpose(image)
        out = io.BytesIO()
        params = {'quality': 90, 'optimize': True} if fmt in ('JPEG', 'WEBP') else {}
        if fmt == 'JPEG' and image.mode not in ('RGB', 'L'):
            image = image.convert('RGB')
        # No exif=/icc_profile=/pnginfo= passed: Pillow writes none.
        image.save(out, format=fmt, **params)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        logger.info('Image metadata not stripped (%s): %s', getattr(uploaded, 'name', '?'), exc)
        return None
    finally:
        try:
            uploaded.seek(0)
        except (OSError, ValueError):
            pass
    name = Path(getattr(uploaded, 'name', 'image') or 'image').stem
    return ContentFile(out.getvalue(), name=f'{name}.{_FORMATS[fmt]}')


def sanitize_uploaded_image(uploaded):
    """For user uploads that ARE images: the re-encoded, metadata-free file.
    Formats that can't be rewritten (HEIC, TIFF, SVG — which can also carry
    scripts —, corrupt files) are refused rather than stored with their EXIF,
    so the privacy notice's promise holds on every path. Animated GIFs pass
    unchanged (no GPS EXIF; re-encoding would drop frames)."""
    from rest_framework.exceptions import ValidationError

    try:
        uploaded.seek(0)
        with Image.open(uploaded) as probe:
            fmt, animated = probe.format, getattr(probe, 'is_animated', False)
    except (UnidentifiedImageError, OSError, ValueError):
        fmt, animated = None, False
    finally:
        try:
            uploaded.seek(0)
        except (OSError, ValueError):
            pass
    if fmt == 'GIF' and animated:
        return uploaded
    clean = strip_image_metadata(uploaded) if fmt in _FORMATS else None
    if clean is None:
        raise ValidationError({'file': 'Formato de imagen no admitido: usa JPG, PNG, WebP o GIF.'})
    return clean
