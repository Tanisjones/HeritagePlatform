from django.conf import settings
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView


class PrivacyNoticeView(APIView):
    """GET /api/v1/legal/privacy/ — the privacy notice (data/legal/privacy_es.py)
    with the controller's identity from settings."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        from data.legal import privacy_es as notice

        controller = {
            'name': getattr(settings, 'PRIVACY_CONTROLLER_NAME', ''),
            'contact_email': getattr(settings, 'PRIVACY_CONTACT_EMAIL', ''),
        }
        values = {'controller': controller['name'] or 'el responsable de esta instalación (pendiente de configurar)',
                  'contact': controller['contact_email'] or 'la dirección de contacto (pendiente de configurar)'}
        sections = [{**s, 'body_markdown': s['body_markdown'].format(**values)} for s in notice.SECTIONS]
        return Response({'version': notice.VERSION, 'updated_at': notice.UPDATED_AT, 'controller': controller,
                         'sections': sections})
