"""Seed shared educational content (EducationalResource + LessonPlan) for a city.

Idempotent, mirroring ``seed_curriculum`` / ``seed_city``: datasets live in
``data/education/<slug>.py`` (RESOURCES + LESSON_PLANS) so authoring content for
a city is a pure data task. Records are keyed by (title, city) via
``update_or_create`` — safe to re-run. Content that references heritage items,
routes or curriculum standards resolves those by their natural keys at seed
time and warns (never crashes) on a miss, so it degrades gracefully if a city's
heritage hasn't been seeded yet.

    python manage.py seed_education riobamba
    python manage.py seed_education tarragona

Requires the city to exist (run ``seed_city <slug>`` first). Rich-text fields
are sanitized on write with the same allowlist the API serializer uses, so
seeded HTML is identical to user-authored HTML.

Lesson plans are complete learning units: each activity may carry a ``kind``
(content / quiz / field_task / discussion), bind a heritage item
(``heritage_item_title``), a route (``route_title``, or ``bind_route`` for the
plan's route) and a library resource (``resource_title``), and own quiz
``questions``. Activities are upserted by (plan, order) and questions by
(activity, order), so a re-run updates them in place — ids stay stable and
learner answers recorded against them survive. Questions are validated with
the same rules as the API (``ActivityQuestionSerializer``); an invalid
question is a dataset bug and aborts the run.
"""

from importlib import import_module

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.text import slugify

from apps.cities.models import City
from apps.education.models import (
    ActivityQuestion,
    CurriculumStandard,
    EducationalResource,
    LessonActivity,
    LessonPlan,
    ResourceCategory,
    ResourceType,
)
from apps.education.sanitize import sanitize_html
from apps.education.serializers import ActivityQuestionSerializer
from apps.heritage.licensing import LICENSE_CC_BY
from apps.heritage.models import HeritageItem
from apps.routes.models import HeritageRoute

# Canonical resource types/categories created on demand (the tables ship empty).
_RESOURCE_TYPES = [
    ("Artículo", "articulo"),
    ("Guía didáctica", "guia-didactica"),
    ("Ficha de actividad", "ficha-actividad"),
    ("Galería comentada", "galeria-comentada"),
]
_RESOURCE_CATEGORIES = [
    ("Historia", "historia"),
    ("Arte y Arquitectura", "arte-arquitectura"),
    ("Gastronomía", "gastronomia"),
    ("Tradiciones", "tradiciones"),
    ("Patrimonio", "patrimonio"),
]


