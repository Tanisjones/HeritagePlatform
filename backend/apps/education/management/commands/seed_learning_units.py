"""``seed_learning_units <slug>`` — alias of ``seed_education <slug>``.

The V3 plan calls the shared, published lesson plans of a city its "learning
units"; this name keeps that vocabulary at the CLI. Same dataset
(data/education/<slug>.py), same idempotent behaviour, same options.
"""

from apps.education.management.commands.seed_education import Command as SeedEducationCommand


class Command(SeedEducationCommand):
    help = (
        "Alias of seed_education: seed a city's learning units (published lesson "
        "plans with activities, field tasks and quizzes) plus its library "
        "resources from data/education/<slug>.py (idempotent). Run seed_city <slug> first."
    )
