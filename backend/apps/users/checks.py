from django.conf import settings
from django.core.checks import Warning, register


@register()
def privacy_controller_check(app_configs, **kwargs):
    """Outside DEBUG the privacy notice (/api/v1/legal/privacy/) must name the
    data controller (RGPD art. 13); otherwise it says "pendiente de configurar".
    A warning, not an error: `migrate` in the entrypoint runs checks and a
    missing name must not take the site down."""
    if settings.DEBUG:
        return []
    missing = [name for name in ('PRIVACY_CONTROLLER_NAME', 'PRIVACY_CONTACT_EMAIL')
               if not getattr(settings, name, '')]
    if not missing:
        return []
    return [Warning(
        f'{", ".join(missing)} not set: the privacy notice shows no data controller.',
        hint='Set them in .env.prod (see DEPLOY.md) and restart the backend.',
        id='users.W001',
    )]