class Command(BaseCommand):
    help = (
        "Seed shared educational content (resources + lesson plans) for a city "
        "from data/education/<slug>.py (idempotent). Run seed_city <slug> first."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "slug",
            help="Education data module under data/education/ (dashes -> underscores).",
        )
        parser.add_argument(
            "--author-email",
            default=None,
            help="Email of the author user (default: the seeded curator, else the first superuser).",
        )

    def handle(self, *args, **options):
        module_name = options["slug"].replace("-", "_")
        try:
            module = import_module(f"data.education.{module_name}")
        except ImportError as exc:
            raise CommandError(
                f"No education data module 'data/education/{module_name}.py' ({exc})."
            )

        city_slug = getattr(module, "CITY_SLUG", options["slug"])
        try:
            city = City.objects.get(slug=city_slug)
        except City.DoesNotExist:
            raise CommandError(
                f"City '{city_slug}' does not exist. Run `seed_city {city_slug}` first."
            )

        author = self._resolve_author(options["author_email"])

        types = {slug: self._get_type(name, slug) for name, slug in _RESOURCE_TYPES}
        cats = {slug: self._get_category(name, slug) for name, slug in _RESOURCE_CATEGORIES}

        with transaction.atomic():
            n_res = self._seed_resources(module, city, author, types, cats)
            n_plans, n_acts, n_qs = self._seed_lesson_plans(module, city, author)

        self.stdout.write(self.style.SUCCESS(
            f"Education content for '{city.slug}': {n_res} resources, "
            f"{n_plans} lesson plans ({n_acts} activities, {n_qs} quiz questions)."
        ))

    # --- helpers ------------------------------------------------------------

    def _resolve_author(self, email):
        from django.contrib.auth import get_user_model
        User = get_user_model()
        if email:
            user = User.objects.filter(email=email).first()
            if not user:
                raise CommandError(f"No user with email '{email}'.")
            return user
        # Prefer the seeded test curator, else any superuser.
        return (
            User.objects.filter(email="b@b.com").first()
            or User.objects.filter(is_superuser=True).order_by("id").first()
        )

    def _get_type(self, name, slug):
        obj, _ = ResourceType.objects.get_or_create(slug=slug, defaults={"name": name})
        return obj

    def _get_category(self, name, slug):
        obj, _ = ResourceCategory.objects.get_or_create(slug=slug, defaults={"name": name})
        return obj

    def _resolve_items(self, city, titles):
        """Resolve heritage items by title within the city; warn on misses."""
        found = []
        for t in titles:
            item = HeritageItem.objects.filter(city=city, title=t).first()
            if item:
                found.append(item)
            else:
                self.stdout.write(self.style.WARNING(
                    f"  · heritage item not found (skipped link): {t!r}"
                ))
        return found

    def _seed_resources(self, module, city, author, types, cats):
        count = 0
        for r in getattr(module, "RESOURCES", []):
            defaults = {
                "description": r["description"],
                "content": sanitize_html(r["content"]),
                "author": author,
                "resource_type": types.get(r.get("type", "articulo")),
                "category": cats.get(r.get("category", "patrimonio")),
            }
            obj, _ = EducationalResource.objects.update_or_create(
                title=r["title"], city=city, defaults=defaults,
            )
            items = self._resolve_items(city, r.get("related_items", []))
            obj.related_heritage_items.set(items)
            count += 1
            self.stdout.write(f"  resource: {obj.title}")
        return count

    def _warn(self, msg):
        self.stdout.write(self.style.WARNING(f"  · {msg}"))

    def _resolve_route(self, city, title):
        route = HeritageRoute.objects.filter(city=city, title=title).first()
        if not route:
            self._warn(f"route not found (skipped link): {title!r}")
        return route

    def _seed_lesson_plans(self, module, city, author):
        n_plans = n_acts = n_qs = 0
        activity_types = {k for k, _ in LessonActivity.ACTIVITY_TYPE_CHOICES}
        kinds = {k for k, _ in LessonActivity.KIND_CHOICES}
        for p in getattr(module, "LESSON_PLANS", []):
            route = self._resolve_route(city, p["route_title"]) if p.get("route_title") else None
            defaults = {
                "summary": p.get("summary", ""),
                "objectives": p.get("objectives", []),
                "subject": p.get("subject", ""),
                "grade_level": p.get("grade_level", ""),
                "audience": p.get("audience", "teacher"),
                "curriculum_alignment": p.get("curriculum_alignment", ""),
                "pedagogical_approach": p.get("pedagogical_approach", ""),
                "estimated_total_minutes": p.get("estimated_total_minutes"),
                "license": p.get("license", LICENSE_CC_BY),
                "status": p.get("status", LessonPlan.STATUS_PUBLISHED),
                "visibility": p.get("visibility", LessonPlan.VISIBILITY_PUBLIC),
                "author": author,
                "related_route": route,
            }
            plan, _ = LessonPlan.objects.update_or_create(
                title=p["title"], city=city, defaults=defaults,
            )

            # Curriculum standards (by code; country-scoped to the city).
            codes = p.get("standard_codes", [])
            stds = CurriculumStandard.objects.filter(country=city.country, code__in=codes)
            missing = set(codes) - set(stds.values_list("code", flat=True))
            for m in sorted(missing):
                self._warn(f"standard not found (skipped link): {m}")
            plan.standards.set(stds)

            # Activities: upserted by position so ids (and learner answers on
            # their questions) survive a re-run; surplus positions are dropped.
            activities = p.get("activities", [])
            for order, a in enumerate(activities, start=1):
                activity_type = a.get("activity_type", "explore")
                kind = a.get("kind", LessonActivity.KIND_CONTENT)
                if activity_type not in activity_types or kind not in kinds:
                    raise CommandError(
                        f"{plan.title!r} activity {order}: invalid activity_type "
                        f"{activity_type!r} or kind {kind!r}."
                    )
                item = None
                if a.get("heritage_item_title"):
                    item = HeritageItem.objects.filter(
                        city=city, title=a["heritage_item_title"]
                    ).first()
                    if not item:
                        self._warn(f"activity item not found (unlinked): {a['heritage_item_title']!r}")
                act_route = None
                if a.get("route_title"):
                    act_route = self._resolve_route(city, a["route_title"])
                elif a.get("bind_route"):
                    act_route = route
                resource = None
                if a.get("resource_title"):
                    resource = EducationalResource.objects.filter(
                        city=city, title=a["resource_title"]
                    ).first()
                    if not resource:
                        self._warn(f"resource not found (unlinked): {a['resource_title']!r}")
                activity, _ = LessonActivity.objects.update_or_create(
                    lesson=plan,
                    order=order,
                    defaults={
                        "title": a["title"],
                        "activity_type": activity_type,
                        "kind": kind,
                        "instructions": sanitize_html(a.get("instructions", "")),
                        "duration_minutes": a.get("duration_minutes"),
                        "materials": a.get("materials", ""),
                        "heritage_item": item,
                        "route": act_route,
                        "educational_resource": resource,
                    },
                )
                n_qs += self._seed_questions(plan, activity, a.get("questions", []))
                n_acts += 1
            plan.activities.filter(order__gt=len(activities)).delete()
            n_plans += 1
            self.stdout.write(
                f"  lesson plan: {plan.title} ({len(activities)} activities, "
                f"{plan.status})"
            )
        return n_plans, n_acts, n_qs

    def _seed_questions(self, plan, activity, questions):
        """Upsert an activity's quiz by (activity, order), validated with the
        API's own rules so seeded quizzes grade exactly like authored ones."""
        for order, q in enumerate(questions, start=1):
            data = {
                "order": order,
                "question_type": q.get("question_type", "single_choice"),
                "prompt": q["prompt"],
                "choices": q.get("choices", []),
                "correct_response": q.get("correct_response", ""),
                "feedback": q.get("feedback", ""),
                "points": q.get("points", 1),
            }
            serializer = ActivityQuestionSerializer(data=data)
            if not serializer.is_valid():
                raise CommandError(
                    f"{plan.title!r} / {activity.title!r} question {order}: {serializer.errors}"
                )
            fields = dict(serializer.validated_data)
            fields.pop("order", None)
            ActivityQuestion.objects.update_or_create(
                activity=activity, order=order, defaults=fields,
            )
        activity.questions.filter(order__gt=len(questions)).delete()
        return len(questions)
