"""
Per-city branding: hero image, accent color, description.

The city datasets under `data/cities/` are the source of truth for branding,
but until now they were only reachable through `seed_city` — which also
inserts demo heritage content. Production runs with seeding off, so every
city there was left un-branded and the gateway rendered an identical gradient
card for each one. This module is the content-free half of that seeding: it
fills branding in on cities that already exist and creates nothing, so it is
safe to run unattended on every boot in any environment.

Fill-in is non-destructive by default — only blank fields are written, so a
curator's edits in the admin survive a redeploy. `force=True` overwrites.
"""

import logging
from io import BytesIO

from django.core.files.base import ContentFile

try:  # `requests` ships in requirements/base.txt; degrade rather than crash.
    import requests
except ImportError:  # pragma: no cover - only hit on very old images
    requests = None

logger = logging.getLogger(__name__)

# Heroes are rendered as ~1/2-viewport-wide cards on the gateway and as a
# full-bleed banner on the city landing. Wikimedia originals are frequently
# 4000px/3MB+, which is pure page weight at those sizes.
HERO_MAX_WIDTH = 1600
HERO_QUALITY = 82

# Text branding copied verbatim from the dataset. `description` is the default
# -language (es) column under modeltranslation; `description_en` its translation.
BRANDING_TEXT_FIELDS = ('brand_color', 'description', 'description_en')

USER_AGENT = (
    'HeritagePlatformSeeder/1.0 '
    '(participatory heritage platform; demo-data seeding)'
)


def download_image(url, timeout=15):
    """Fetch a remote image, returning a ContentFile or None on any failure.

    Never raises: branding is best-effort, and a missing hero must not take
    down a container start.
    """
    if requests is None:
        logger.warning('`requests` is not installed; skipping image download.')
        return None
    try:
        # Wikimedia (where the city datasets point) answers the default
        # python-requests User-Agent with 403 — send a descriptive one.
        response = requests.get(
            url, timeout=timeout, headers={'User-Agent': USER_AGENT}
        )
        if response.status_code == 200:
            return ContentFile(response.content)
        logger.warning('Download failed (%s) for %s', response.status_code, url)
    except Exception as exc:  # noqa: BLE001 - best-effort by design
        logger.warning('Failed to download image %s: %s', url, exc)
    return None


def optimize_hero(content, *, max_width=HERO_MAX_WIDTH, quality=HERO_QUALITY):
    """Downscale/re-encode a hero to a web-sized progressive JPEG.

    Returns the original content untouched if Pillow can't read it — an
    oversized hero still beats no hero.
    """
    try:
        from PIL import Image, ImageOps

        image = Image.open(content)
        image = ImageOps.exif_transpose(image)  # honour camera orientation
        if image.mode != 'RGB':
            image = image.convert('RGB')
        if image.width > max_width:
            height = round(image.height * max_width / image.width)
            image = image.resize((max_width, height), Image.LANCZOS)
        buffer = BytesIO()
        image.save(
            buffer, format='JPEG', quality=quality, optimize=True, progressive=True
        )
        return ContentFile(buffer.getvalue())
    except Exception as exc:  # noqa: BLE001 - fall back to the original bytes
        logger.warning('Could not optimize hero image (%s); using original.', exc)
        content.seek(0)
        return content


def sync_branding(city, city_def, *, downloader=download_image, force=False, log=None):
    """Fill `city`'s branding from a `data/cities/<slug>.py` CITY dict.

    Saves the city and returns the list of field names actually written (empty
    when everything was already set). `downloader` is injectable so callers can
    disable network access (`--skip-media-downloads`) or stub it in tests.
    """
    def emit(message):
        if log:
            log(message)

    changed = []

    for field in BRANDING_TEXT_FIELDS:
        value = city_def.get(field)
        if not value or (getattr(city, field, '') and not force):
            continue
        setattr(city, field, value)
        changed.append(field)

    hero_url = city_def.get('hero_image_url')
    if hero_url and (force or not city.hero_image):
        content = downloader(hero_url)
        if content:
            # Replacing: drop the old file first, otherwise Django uniquifies
            # the name and the previous hero is orphaned in MEDIA_ROOT.
            if city.hero_image:
                city.hero_image.delete(save=False)
            city.hero_image.save(
                f'{city.slug}_hero.jpg', optimize_hero(content), save=False
            )
            changed.append('hero_image')
        else:
            emit(f'hero image unavailable for "{city.slug}" ({hero_url})')

    if changed:
        city.save()
    return changed
