"""Who may do what with research data.

Study governance is per study (StudyMember roles), not per city: a study can
span cities and its data belongs to its team. Staff see everything. Creating a
study needs the platform-wide 'researcher' profile role (granted by staff, not
self-assignable — see users.serializers.PRIVILEGED_ROLE_SLUGS).
"""

from rest_framework import permissions

from apps.users.permissions import get_role_slug

from .models import StudyMember

# Roles that may read and export participant data.
DATA_ROLES = (StudyMember.ROLE_LEAD, StudyMember.ROLE_RESEARCHER)
ALL_ROLES = (StudyMember.ROLE_LEAD, StudyMember.ROLE_RESEARCHER, StudyMember.ROLE_ASSISTANT)


def is_researcher(user):
    return bool(user and user.is_authenticated and (user.is_staff or get_role_slug(user) == 'researcher'))


def study_role(user, study):
    """The user's StudyMember role in `study` ('lead' for staff), or None."""
    if not user or not user.is_authenticated:
        return None
    if user.is_staff:
        return StudyMember.ROLE_LEAD
    member = StudyMember.objects.filter(study=study, user=user).only('role').first()
    return member.role if member else None


def has_study_role(user, study, roles=ALL_ROLES):
    return study_role(user, study) in roles


class IsResearcher(permissions.BasePermission):
    def has_permission(self, request, view):
        return is_researcher(request.user)
