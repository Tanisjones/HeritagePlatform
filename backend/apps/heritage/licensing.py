"""
Content licences — the vocabulary every licensable record (media, LOM rights,
lesson plans, educational resources) shares.

Values are SPDX identifiers where SPDX has one (so exports can carry them
verbatim); the public-domain mark and "all rights reserved" use plain slugs.
An empty value means "not specified" — such content must not be offered as an
open educational resource.
"""

from django.utils.translation import gettext_lazy as _

LICENSE_CC0 = 'CC0-1.0'
LICENSE_CC_BY = 'CC-BY-4.0'
LICENSE_CC_BY_SA = 'CC-BY-SA-4.0'
LICENSE_CC_BY_NC = 'CC-BY-NC-4.0'
LICENSE_CC_BY_NC_SA = 'CC-BY-NC-SA-4.0'
LICENSE_CC_BY_ND = 'CC-BY-ND-4.0'
LICENSE_CC_BY_NC_ND = 'CC-BY-NC-ND-4.0'
LICENSE_PUBLIC_DOMAIN = 'public-domain'
LICENSE_ALL_RIGHTS_RESERVED = 'all-rights-reserved'

LICENSE_CHOICES = [
    (LICENSE_CC_BY, 'CC BY 4.0'),
    (LICENSE_CC_BY_SA, 'CC BY-SA 4.0'),
    (LICENSE_CC_BY_NC, 'CC BY-NC 4.0'),
    (LICENSE_CC_BY_NC_SA, 'CC BY-NC-SA 4.0'),
    (LICENSE_CC_BY_ND, 'CC BY-ND 4.0'),
    (LICENSE_CC_BY_NC_ND, 'CC BY-NC-ND 4.0'),
    (LICENSE_CC0, 'CC0 1.0'),
    (LICENSE_PUBLIC_DOMAIN, _('Public domain')),
    (LICENSE_ALL_RIGHTS_RESERVED, _('All rights reserved')),
]

# Default for content authored on the platform (lesson plans, resources):
# share-alike keeps derived adaptations open too.
DEFAULT_AUTHORED_LICENSE = LICENSE_CC_BY_SA

LICENSE_URLS = {
    LICENSE_CC_BY: 'https://creativecommons.org/licenses/by/4.0/',
    LICENSE_CC_BY_SA: 'https://creativecommons.org/licenses/by-sa/4.0/',
    LICENSE_CC_BY_NC: 'https://creativecommons.org/licenses/by-nc/4.0/',
    LICENSE_CC_BY_NC_SA: 'https://creativecommons.org/licenses/by-nc-sa/4.0/',
    LICENSE_CC_BY_ND: 'https://creativecommons.org/licenses/by-nd/4.0/',
    LICENSE_CC_BY_NC_ND: 'https://creativecommons.org/licenses/by-nc-nd/4.0/',
    LICENSE_CC0: 'https://creativecommons.org/publicdomain/zero/1.0/',
    LICENSE_PUBLIC_DOMAIN: 'https://creativecommons.org/publicdomain/mark/1.0/',
}

# Licences that allow reuse without permission — i.e. the content is an OER.
OPEN_LICENSES = frozenset(LICENSE_URLS)


# Open licences that also allow derivatives (adaptations). ND and closed or
# unspecified licences do not: only the rights holder may adapt such content.
ADAPTABLE_LICENSES = OPEN_LICENSES - {LICENSE_CC_BY_ND, LICENSE_CC_BY_NC_ND}


def license_label(value):
    return str(dict(LICENSE_CHOICES).get(value, '')) if value else ''


def license_url(value):
    return LICENSE_URLS.get(value, '')


def is_open_license(value):
    return value in OPEN_LICENSES


def allows_derivatives(value):
    return value in ADAPTABLE_LICENSES


def rights_statement(value, attribution=''):
    """One-line human-readable statement for exports, e.g.
    'CC BY 4.0 — https://creativecommons.org/licenses/by/4.0/ — © Ana Pérez'."""
    parts = [p for p in (license_label(value), license_url(value), attribution.strip()) if p]
    return ' — '.join(parts)
