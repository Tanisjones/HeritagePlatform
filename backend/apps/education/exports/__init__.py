"""Lesson-plan export formats (V3 Fase 4): Moodle XML, GIFT, QTI 3.0 and
IMS Common Cartridge 1.3. The PDFs live in ``apps.education.pdf`` and the
hp-player packages (SCORM / cmi5) in ``apps.education.player``.

Every builder here takes the plan's question groups and attribution from
:mod:`.common`, so all formats agree on the quiz and on the credits.
"""

from .common import ordered_activities, plan_attribution, plan_questions


def export_context(plan, *, platform_base_url=''):
    """(activities, question groups, attribution) for one plan — one query pass."""
    activities = ordered_activities(plan)
    groups = plan_questions(plan, activities)
    attribution = plan_attribution(plan, platform_base_url=platform_base_url,
                                   activities=activities, groups=groups)
    return activities, groups, attribution


__all__ = ['export_context', 'plan_attribution', 'plan_questions']
