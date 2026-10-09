"""V3 Fase 4 · B8 — "contenido real": the per-city learning units.

Two layers:
  * static checks on data/education/<slug>.py (no DB): every unit is complete
    (arc, field task, quiz) and only binds items/routes/resources that exist in
    the city's own datasets — the seeder resolves by title, so a typo would
    silently produce an unbound activity;
  * an end-to-end seed (seed_city + seed_curriculum + seed_education) asserting
    five published units with quizzes per city, and idempotency.
"""

import contextlib
import io
import shutil
import tempfile
from importlib import import_module

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from apps.education.models import (
    ActivityQuestion,
    LessonActivity,
    LessonPlan,
    PEDAGOGICAL_APPROACH_CHOICES,
)
from apps.education.serializers import ActivityQuestionSerializer
from data.curriculum import ec_mineduc

CITY_SLUGS = ["riobamba", "tarragona"]
UNITS_PER_CITY = 5

ACTIVITY_TYPES = {k for k, _ in LessonActivity.ACTIVITY_TYPE_CHOICES}
KINDS = {k for k, _ in LessonActivity.KIND_CHOICES}
QUESTION_TYPES = {k for k, _ in ActivityQuestion.QUESTION_TYPE_CHOICES}
APPROACHES = {k for k, _ in PEDAGOGICAL_APPROACH_CHOICES}


def _datasets(slug):
    return import_module(f"data.education.{slug}"), import_module(f"data.cities.{slug}")


