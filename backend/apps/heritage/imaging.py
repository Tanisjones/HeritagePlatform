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