class LearningUnitDatasetTest(SimpleTestCase):
    """Static validation of the authored units (fast, no DB)."""

    def test_each_city_has_five_complete_units(self):
        for slug in CITY_SLUGS:
            edu, _ = _datasets(slug)
            plans = edu.LESSON_PLANS
            with self.subTest(city=slug):
                self.assertEqual(len(plans), UNITS_PER_CITY)
                self.assertEqual(len({p["title"] for p in plans}), UNITS_PER_CITY)

    def test_unit_metadata(self):
        for slug in CITY_SLUGS:
            edu, _ = _datasets(slug)
            for p in edu.LESSON_PLANS:
                with self.subTest(city=slug, plan=p["title"]):
                    self.assertLessEqual(len(p["title"]), 200)
                    self.assertTrue(p["summary"])
                    self.assertTrue(p["subject"])
                    self.assertTrue(p["grade_level"])
                    self.assertLessEqual(len(p["grade_level"]), 120)
                    self.assertLessEqual(len(p.get("curriculum_alignment", "")), 300)
                    self.assertTrue(3 <= len(p["objectives"]) <= 5)
                    self.assertIn(p["pedagogical_approach"], APPROACHES)
                    self.assertEqual(p["license"], "CC-BY-4.0")
                    self.assertEqual(p["status"], "published")
                    self.assertEqual(p["visibility"], "public")
                    # Adults-only platform: no school-grade framing.
                    self.assertRegex(p["grade_level"], r"Universidad|adultas")
                    total = sum(a.get("duration_minutes") or 0 for a in p["activities"])
                    self.assertEqual(total, p["estimated_total_minutes"])

    def test_activity_arc_field_task_and_quiz(self):
        for slug in CITY_SLUGS:
            edu, _ = _datasets(slug)
            for p in edu.LESSON_PLANS:
                acts = p["activities"]
                with self.subTest(city=slug, plan=p["title"]):
                    self.assertTrue(4 <= len(acts) <= 6)
                    for a in acts:
                        self.assertIn(a["activity_type"], ACTIVITY_TYPES)
                        self.assertIn(a.get("kind", "content"), KINDS)
                        self.assertNotIn("campaign", a)
                        self.assertLessEqual(len(a["title"]), 200)
                        if a.get("questions"):
                            self.assertEqual(a["kind"], "quiz")
                    types = [a["activity_type"] for a in acts]
                    self.assertEqual(types[0], "hook")
                    self.assertEqual(types[-1], "reflect")
                    self.assertIn("assess", types)

                    field = [a for a in acts if a.get("kind") == "field_task"]
                    self.assertGreaterEqual(len(field), 1)
                    for a in field:
                        bound = (
                            a.get("heritage_item_title") or a.get("route_title")
                            or (a.get("bind_route") and p.get("route_title"))
                        )
                        self.assertTrue(bound, f"field task {a['title']!r} binds no item/route")
                        self.assertIn("seguridad", a["instructions"].lower())
                        self.assertTrue(a["materials"], "a field task says what to bring")

                    quizzes = [a for a in acts if a.get("kind") == "quiz"]
                    self.assertEqual(len(quizzes), 1)
                    self.assertEqual(quizzes[0]["activity_type"], "assess")

    def test_questions_are_valid(self):
        for slug in CITY_SLUGS:
            edu, _ = _datasets(slug)
            for p in edu.LESSON_PLANS:
                quiz = next(a for a in p["activities"] if a.get("kind") == "quiz")
                qs = quiz["questions"]
                with self.subTest(city=slug, plan=p["title"]):
                    self.assertTrue(4 <= len(qs) <= 6)
                    self.assertGreaterEqual(len({q["question_type"] for q in qs}), 3)
                    for q in qs:
                        qtype = q["question_type"]
                        self.assertIn(qtype, QUESTION_TYPES)
                        self.assertTrue(q["prompt"].strip())
                        self.assertTrue(q["feedback"].strip())
                        self.assertEqual(q["points"], 1)
                        choices = q.get("choices", [])
                        if qtype in ("single_choice", "multiple_choice"):
                            ids = [c["id"] for c in choices]
                            self.assertEqual(len(ids), len(set(ids)), "choice ids unique")
                            self.assertGreaterEqual(len(choices), 2)
                            n_correct = sum(1 for c in choices if c.get("correct"))
                            if qtype == "single_choice":
                                self.assertEqual(n_correct, 1, q["prompt"])
                            else:
                                self.assertGreaterEqual(n_correct, 1, q["prompt"])
                                self.assertLess(n_correct, len(choices), q["prompt"])
                        else:
                            self.assertEqual(choices, [])
                        if qtype == "true_false":
                            self.assertIn(q["correct_response"], ("true", "false"))
                        if qtype == "short_answer":
                            self.assertTrue(q["correct_response"].strip())
                        # Same rules the API applies to authored questions.
                        ser = ActivityQuestionSerializer(data={**q, "order": 1})
                        self.assertTrue(ser.is_valid(), ser.errors)

    def test_bindings_exist_in_city_datasets(self):
        for slug in CITY_SLUGS:
            edu, city = _datasets(slug)
            items = {i["title"] for i in city.ITEMS}
            routes = {r["title"] for r in city.ROUTES}
            resources = {r["title"] for r in edu.RESOURCES}
            for r in edu.RESOURCES:
                for t in r.get("related_items", []):
                    self.assertIn(t, items, f"{slug} resource {r['title']!r}")
            for p in edu.LESSON_PLANS:
                with self.subTest(city=slug, plan=p["title"]):
                    if p.get("route_title"):
                        self.assertIn(p["route_title"], routes)
                    for a in p["activities"]:
                        if a.get("heritage_item_title"):
                            self.assertIn(a["heritage_item_title"], items)
                        if a.get("route_title"):
                            self.assertIn(a["route_title"], routes)
                        if a.get("bind_route"):
                            self.assertTrue(p.get("route_title"))
                        if a.get("resource_title"):
                            self.assertIn(a["resource_title"], resources)

    def test_riobamba_standards_exist_in_mineduc_catalog(self):
        edu, _ = _datasets("riobamba")
        catalog = {code for code, _subject, _desc in ec_mineduc.STANDARDS}
        for p in edu.LESSON_PLANS:
            with self.subTest(plan=p["title"]):
                self.assertTrue(p["standard_codes"])
                self.assertLessEqual(set(p["standard_codes"]), catalog)


class SeedLearningUnitsTest(TestCase):
    """End to end: seed both cities, then their learning units."""

    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.mkdtemp()
        cls._media_override = override_settings(MEDIA_ROOT=cls._media)
        cls._media_override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._media_override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        cls.output = {}
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink):
            call_command("seed_curriculum", stdout=sink)
            for slug in CITY_SLUGS:
                call_command("seed_city", slug, skip_media_downloads=True, stdout=sink)
        for slug in CITY_SLUGS:
            out = io.StringIO()
            call_command("seed_education", slug, dev_author=True, stdout=out)
            cls.output[slug] = out.getvalue()

    def _plans(self, slug):
        return LessonPlan.objects.filter(city__slug=slug)

    def test_five_published_units_with_field_task_and_quiz(self):
        for slug in CITY_SLUGS:
            edu, _ = _datasets(slug)
            plans = self._plans(slug)
            with self.subTest(city=slug):
                self.assertEqual(plans.count(), UNITS_PER_CITY)
                self.assertEqual(plans.filter(status="published", visibility="public").count(),
                                 UNITS_PER_CITY)
                self.assertEqual(plans.filter(license="CC-BY-4.0").count(), UNITS_PER_CITY)
            for plan in plans:
                with self.subTest(city=slug, plan=plan.title):
                    field = plan.activities.filter(kind="field_task")
                    self.assertGreaterEqual(field.count(), 1)
                    for a in field:
                        self.assertTrue(a.heritage_item_id or a.route_id)
                    quiz = plan.activities.get(kind="quiz")
                    self.assertEqual(quiz.activity_type, "assess")
                    self.assertGreaterEqual(quiz.questions.count(), 4)
                    for q in quiz.questions.all():
                        self.assertTrue(q.auto_gradable)

    def test_all_bindings_resolved(self):
        # Every title in the dataset resolved against the seeded city — no
        # "not found" warnings for items, routes or resources.
        for slug in CITY_SLUGS:
            out = self.output[slug]
            with self.subTest(city=slug):
                self.assertNotIn("item not found", out)
                self.assertNotIn("route not found", out)
                self.assertNotIn("resource not found", out)
            edu, _ = _datasets(slug)
            for p in edu.LESSON_PLANS:
                plan = self._plans(slug).get(title=p["title"])
                for order, a in enumerate(p["activities"], start=1):
                    act = plan.activities.get(order=order)
                    if a.get("heritage_item_title"):
                        self.assertEqual(act.heritage_item.title, a["heritage_item_title"])
                    if a.get("resource_title"):
                        self.assertEqual(act.educational_resource.title, a["resource_title"])
                    if a.get("bind_route"):
                        self.assertEqual(act.route.title, p["route_title"])

    def test_standards(self):
        # Riobamba binds MinEduc codes; Tarragona's LOMLOE codes are skipped
        # with a warning until a Spanish catalog is seeded — never a crash.
        edu, _ = _datasets("riobamba")
        for p in edu.LESSON_PLANS:
            plan = self._plans("riobamba").get(title=p["title"])
            self.assertEqual(
                set(plan.standards.values_list("code", flat=True)), set(p["standard_codes"])
            )
        self.assertNotIn("standard not found", self.output["riobamba"])
        self.assertIn("standard not found", self.output["tarragona"])

    def test_answer_key_grades(self):
        q = ActivityQuestion.objects.get(
            activity__lesson__city__slug="riobamba", correct_response="1797")
        self.assertEqual(q.grade("1797")[0], True)
        sc = ActivityQuestion.objects.filter(
            activity__lesson__city__slug="tarragona", question_type="single_choice").first()
        right = next(c["id"] for c in sc.choices if c.get("correct"))
        self.assertTrue(sc.grade(right)[0])

    def test_rerun_is_idempotent_and_keeps_ids(self):
        before = {
            slug: (
                self._plans(slug).count(),
                set(LessonActivity.objects.filter(lesson__city__slug=slug).values_list("id", flat=True)),
                set(ActivityQuestion.objects.filter(
                    activity__lesson__city__slug=slug).values_list("id", flat=True)),
            )
            for slug in CITY_SLUGS
        }
        for slug in CITY_SLUGS:
            # The alias command runs the very same seeder.
            call_command("seed_learning_units", slug, dev_author=True, stdout=io.StringIO())
        for slug in CITY_SLUGS:
            after = (
                self._plans(slug).count(),
                set(LessonActivity.objects.filter(lesson__city__slug=slug).values_list("id", flat=True)),
                set(ActivityQuestion.objects.filter(
                    activity__lesson__city__slug=slug).values_list("id", flat=True)),
            )
            with self.subTest(city=slug):
                self.assertEqual(after, before[slug])
