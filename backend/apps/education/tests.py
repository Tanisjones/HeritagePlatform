from django.test import TestCase
from django.test import override_settings
from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from rest_framework.test import APIClient
from rest_framework import status
from django.core.files.uploadedfile import SimpleUploadedFile

import io
import json
import shutil
import tempfile
import zipfile
from xml.etree import ElementTree as ET
from apps.heritage.models import HeritageItem, HeritageType, HeritageCategory, Parish
from apps.heritage.models import MediaFile
from apps.education.models import (
    LOMGeneral, LOMLifeCycle, LOMEducational, LOMRights, LOMClassification,
    LOMRelation, AssessmentQuestion, EducationalResource,
)
from apps.education.scorm import (
    build_ieee_lom_xml, build_scorm_2004_pif_zip, build_cmi5_zip,
    build_collection_scorm_zip,
)
from apps.education.qti import build_qti_21_zip
from apps.routes.models import HeritageRoute, RouteStop
from apps.cities.testing import make_city

User = get_user_model()

_LOM_NS = 'http://ltsc.ieee.org/xsd/LOM'

class EducationLOMTest(TestCase):
    def setUp(self):
        self.city = make_city()
        self.type = HeritageType.objects.create(name='Tangible', slug='tangible')
        self.category = HeritageCategory.objects.create(name='Architecture', slug='architecture')
        self.parish = Parish.objects.create(city=self.city, name='Parish')
        self.item = HeritageItem.objects.create(city=self.city, 
            title='Education Item', 
            description='Desc', 
            heritage_type=self.type, 
            heritage_category=self.category,
            parish=self.parish,
            location='POINT(0 0)'
        )

    def test_lom_general_creation(self):
        lom = LOMGeneral.objects.create(
            heritage_item=self.item,
            title='Learning Object',
            language='es',
            description='A learning object',
            keywords='test, education',
            aggregation_level=1
        )
        self.assertEqual(lom.title, 'Learning Object')
        self.assertEqual(lom.heritage_item, self.item)

    def test_lom_lifecycle_creation(self):
        lom = LOMGeneral.objects.create(heritage_item=self.item, title='LO')
        lifecycle = LOMLifeCycle.objects.create(
            lom_general=lom,
            version='1.0',
            status='final'
        )
        self.assertEqual(lifecycle.lom_general, lom)
        self.assertEqual(lifecycle.version, '1.0')

    def test_lom_educational_creation(self):
        lom = LOMGeneral.objects.create(heritage_item=self.item, title='LO')
        edu = LOMEducational.objects.create(
            lom_general=lom,
            learning_resource_type='narrative_text',
            difficulty='medium',
            context='school'
        )
        self.assertEqual(edu.learning_resource_type, 'narrative_text')

    def test_lom_rights_creation(self):
        lom = LOMGeneral.objects.create(heritage_item=self.item, title='LO')
        rights = LOMRights.objects.create(
            lom_general=lom,
            cost=False,
            copyright_and_other_restrictions=True
        )
        self.assertFalse(rights.cost)
        self.assertTrue(rights.copyright_and_other_restrictions)

    def test_lom_classification_creation(self):
        lom = LOMGeneral.objects.create(heritage_item=self.item, title='LO')
        classification = LOMClassification.objects.create(
            lom_general=lom,
            purpose='discipline',
            taxon_entry='History'
        )
        self.assertEqual(classification.purpose, 'discipline')

    def test_lom_relation_creation_target_item(self):
        lom = LOMGeneral.objects.create(heritage_item=self.item, title='LO')
        other = HeritageItem.objects.create(city=self.city, 
            title='Other Item',
            description='Other Desc',
            heritage_type=self.type,
            heritage_category=self.category,
            parish=self.parish,
            location='POINT(0 0)'
        )
        rel = LOMRelation.objects.create(
            lom_general=lom,
            kind='references',
            target_heritage_item=other,
        )
        self.assertEqual(rel.lom_general, lom)
        self.assertEqual(rel.target_heritage_item, other)


class EducationLOMAPITest(TestCase):
    def setUp(self):
        self.city = make_city()
        self.client = APIClient()
        self.user = User.objects.create_user(email='lom_api_user@example.com', password='password')

        self.type = HeritageType.objects.create(name='Tangible', slug='tangible')
        self.category = HeritageCategory.objects.create(name='Architecture', slug='architecture')
        self.parish = Parish.objects.create(city=self.city, name='Test Parish', canton='Riobamba')

        self.item = HeritageItem.objects.create(city=self.city, 
            title='Item With LOM',
            description='Desc',
            heritage_type=self.type,
            heritage_category=self.category,
            parish=self.parish,
            location='POINT(0 0)',
            status='published',
        )

        self.media_a = MediaFile.objects.create(
            file='a.jpg',
            file_type='image',
            uploaded_by=self.user,
        )
        self.media_b = MediaFile.objects.create(
            file='b.jpg',
            file_type='image',
            uploaded_by=self.user,
        )
        self.item.images.add(self.media_a)
        self.item.images.add(self.media_b)

        self.lom = LOMGeneral.objects.create(
            heritage_item=self.item,
            title='Learning Object',
            language='es',
            description='A learning object',
            keywords='test, education',
            aggregation_level=1,
        )

    def test_create_lom_relation_and_appears_in_heritage_detail(self):
        # LOM relations are part of the education authoring surface (V3 Fase 0
        # A1): a plain account can no longer write them — use an author.
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.user)

        payload = {
            'lom_general': str(self.lom.id),
            'kind': 'is_similar_to',
            'target_media_file': str(self.media_b.id),
            'description': 'Two images of the same element',
        }

        create_resp = self.client.post('/api/v1/lom-relations/', payload, format='json')
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)

        detail_resp = self.client.get(f'/api/v1/heritage-items/{self.item.id}/')
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)

        lom_metadata = detail_resp.data.get('lom_metadata')
        self.assertIsNotNone(lom_metadata)

        relations = lom_metadata.get('relations')
        self.assertIsInstance(relations, list)
        self.assertEqual(len(relations), 1)

        rel = relations[0]
        self.assertEqual(rel['kind'], 'is_similar_to')
        self.assertEqual(str(rel.get('target_media_file')), str(self.media_b.id))
        self.assertEqual(rel.get('target_heritage_item'), None)


class EducationSCORMExportAPITest(TestCase):
    def setUp(self):
        self.city = make_city()
        self.client = APIClient()
        self.user = User.objects.create_user(email='scorm_user@example.com', password='password')

        self.type = HeritageType.objects.create(name='Tangible', slug='tangible')
        self.category = HeritageCategory.objects.create(name='Architecture', slug='architecture')
        self.parish = Parish.objects.create(city=self.city, name='Test Parish', canton='Riobamba')

        self.item = HeritageItem.objects.create(city=self.city, 
            title='SCORM Item',
            description='SCORM export test',
            heritage_type=self.type,
            heritage_category=self.category,
            parish=self.parish,
            location='POINT(0 0)',
            status='published',
        )

        self.lom = LOMGeneral.objects.create(
            heritage_item=self.item,
            title='Learning Object',
            language='en',
            description='LOM description',
            keywords='alpha, beta',
            aggregation_level=1,
        )
        LOMEducational.objects.create(
            lom_general=self.lom,
            learning_resource_type='narrative_text',
            difficulty='medium',
            context='school',
        )
        LOMRights.objects.create(
            lom_general=self.lom,
            cost=False,
            copyright_and_other_restrictions=True,
            description='Attribution goes here',
        )
        LOMClassification.objects.create(
            lom_general=self.lom,
            purpose='discipline',
            taxon_entry='History',
        )
        LOMRelation.objects.create(
            lom_general=self.lom,
            kind='references',
            target_url='https://example.com',
            description='External reference',
        )

        self._media_root = tempfile.mkdtemp(prefix='hp-test-media-')
        self.addCleanup(lambda: shutil.rmtree(self._media_root, ignore_errors=True))

    def test_scorm_package_download_contains_required_files(self):
        with override_settings(MEDIA_ROOT=self._media_root):
            img = MediaFile.objects.create(
                file=SimpleUploadedFile('a.jpg', b'fake-jpg', content_type='image/jpeg'),
                file_type='image',
                uploaded_by=self.user,
            )
            aud = MediaFile.objects.create(
                file=SimpleUploadedFile('a.mp3', b'fake-mp3', content_type='audio/mpeg'),
                file_type='audio',
                uploaded_by=self.user,
            )
            vid = MediaFile.objects.create(
                file=SimpleUploadedFile('a.mp4', b'fake-mp4', content_type='video/mp4'),
                file_type='video',
                uploaded_by=self.user,
            )
            pdf = MediaFile.objects.create(
                file=SimpleUploadedFile('a.pdf', b'%PDF-1.4 fake', content_type='application/pdf'),
                file_type='document',
                uploaded_by=self.user,
            )
            txt = MediaFile.objects.create(
                file=SimpleUploadedFile('a.txt', b'hello', content_type='text/plain'),
                file_type='document',
                uploaded_by=self.user,
            )

            self.item.images.add(img)
            self.item.audio.add(aud)
            self.item.video.add(vid)
            self.item.documents.add(pdf)
            self.item.documents.add(txt)

            # SCORM download now requires authentication.
            self.client.force_authenticate(user=self.user)
            resp = self.client.get(f'/api/v1/education/scorm-packages/{self.item.id}/download/')
            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            self.assertEqual(resp['Content-Type'], 'application/zip')

            content = b''.join(resp.streaming_content)
            with zipfile.ZipFile(io.BytesIO(content), 'r') as zf:
                names = set(zf.namelist())
                self.assertIn('imsmanifest.xml', names)
                self.assertIn('index.html', names)
                self.assertIn('scorm.js', names)
                self.assertIn('metadata/lom.json', names)
                self.assertIn('metadata/lom.xml', names)

                # At least one asset per type is present.
                self.assertTrue(any(n.startswith('assets/image/') for n in names))
                self.assertTrue(any(n.startswith('assets/audio/') for n in names))
                self.assertTrue(any(n.startswith('assets/video/') for n in names))
                self.assertTrue(any(n.startswith('assets/document/') for n in names))

                # Manifest references the launch file.
                manifest_bytes = zf.read('imsmanifest.xml')
                root = ET.fromstring(manifest_bytes)
                # Namespace-agnostic search: ensure index.html exists as a file href in manifest.
                hrefs = [el.attrib.get('href') for el in root.iter() if el.tag.endswith('file')]
                self.assertIn('index.html', hrefs)

                # LOM JSON contains expected fields.
                lom_json = json.loads(zf.read('metadata/lom.json').decode('utf-8'))
                self.assertEqual(lom_json.get('title'), 'Learning Object')
                self.assertIn('educational', lom_json)
                self.assertIn('rights', lom_json)


class EducationIEEELOMXMLTest(TestCase):
    """Unit tests for the valid IEEE 1484.12.3 LOM XML builder (no DB needed)."""

    def _sample_lom(self):
        return {
            'id': 'abc-123',
            'title': 'Iglesia de la Concepción',
            'language': 'es',
            'description': 'Templo colonial de Riobamba',
            'keywords': 'iglesia, colonial, barroco',
            'coverage': 'Riobamba, Ecuador',
            'structure': 'atomic',
            'aggregation_level': 1,
            'lifecycle': {
                'version': '1.0',
                'status': 'final',
                'contributors': [{'role': 'author', 'entity': 'Juan Pérez', 'date': '2026-01-01'}],
            },
            'educational': {
                'interactivity_type': 'expositive',
                'learning_resource_type': 'narrative_text',
                'difficulty': 'medium',
                'context': 'school',
                'typical_learning_time': 'PT30M',
                'typical_age_range': '12-16',
                'description': 'Uso sugerido en aula',
                'learning_objectives': ['Identificar el estilo', 'Ubicar en el tiempo'],
                'prerequisites': 'Historia básica',
                'competencies': 'Análisis histórico',
                'pedagogical_approach': 'inquiry',
                'curriculum_alignment': 'EGB',
                'suggested_activities': 'Visita guiada',
            },
            'rights': {'cost': False, 'copyright_and_other_restrictions': True, 'description': 'CC BY'},
            'classifications': [{
                'purpose': 'discipline',
                'taxon_source': 'UNESCO',
                'taxon_id': '52',
                'taxon_entry': 'Arquitectura',
                'description': 'Clasificación',
                'keywords': 'arte',
            }],
        }

    def test_ieee_lom_xml_is_wellformed_and_namespaced(self):
        xml = build_ieee_lom_xml(self._sample_lom())
        root = ET.fromstring(xml.encode('utf-8'))
        # Root must be the namespaced <lom>.
        self.assertEqual(root.tag, f'{{{_LOM_NS}}}lom')
        # schemaLocation points at the loose schema.
        schema_loc = root.attrib.get('{http://www.w3.org/2001/XMLSchema-instance}schemaLocation', '')
        self.assertIn('lomLoose.xsd', schema_loc)
        # A title <string> element exists with the expected text.
        strings = [e for e in root.iter(f'{{{_LOM_NS}}}string')]
        self.assertTrue(any(e.text == 'Iglesia de la Concepción' for e in strings))

    def test_ieee_lom_vocab_uses_source_value_pairs(self):
        xml = build_ieee_lom_xml(self._sample_lom())
        root = ET.fromstring(xml.encode('utf-8'))
        # structure must be a <source>LOMv1.0</source><value>atomic</value> pair.
        structure = root.find(f'{{{_LOM_NS}}}general/{{{_LOM_NS}}}structure')
        self.assertIsNotNone(structure)
        source = structure.find(f'{{{_LOM_NS}}}source')
        value = structure.find(f'{{{_LOM_NS}}}value')
        self.assertEqual(source.text, 'LOMv1.0')
        self.assertEqual(value.text, 'atomic')

    def test_ieee_lom_learning_objectives_become_classification(self):
        xml = build_ieee_lom_xml(self._sample_lom())
        root = ET.fromstring(xml.encode('utf-8'))
        # There should be at least one classification whose purpose value is the
        # LOM-spelled "educational objective".
        purposes = [
            v.text
            for c in root.iter(f'{{{_LOM_NS}}}classification')
            for v in c.iter(f'{{{_LOM_NS}}}value')
        ]
        self.assertIn('educational objective', purposes)

    def test_ieee_lom_extension_block_present_and_namespaced(self):
        xml = build_ieee_lom_xml(self._sample_lom())
        root = ET.fromstring(xml.encode('utf-8'))
        # The non-standard pedagogical fields go in a namespaced extension block.
        ext_tags = [e.tag for e in root.iter() if 'lom-ext' in e.tag]
        self.assertTrue(ext_tags, 'Expected a namespaced Riobamba extension block')

    def test_ieee_lom_handles_empty_input(self):
        xml = build_ieee_lom_xml({})
        root = ET.fromstring(xml.encode('utf-8'))
        self.assertEqual(root.tag, f'{{{_LOM_NS}}}lom')


class EducationSCORM2004Test(TestCase):
    """Unit tests for the SCORM 2004 package builder (no DB needed)."""

    def test_scorm_2004_zip_has_2004_manifest_and_runtime(self):
        lom_data = {
            'id': 'x', 'title': 'LO', 'language': 'es', 'description': 'D',
            'educational': {'learning_resource_type': 'narrative_text'},
        }
        zip_file, filename = build_scorm_2004_pif_zip(
            title='SCORM 2004 Item', description='desc', lom_data=lom_data, media_files=[],
        )
        self.assertTrue(filename.endswith('-scorm2004.zip'))

        with zipfile.ZipFile(zip_file, 'r') as zf:
            names = set(zf.namelist())
            self.assertIn('imsmanifest.xml', names)
            self.assertIn('index.html', names)
            self.assertIn('scorm2004.js', names)
            self.assertIn('metadata/lom.xml', names)

            manifest = zf.read('imsmanifest.xml').decode('utf-8')
            self.assertIn('2004 4th Edition', manifest)
            # Manifest must be well-formed.
            ET.fromstring(manifest.encode('utf-8'))

            js = zf.read('scorm2004.js').decode('utf-8')
            self.assertIn('API_1484_11', js)

            # metadata/lom.xml must be the valid IEEE LOM.
            lom_root = ET.fromstring(zf.read('metadata/lom.xml'))
            self.assertEqual(lom_root.tag, f'{{{_LOM_NS}}}lom')


class EducationCMI5Test(TestCase):
    """Unit tests for the cmi5 (xAPI) package builder (no DB needed)."""

    def test_cmi5_zip_has_course_structure_and_runtime(self):
        lom_data = {'id': 'x', 'title': 'LO', 'language': 'es', 'description': 'D'}
        zip_file, filename = build_cmi5_zip(
            title='cmi5 Item', description='desc', lom_data=lom_data, media_files=[],
        )
        self.assertTrue(filename.endswith('-cmi5.zip'))

        with zipfile.ZipFile(zip_file, 'r') as zf:
            names = set(zf.namelist())
            self.assertIn('cmi5.xml', names)
            self.assertIn('cmi5.js', names)
            self.assertIn('index.html', names)

            course = zf.read('cmi5.xml').decode('utf-8')
            root = ET.fromstring(course.encode('utf-8'))
            self.assertTrue(root.tag.endswith('}courseStructure'))
            # There must be exactly one AU with moveOn="Completed".
            aus = [e for e in root.iter() if e.tag.endswith('}au')]
            self.assertEqual(len(aus), 1)
            self.assertEqual(aus[0].attrib.get('moveOn'), 'Completed')


class EducationQTITest(TestCase):
    """Unit tests for the QTI 2.1 export (accepts plain dicts — no DB needed)."""

    def _questions(self):
        return [
            {
                'question_type': 'single_choice',
                'prompt': '¿Capital de Ecuador?',
                'choices': [
                    {'id': 'a', 'text': 'Quito', 'correct': True},
                    {'id': 'b', 'text': 'Lima', 'correct': False},
                ],
                'feedback': 'Quito es la respuesta correcta',
            },
            {
                'question_type': 'multiple_choice',
                'prompt': '¿Cuáles son ciudades de Ecuador?',
                'choices': [
                    {'id': 'a', 'text': 'Riobamba', 'correct': True},
                    {'id': 'b', 'text': 'Guayaquil', 'correct': True},
                    {'id': 'c', 'text': 'Bogotá', 'correct': False},
                ],
            },
            {
                'question_type': 'short_answer',
                'prompt': '¿Nombre del volcán cercano?',
                'correct_response': 'Chimborazo',
            },
        ]

    def test_qti_zip_has_one_item_per_question_and_manifest(self):
        zip_file, filename = build_qti_21_zip(
            title='Quiz Riobamba', questions=self._questions(), identifier='lom-1',
        )
        self.assertTrue(filename.endswith('-qti21.zip'))

        with zipfile.ZipFile(zip_file, 'r') as zf:
            names = set(zf.namelist())
            self.assertIn('imsmanifest.xml', names)
            item_files = sorted(n for n in names if n.startswith('items/'))
            self.assertEqual(len(item_files), 3)

            qns = '{http://www.imsglobal.org/xsd/imsqti_v2p1}'
            for name in item_files:
                root = ET.fromstring(zf.read(name))
                self.assertEqual(root.tag, f'{qns}assessmentItem')

            # Manifest is well-formed with one resource per item.
            manifest_root = ET.fromstring(zf.read('imsmanifest.xml'))
            resources = [e for e in manifest_root.iter() if e.tag.endswith('}resource')]
            self.assertEqual(len(resources), 3)

    def test_qti_multiple_choice_is_multiple_cardinality(self):
        zip_file, _ = build_qti_21_zip(
            title='Quiz', questions=self._questions(), identifier='lom-1',
        )
        with zipfile.ZipFile(zip_file, 'r') as zf:
            root = ET.fromstring(zf.read('items/item_2.xml'))
            rd = [e for e in root.iter() if e.tag.endswith('}responseDeclaration')][0]
            self.assertEqual(rd.attrib.get('cardinality'), 'multiple')

    def test_qti_short_answer_uses_text_interaction(self):
        zip_file, _ = build_qti_21_zip(
            title='Quiz', questions=self._questions(), identifier='lom-1',
        )
        with zipfile.ZipFile(zip_file, 'r') as zf:
            root = ET.fromstring(zf.read('items/item_3.xml'))
            self.assertTrue(
                any(e.tag.endswith('}extendedTextInteraction') for e in root.iter())
            )

    def test_qti_unscorable_item_omits_responseprocessing(self):
        """short_answer with no expected answer must OMIT responseProcessing
        (there is no valid 'none' template to reference)."""
        from apps.education.qti import build_assessment_item_xml
        root = ET.fromstring(build_assessment_item_xml(
            {'question_type': 'short_answer', 'prompt': 'Explain'}, 'IT'))
        rp = [c for c in root if c.tag.endswith('}responseProcessing')]
        self.assertEqual(rp, [])
        # And no fabricated 'none' template appears in the XML.
        self.assertNotIn('rptemplates/none', ET.tostring(root, encoding='unicode'))

    def test_qti_feedback_is_scorer_rubric_not_always_shown_modal(self):
        """Feedback must render as a scorer/tutor rubricBlock (not an always-shown
        modalFeedback that spoils the answer before the learner responds)."""
        from apps.education.qti import build_assessment_item_xml
        root = ET.fromstring(build_assessment_item_xml(
            {'question_type': 'single_choice', 'prompt': 'Q', 'feedback': 'The answer is X',
             'choices': [{'id': 'a', 'text': 'A', 'correct': True}]}, 'IT'))
        self.assertFalse([e for e in root.iter() if e.tag.endswith('}modalFeedback')])
        rubrics = [e for e in root.iter() if e.tag.endswith('}rubricBlock')]
        self.assertTrue(rubrics)
        self.assertEqual(rubrics[0].get('view'), 'scorer tutor')

    def test_qti_empty_choice_item_is_not_autoscored(self):
        from apps.education.qti import build_assessment_item_xml
        root = ET.fromstring(build_assessment_item_xml(
            {'question_type': 'single_choice', 'prompt': 'Q', 'choices': []}, 'IT'))
        # A placeholder simpleChoice keeps it schema-valid...
        self.assertTrue([e for e in root.iter() if e.tag.endswith('}simpleChoice')])
        # ...but with no correct option it must not be auto-scored wrong.
        self.assertEqual([c for c in root if c.tag.endswith('}responseProcessing')], [])


class EducationCollectionBuilderTest(TestCase):
    """Unit test for the collection package builder (accepts plain dicts)."""

    def test_collection_zip_bundles_multiple_entries(self):
        entries = [
            {'heritage_item': None, 'lom_data': {'id': 'a', 'title': 'Alpha'}, 'media_files': []},
            {'heritage_item': None, 'lom_data': {'id': 'b', 'title': 'Beta'}, 'media_files': []},
        ]
        zip_file, filename = build_collection_scorm_zip(
            title='My Route', description='Route desc', entries=entries, package_format='scorm12',
        )
        with zipfile.ZipFile(zip_file, 'r') as zf:
            names = set(zf.namelist())
            self.assertIn('imsmanifest.xml', names)
            self.assertIn('index.html', names)
            self.assertIn('metadata/lom.xml', names)
            # Per-item metadata present for both entries.
            self.assertIn('metadata/Alpha/lom.xml', names)
            self.assertIn('metadata/Beta/lom.xml', names)

            # Manifest has one <item> per entry.
            manifest_root = ET.fromstring(zf.read('imsmanifest.xml'))
            items = [e for e in manifest_root.iter() if e.tag.endswith('}item')]
            self.assertEqual(len(items), 2)

            # Collection LOM declares structure "collection".
            lom_root = ET.fromstring(zf.read('metadata/lom.xml'))
            structure_values = [
                v.text for s in lom_root.iter(f'{{{_LOM_NS}}}structure')
                for v in s.iter(f'{{{_LOM_NS}}}value')
            ]
            self.assertIn('collection', structure_values)


class EducationAssessmentQuestionNestedWriteTest(TestCase):
    """Nested write of questions through LOMGeneralWriteSerializer (replace-all)."""

    def setUp(self):

        self.city = make_city()
        self.client = APIClient()
        # LOM/question authoring now requires teacher/curator/staff (answer-key gate).
        self.user = User.objects.create_user(email='q_user@example.com', password='password', is_staff=True)
        self.type = HeritageType.objects.create(name='Tangible', slug='tangible')
        self.category = HeritageCategory.objects.create(name='Architecture', slug='architecture')
        self.parish = Parish.objects.create(city=self.city, name='Test Parish', canton='Riobamba')
        self.item = HeritageItem.objects.create(city=self.city, 
            title='Quiz Item', description='Desc',
            heritage_type=self.type, heritage_category=self.category,
            parish=self.parish, location='POINT(0 0)', status='published',
        )
        self.lom = LOMGeneral.objects.create(
            heritage_item=self.item, title='LO', language='es', description='d',
        )

    def test_patch_replaces_question_set(self):
        self.client.force_authenticate(user=self.user)
        payload = {
            'questions': [
                {
                    'order': 1,
                    'question_type': 'single_choice',
                    'prompt': '¿Pregunta 1?',
                    'choices': [{'id': 'a', 'text': 'Sí', 'correct': True}],
                },
                {
                    'order': 2,
                    'question_type': 'short_answer',
                    'prompt': '¿Pregunta 2?',
                    'correct_response': 'respuesta',
                },
            ]
        }
        resp = self.client.patch(f'/api/v1/lom/{self.lom.id}/', payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.assertEqual(self.lom.questions.count(), 2)
        # Read shape exposes the questions.
        self.assertIn('questions', resp.data)
        self.assertEqual(len(resp.data['questions']), 2)

        # A second PATCH replaces (not appends) the set.
        resp2 = self.client.patch(
            f'/api/v1/lom/{self.lom.id}/',
            {'questions': [{'order': 1, 'question_type': 'true_false', 'prompt': '¿Única?', 'correct_response': 'true'}]},
            format='json',
        )
        self.assertEqual(resp2.status_code, status.HTTP_200_OK, resp2.content)
        self.assertEqual(self.lom.questions.count(), 1)

    def test_plain_authenticated_user_cannot_write_answer_key(self):
        """Security regression: a non-teacher/non-curator must NOT be able to
        create/overwrite the quiz answer key (IsTeacherOrCuratorOrReadOnly)."""
        tourist = User.objects.create_user(email='tourist_q@example.com', password='pw')
        self.client.force_authenticate(user=tourist)
        resp = self.client.patch(
            f'/api/v1/lom/{self.lom.id}/',
            {'questions': [{'order': 1, 'question_type': 'true_false', 'prompt': '¿?', 'correct_response': 'true'}]},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN, resp.content)
        # Reads stay public though.
        self.assertEqual(self.client.get(f'/api/v1/lom/{self.lom.id}/').status_code, status.HTTP_200_OK)

    def test_export_qti_endpoint_returns_zip(self):
        self.client.force_authenticate(user=self.user)
        AssessmentQuestion.objects.create(
            lom_general=self.lom, order=1, question_type='single_choice',
            prompt='¿P?', choices=[{'id': 'a', 'text': 'A', 'correct': True}],
        )
        resp = self.client.get(f'/api/v1/lom-questions/export-qti/?lom_general={self.lom.id}')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp['Content-Type'], 'application/zip')
        content = b''.join(resp.streaming_content)
        with zipfile.ZipFile(io.BytesIO(content), 'r') as zf:
            self.assertIn('imsmanifest.xml', set(zf.namelist()))


class EducationRoutePackageAPITest(TestCase):
    """API test: route-package export returns a collection zip for an auth user."""

    def setUp(self):

        self.city = make_city()
        self.client = APIClient()
        self.user = User.objects.create_user(email='route_pkg@example.com', password='password')
        self.type = HeritageType.objects.create(name='Tangible', slug='tangible')
        self.category = HeritageCategory.objects.create(name='Architecture', slug='architecture')
        self.parish = Parish.objects.create(city=self.city, name='Test Parish', canton='Riobamba')

        self.item_a = HeritageItem.objects.create(city=self.city, 
            title='Stop A', description='A', heritage_type=self.type,
            heritage_category=self.category, parish=self.parish,
            location='POINT(0 0)', status='published',
        )
        self.item_b = HeritageItem.objects.create(city=self.city, 
            title='Stop B', description='B', heritage_type=self.type,
            heritage_category=self.category, parish=self.parish,
            location='POINT(0 0)', status='published',
        )
        LOMGeneral.objects.create(heritage_item=self.item_a, title='LO A', language='es', description='da')
        LOMGeneral.objects.create(heritage_item=self.item_b, title='LO B', language='es', description='db')

        self.route = HeritageRoute.objects.create(city=self.city, 
            title='Ruta Colonial', description='Recorrido por el centro', creator=self.user,
            status='published',
        )
        RouteStop.objects.create(route=self.route, heritage_item=self.item_a, order=1)
        RouteStop.objects.create(route=self.route, heritage_item=self.item_b, order=2)

    def test_route_package_download_returns_collection_zip(self):
        self.client.force_authenticate(user=self.user)
        resp = self.client.get(f'/api/v1/education/route-packages/{self.route.id}/download/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp['Content-Type'], 'application/zip')

        content = b''.join(resp.streaming_content)
        with zipfile.ZipFile(io.BytesIO(content), 'r') as zf:
            names = set(zf.namelist())
            self.assertIn('imsmanifest.xml', names)
            self.assertIn('index.html', names)
            # One <item> per stop in the manifest organization.
            manifest_root = ET.fromstring(zf.read('imsmanifest.xml'))
            items = [e for e in manifest_root.iter() if e.tag.endswith('}item')]
            self.assertEqual(len(items), 2)

    def test_route_package_requires_authentication(self):
        resp = self.client.get(f'/api/v1/education/route-packages/{self.route.id}/download/')
        self.assertIn(resp.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    def test_route_package_scorm2004_format(self):
        self.client.force_authenticate(user=self.user)
        resp = self.client.get(
            f'/api/v1/education/route-packages/{self.route.id}/download/?variant=scorm2004'
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        content = b''.join(resp.streaming_content)
        with zipfile.ZipFile(io.BytesIO(content), 'r') as zf:
            manifest = zf.read('imsmanifest.xml').decode('utf-8')
            self.assertIn('2004 4th Edition', manifest)


class EducationCollectionPackageAPITest(TestCase):
    """API test: query-param collection export for arbitrary item ids."""

    def setUp(self):

        self.city = make_city()
        self.client = APIClient()
        self.user = User.objects.create_user(email='coll_pkg@example.com', password='password')
        self.type = HeritageType.objects.create(name='Tangible', slug='tangible')
        self.category = HeritageCategory.objects.create(name='Architecture', slug='architecture')
        self.parish = Parish.objects.create(city=self.city, name='Test Parish', canton='Riobamba')
        self.item_a = HeritageItem.objects.create(city=self.city, 
            title='Item A', description='A', heritage_type=self.type,
            heritage_category=self.category, parish=self.parish,
            location='POINT(0 0)', status='published',
        )
        self.item_b = HeritageItem.objects.create(city=self.city, 
            title='Item B', description='B', heritage_type=self.type,
            heritage_category=self.category, parish=self.parish,
            location='POINT(0 0)', status='published',
        )
        LOMGeneral.objects.create(heritage_item=self.item_a, title='LO A', language='es', description='da')

    def test_collection_download_with_ids(self):
        self.client.force_authenticate(user=self.user)
        ids = f'{self.item_a.id},{self.item_b.id}'
        resp = self.client.get(f'/api/v1/education/collection-packages/download/?ids={ids}')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp['Content-Type'], 'application/zip')
        content = b''.join(resp.streaming_content)
        with zipfile.ZipFile(io.BytesIO(content), 'r') as zf:
            self.assertIn('imsmanifest.xml', set(zf.namelist()))
            manifest_root = ET.fromstring(zf.read('imsmanifest.xml'))
            items = [e for e in manifest_root.iter() if e.tag.endswith('}item')]
            self.assertEqual(len(items), 2)

    def test_collection_download_requires_ids(self):
        self.client.force_authenticate(user=self.user)
        resp = self.client.get('/api/v1/education/collection-packages/download/')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_collection_download_rejects_oversized_selection(self):
        self.client.force_authenticate(user=self.user)
        too_many = ','.join(str(i) for i in range(51))
        resp = self.client.get(f'/api/v1/education/collection-packages/download/?ids={too_many}')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


class EducationReviewFixesTest(TestCase):
    """Regression tests for the F2 code-review fixes."""

    def setUp(self):

        self.city = make_city()
        self.client = APIClient()
        # LOM/question authoring now requires teacher/curator/staff (answer-key gate).
        self.user = User.objects.create_user(email='rev_user@example.com', password='password', is_staff=True)
        self.type = HeritageType.objects.create(name='Tangible', slug='tangible')
        self.category = HeritageCategory.objects.create(name='Architecture', slug='architecture')
        self.parish = Parish.objects.create(city=self.city, name='Test Parish', canton='Riobamba')
        self.item = HeritageItem.objects.create(city=self.city, 
            title='Rev Item', description='Desc',
            heritage_type=self.type, heritage_category=self.category,
            parish=self.parish, location='POINT(0 0)', status='published',
        )
        self.lom = LOMGeneral.objects.create(
            heritage_item=self.item, title='LO', language='es', description='d',
        )

    def test_anonymous_question_read_hides_answer_key(self):
        AssessmentQuestion.objects.create(
            lom_general=self.lom, order=1, question_type='single_choice',
            prompt='¿Cuál?', choices=[
                {'id': 'a', 'text': 'Sí', 'correct': True},
                {'id': 'b', 'text': 'No', 'correct': False},
            ],
            correct_response='a',
        )
        # Anonymous read: answer key must be stripped.
        resp = self.client.get(f'/api/v1/lom-questions/?lom_general={self.lom.id}')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        results = resp.data.get('results', resp.data)
        q = results[0]
        self.assertNotIn('correct_response', q)
        for choice in q['choices']:
            self.assertNotIn('correct', choice)
        # Authenticated read: full serializer includes the answer key.
        self.client.force_authenticate(user=self.user)
        resp2 = self.client.get(f'/api/v1/lom-questions/?lom_general={self.lom.id}')
        results2 = resp2.data.get('results', resp2.data)
        self.assertIn('correct_response', results2[0])

    def _nested_questions(self, data):
        """Pull questions[] out of an LOMGeneral-shaped payload."""
        return (data or {}).get('questions', [])

    def test_answer_key_hidden_on_nested_lom_read_paths(self):
        """The answer key must be stripped for anonymous callers on EVERY path
        that nests LOMGeneralSerializer, not just /lom-questions/."""
        AssessmentQuestion.objects.create(
            lom_general=self.lom, order=1, question_type='single_choice',
            prompt='¿Cuál?',
            choices=[{'id': 'a', 'text': 'Sí', 'correct': True},
                     {'id': 'b', 'text': 'No', 'correct': False}],
            correct_response='a',
        )

        def assert_stripped(questions, where):
            self.assertTrue(questions, f'no questions in {where}')
            q = questions[0]
            self.assertNotIn('correct_response', q, where)
            for choice in q.get('choices', []):
                self.assertNotIn('correct', choice, where)

        # /lom/{id}/ (retrieve)
        r = self.client.get(f'/api/v1/lom/{self.lom.id}/')
        assert_stripped(self._nested_questions(r.data), '/lom/{id}/')
        # /lom/by_heritage_item/
        r = self.client.get(f'/api/v1/lom/by_heritage_item/?heritage_item_id={self.item.id}')
        assert_stripped(self._nested_questions(r.data), '/lom/by_heritage_item/')
        # /heritage-items/{id}/ (detail, lom_metadata nested)
        r = self.client.get(f'/api/v1/heritage-items/{self.item.id}/')
        assert_stripped(self._nested_questions(r.data.get('lom_metadata')), '/heritage-items/{id}/')

        # Authenticated curator sees the answer key on the nested path.
        self.client.force_authenticate(user=self.user)
        r = self.client.get(f'/api/v1/lom/{self.lom.id}/')
        q = self._nested_questions(r.data)[0]
        self.assertIn('correct_response', q)

    def test_export_qti_requires_authentication(self):
        AssessmentQuestion.objects.create(
            lom_general=self.lom, order=1, question_type='true_false',
            prompt='¿V o F?', correct_response='true',
        )
        resp = self.client.get(f'/api/v1/lom-questions/export-qti/?lom_general={self.lom.id}')
        self.assertIn(resp.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    def test_question_update_preserves_uuid_by_id(self):
        q = AssessmentQuestion.objects.create(
            lom_general=self.lom, order=1, question_type='single_choice',
            prompt='Original', choices=[{'id': 'a', 'text': 'A', 'correct': True}],
        )
        original_id = q.id
        self.client.force_authenticate(user=self.user)
        # Sending the row's id matches it by identity → in-place update, same UUID.
        resp = self.client.patch(
            f'/api/v1/lom/{self.lom.id}/',
            {'questions': [{'id': str(original_id), 'order': 1, 'question_type': 'single_choice',
                            'prompt': 'Edited', 'choices': [{'id': 'a', 'text': 'A', 'correct': True}]}]},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.assertEqual(self.lom.questions.count(), 1)
        survivor = self.lom.questions.first()
        self.assertEqual(survivor.id, original_id)
        self.assertEqual(survivor.prompt, 'Edited')

    def test_question_reorder_keeps_content_with_its_uuid(self):
        """Reordering questions must keep each UUID attached to ITS content
        (the positional-matching bug swapped content between rows)."""
        q1 = AssessmentQuestion.objects.create(
            lom_general=self.lom, order=1, question_type='short_answer', prompt='First',
        )
        q2 = AssessmentQuestion.objects.create(
            lom_general=self.lom, order=2, question_type='short_answer', prompt='Second',
        )
        self.client.force_authenticate(user=self.user)
        # Send them reordered (q2 first) with ids; new orders swapped.
        resp = self.client.patch(
            f'/api/v1/lom/{self.lom.id}/',
            {'questions': [
                {'id': str(q2.id), 'order': 1, 'question_type': 'short_answer', 'prompt': 'Second'},
                {'id': str(q1.id), 'order': 2, 'question_type': 'short_answer', 'prompt': 'First'},
            ]},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        q1.refresh_from_db()
        q2.refresh_from_db()
        # Each UUID still holds its OWN prompt (no content swap), with updated order.
        self.assertEqual(q1.prompt, 'First')
        self.assertEqual(q1.order, 2)
        self.assertEqual(q2.prompt, 'Second')
        self.assertEqual(q2.order, 1)

    def test_question_dropped_from_payload_is_deleted(self):
        q1 = AssessmentQuestion.objects.create(
            lom_general=self.lom, order=1, question_type='short_answer', prompt='Keep',
        )
        q2 = AssessmentQuestion.objects.create(
            lom_general=self.lom, order=2, question_type='short_answer', prompt='Drop',
        )
        self.client.force_authenticate(user=self.user)
        resp = self.client.patch(
            f'/api/v1/lom/{self.lom.id}/',
            {'questions': [{'id': str(q1.id), 'order': 1, 'question_type': 'short_answer', 'prompt': 'Keep'}]},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.assertEqual(self.lom.questions.count(), 1)
        self.assertEqual(self.lom.questions.first().id, q1.id)
        self.assertFalse(AssessmentQuestion.objects.filter(id=q2.id).exists())

    def test_classification_update_preserves_untouched_rows(self):
        c = LOMClassification.objects.create(
            lom_general=self.lom, purpose='discipline',
            taxon_source='Local', taxon_entry='Arquitectura',
        )
        original_id = c.id
        self.client.force_authenticate(user=self.user)
        resp = self.client.patch(
            f'/api/v1/lom/{self.lom.id}/',
            {'classifications': [{'id': str(original_id), 'purpose': 'discipline',
                                  'taxon_source': 'Local', 'taxon_entry': 'Arquitectura colonial'}]},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.assertEqual(self.lom.classifications.count(), 1)
        survivor = self.lom.classifications.first()
        self.assertEqual(survivor.id, original_id)
        self.assertEqual(survivor.taxon_entry, 'Arquitectura colonial')

    def test_route_package_rejects_cmi5(self):
        route = HeritageRoute.objects.create(city=self.city, title='R', description='d', status='published')
        RouteStop.objects.create(route=route, heritage_item=self.item, order=1)
        self.client.force_authenticate(user=self.user)
        resp = self.client.get(f'/api/v1/education/route-packages/{route.id}/download/?variant=cmi5')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


class EducationContributionEducationalTest(TestCase):
    """The contribution wizard's educational payload flows into LOM, and invalid
    values surface as a 400 instead of being silently dropped."""

    def setUp(self):

        self.city = make_city()
        self.client = APIClient()
        self.user = User.objects.create_user(email='contrib@example.com', password='password')
        self.type = HeritageType.objects.create(name='Tangible', slug='tangible')
        self.category = HeritageCategory.objects.create(name='Architecture', slug='architecture')
        self.parish = Parish.objects.create(city=self.city, name='Test Parish', canton='Riobamba')

    def _base_payload(self):
        return {
            'title': 'Nuevo', 'description': 'Una descripción',
            'location': {'type': 'Point', 'coordinates': [-78.65, -1.67]},
            'address': '', 'parish': self.parish.id,
            'heritage_type': self.type.id, 'heritage_category': self.category.id,
            'historical_period': 'colonial',
        }

    def test_valid_educational_payload_is_stored(self):
        self.client.force_authenticate(user=self.user)
        payload = self._base_payload()
        payload['educational'] = {
            'difficulty': 'easy', 'context': 'school',
            'typical_learning_time': 'PT30M',
            'learning_objectives': ['Objetivo 1'],
        }
        resp = self.client.post('/api/v1/contributions/', payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        item = HeritageItem.objects.get(title='Nuevo')
        edu = item.lom_general.educational
        self.assertEqual(edu.difficulty, 'easy')
        self.assertEqual(edu.context, 'school')
        self.assertEqual(edu.typical_learning_time, 'PT30M')

    def test_invalid_educational_payload_returns_400(self):
        self.client.force_authenticate(user=self.user)
        payload = self._base_payload()
        payload['educational'] = {'typical_learning_time': '30 minutos'}  # not ISO-8601
        resp = self.client.post('/api/v1/contributions/', payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST, resp.content)


class EducationalResourceContentSanitizeTest(TestCase):
    """EducationalResource.content is rendered with v-html in the SPA, so the
    serializer must strip script/handler payloads on write (stored-XSS guard).

    Authoring is teacher/curator/staff-only (a plain tourist must not be able to
    create resources or spoof the author) — see the authz assertions below."""

    def setUp(self):

        self.city = make_city()
        self.client = APIClient()
        # IsTeacher allows staff; use staff as a stand-in teacher for the slice.
        self.teacher = User.objects.create_user(
            email='teacher@example.com', password='password', is_staff=True
        )
        self.tourist = User.objects.create_user(email='tourist@example.com', password='password')

    def test_sanitize_html_helper_strips_scripts_keeps_formatting(self):
        from apps.education.sanitize import sanitize_html
        dirty = (
            '<h2>Lesson</h2><p>Safe <strong>bold</strong> and '
            '<a href="https://x.test">link</a>.</p>'
            '<script>alert(1)</script>'
            '<img src="x" onerror="alert(2)">'
            '<a href="javascript:alert(3)">bad</a>'
        )
        clean = sanitize_html(dirty)
        # Legitimate rich formatting survives.
        self.assertIn('<h2>Lesson</h2>', clean)
        self.assertIn('<strong>bold</strong>', clean)
        self.assertIn('href="https://x.test"', clean)
        # Dangerous constructs are gone.
        self.assertNotIn('<script', clean)
        self.assertNotIn('alert(1)', clean)
        self.assertNotIn('onerror', clean)
        self.assertNotIn('javascript:', clean)

    def test_create_resource_sanitizes_content(self):
        self.client.force_authenticate(user=self.teacher)
        payload = {
            'title': 'Evil',
            'description': 'x',
            'content': '<p>ok</p><script>document.cookie</script>',
        }
        resp = self.client.post('/api/v1/educational-resources/', payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        res = EducationalResource.objects.get(id=resp.data['id'])
        self.assertIn('<p>ok</p>', res.content)
        self.assertNotIn('<script', res.content)
        self.assertNotIn('document.cookie', res.content)
        # Author is pinned to the creating user, never the payload.
        self.assertEqual(res.author_id, self.teacher.id)

    def test_tourist_cannot_create_resource(self):
        """Authoring is teacher/curator/staff-only (Vuln 2 fix)."""
        self.client.force_authenticate(user=self.tourist)
        resp = self.client.post(
            '/api/v1/educational-resources/',
            {'title': 'x', 'description': 'x', 'content': '<p>hi</p>'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN, resp.content)

    def test_author_cannot_be_spoofed_via_payload(self):
        """Even a legitimate teacher can't attribute a resource to another user."""
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.post(
            '/api/v1/educational-resources/',
            {'title': 'x', 'description': 'x', 'content': '<p>hi</p>',
             'author': str(self.tourist.id)},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        res = EducationalResource.objects.get(id=resp.data['id'])
        self.assertEqual(res.author_id, self.teacher.id)


class LessonPlanAPITest(TestCase):
    """Lesson-plan authoring (Pilar P): teacher-gated writes with nested-activity
    reconciliation, and visibility-filtered reads."""

    def setUp(self):

        self.city = make_city()
        from apps.education.models import LessonPlan
        self.LessonPlan = LessonPlan
        self.client = APIClient()
        # IsTeacher allows staff; use staff as a stand-in teacher for the slice.
        self.teacher = User.objects.create_user(
            email='teacher@example.com', password='pw', is_staff=True
        )
        self.other = User.objects.create_user(email='tourist@example.com', password='pw')

    def _payload(self):
        return {
            'title': 'Riobamba colonial',
            'summary': 'Un recorrido pedagógico',
            'objectives': ['Identificar la arquitectura colonial'],
            'subject': 'Historia',
            'grade_level': '8',
            'activities': [
                {'order': 0, 'title': 'Introducción', 'activity_type': 'hook',
                 'instructions': '<p>Observa <strong>la fachada</strong></p><script>alert(1)</script>'},
                {'order': 1, 'title': 'Exploración', 'activity_type': 'explore', 'duration_minutes': 20},
            ],
        }

    def test_non_teacher_cannot_create(self):
        self.client.force_authenticate(user=self.other)
        resp = self.client.post('/api/v1/lesson-plans/', self._payload(), format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN, resp.content)

    def test_teacher_creates_plan_with_activities_and_sanitizes(self):
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.post('/api/v1/lesson-plans/', self._payload(), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        self.assertEqual(len(resp.data['activities']), 2)
        plan = self.LessonPlan.objects.get(id=resp.data['id'])
        self.assertEqual(plan.author_id, self.teacher.id)
        # instructions HTML sanitized on write.
        hook = plan.activities.get(order=0)
        self.assertIn('<strong>la fachada</strong>', hook.instructions)
        self.assertNotIn('<script', hook.instructions)

    def test_nested_activity_reconcile_by_id_on_update(self):
        self.client.force_authenticate(user=self.teacher)
        created = self.client.post('/api/v1/lesson-plans/', self._payload(), format='json').data
        plan_id = created['id']
        first_activity_id = created['activities'][0]['id']

        # PATCH: keep+edit the first activity (by id), drop the second, add a third.
        patch = {
            'activities': [
                {'id': first_activity_id, 'order': 0, 'title': 'Introducción (editada)',
                 'activity_type': 'hook'},
                {'order': 1, 'title': 'Evaluación', 'activity_type': 'assess'},
            ]
        }
        resp = self.client.patch(f'/api/v1/lesson-plans/{plan_id}/', patch, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        plan = self.LessonPlan.objects.get(id=plan_id)
        self.assertEqual(plan.activities.count(), 2)
        # The kept activity preserved its UUID (reconciled by id, not recreated).
        kept = plan.activities.get(order=0)
        self.assertEqual(str(kept.id), str(first_activity_id))
        self.assertEqual(kept.title, 'Introducción (editada)')

    def test_visibility_hides_unpublished_from_anon(self):
        plan = self.LessonPlan.objects.create(city=self.city, 
            title='Borrador', author=self.teacher,
            status=self.LessonPlan.STATUS_DRAFT, visibility=self.LessonPlan.VISIBILITY_PRIVATE,
        )
        published = self.LessonPlan.objects.create(city=self.city, 
            title='Publicado', author=self.teacher,
            status=self.LessonPlan.STATUS_PUBLISHED, visibility=self.LessonPlan.VISIBILITY_PUBLIC,
        )
        # Anonymous sees only the published-public plan.
        resp = self.client.get('/api/v1/lesson-plans/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        ids = {row['id'] for row in (resp.data['results'] if 'results' in resp.data else resp.data)}
        self.assertIn(str(published.id), ids)
        self.assertNotIn(str(plan.id), ids)

    def test_duplicate_clones_plan_and_activities(self):
        self.client.force_authenticate(user=self.teacher)
        created = self.client.post('/api/v1/lesson-plans/', self._payload(), format='json').data
        resp = self.client.post(f"/api/v1/lesson-plans/{created['id']}/duplicate/")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        self.assertNotEqual(resp.data['id'], created['id'])
        self.assertEqual(len(resp.data['activities']), 2)
        self.assertEqual(resp.data['status'], self.LessonPlan.STATUS_DRAFT)


class LessonPlanExportStateTest(TestCase):
    """P.2b — LessonPlan SCORM export + state-machine actions."""

    def setUp(self):

        self.city = make_city()
        import io, zipfile  # noqa: F401
        from apps.education.models import LessonPlan, LessonActivity, LOMGeneral
        from apps.heritage.models import HeritageItem, HeritageType, HeritageCategory, Parish
        self.LessonPlan = LessonPlan
        self.client = APIClient()
        self.teacher = User.objects.create_user(email='t_pe@example.com', password='pw', is_staff=True)
        self.tourist = User.objects.create_user(email='tour_pe@example.com', password='pw')

        htype = HeritageType.objects.create(name='Tangible', slug='tangible-pe')
        hcat = HeritageCategory.objects.create(name='Arch', slug='arch-pe')
        parish = Parish.objects.create(city=self.city, name='Parish PE', canton='Riobamba')
        self.item = HeritageItem.objects.create(city=self.city, 
            title='Catedral', description='d', heritage_type=htype, heritage_category=hcat,
            parish=parish, location='POINT(0 0)', status='published',
        )
        LOMGeneral.objects.create(heritage_item=self.item, title='LO Cat', language='es', description='x')

        self.plan = LessonPlan.objects.create(city=self.city, 
            title='Plan Colonial', summary='s', author=self.teacher,
            status=LessonPlan.STATUS_DRAFT, visibility=LessonPlan.VISIBILITY_PRIVATE,
        )
        LessonActivity.objects.create(
            lesson=self.plan, order=0, title='Explorar', activity_type='explore',
            heritage_item=self.item,
        )
        # An activity with no linked item (should be skipped by the export).
        LessonActivity.objects.create(
            lesson=self.plan, order=1, title='Reflexionar', activity_type='reflect',
        )

    # ---- export ------------------------------------------------------------

    def test_export_scorm_returns_zip(self):
        import io, zipfile
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.get(f'/api/v1/lesson-plans/{self.plan.id}/export-scorm/')
        # NB: a FileResponse has no .content — don't pass it as the assert message.
        self.assertEqual(resp.status_code, 200)
        content = b''.join(resp.streaming_content)
        with zipfile.ZipFile(io.BytesIO(content), 'r') as zf:
            self.assertIn('imsmanifest.xml', zf.namelist())

    def test_export_scorm2004_variant(self):
        import io, zipfile
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.get(f'/api/v1/lesson-plans/{self.plan.id}/export-scorm/?variant=scorm2004')
        self.assertEqual(resp.status_code, 200)
        content = b''.join(resp.streaming_content)
        with zipfile.ZipFile(io.BytesIO(content), 'r') as zf:
            self.assertIn('2004 4th Edition', zf.read('imsmanifest.xml').decode('utf-8'))

    def test_export_rejects_bad_variant(self):
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.get(f'/api/v1/lesson-plans/{self.plan.id}/export-scorm/?variant=aicc')
        self.assertEqual(resp.status_code, 400)

    def test_export_empty_plan_400(self):
        from apps.education.models import LessonPlan
        empty = LessonPlan.objects.create(city=self.city, 
            title='Vacío', author=self.teacher,
            status=LessonPlan.STATUS_PUBLISHED, visibility=LessonPlan.VISIBILITY_PUBLIC,
        )
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.get(f'/api/v1/lesson-plans/{empty.id}/export-scorm/')
        self.assertEqual(resp.status_code, 400)

    def test_export_requires_auth(self):
        resp = self.client.get(f'/api/v1/lesson-plans/{self.plan.id}/export-scorm/')
        self.assertIn(resp.status_code, (401, 403))

    # ---- state machine -----------------------------------------------------

    def test_owner_can_submit(self):
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.post(f'/api/v1/lesson-plans/{self.plan.id}/submit/')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.status, self.LessonPlan.STATUS_REVIEW)

    def test_publish_requires_curator(self):
        # teacher (staff here) IS a curator-equivalent via is_staff; use a plain teacher role instead.
        from apps.users.models import UserRole, UserProfile
        role, _ = UserRole.objects.get_or_create(name='Teacher', slug='teacher')
        plain_teacher = User.objects.create_user(email='plain_t@example.com', password='pw')
        UserProfile.objects.create(user=plain_teacher, role=role)
        plan = self.LessonPlan.objects.create(city=self.city, 
            title='P2', author=plain_teacher, status=self.LessonPlan.STATUS_REVIEW,
        )
        from apps.education.models import LessonActivity
        LessonActivity.objects.create(lesson=plan, order=0, title='A', activity_type='hook')
        self.client.force_authenticate(user=plain_teacher)
        resp = self.client.post(f'/api/v1/lesson-plans/{plan.id}/publish/')
        self.assertEqual(resp.status_code, 403, resp.content)

    def test_curator_publish_requires_activities(self):
        from apps.education.models import LessonPlan
        empty = LessonPlan.objects.create(city=self.city, title='NoAct', author=self.teacher, status=LessonPlan.STATUS_REVIEW)
        self.client.force_authenticate(user=self.teacher)  # staff == curator-equivalent
        resp = self.client.post(f'/api/v1/lesson-plans/{empty.id}/publish/')
        self.assertEqual(resp.status_code, 400, resp.content)

    def test_curator_can_publish_with_activities(self):
        self.client.force_authenticate(user=self.teacher)  # staff
        resp = self.client.post(f'/api/v1/lesson-plans/{self.plan.id}/publish/')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.status, self.LessonPlan.STATUS_PUBLISHED)

    def test_non_owner_cannot_transition(self):
        self.client.force_authenticate(user=self.tourist)
        resp = self.client.post(f'/api/v1/lesson-plans/{self.plan.id}/submit/')
        # tourist is not a teacher → IsTeacher blocks at 403.
        self.assertEqual(resp.status_code, 403)

    def test_publish_makes_private_plan_public(self):
        # Security/UX fix: publishing a default-private plan must flip visibility so
        # the public /learn/plans/:id route can actually show it.
        self.assertEqual(self.plan.visibility, self.LessonPlan.VISIBILITY_PRIVATE)
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.post(f'/api/v1/lesson-plans/{self.plan.id}/publish/')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.visibility, self.LessonPlan.VISIBILITY_PUBLIC)

    def test_teacher_cannot_self_publish_via_patch_status(self):
        # Security fix: status is read-only on the write serializer, so a PATCH that
        # sets status='published' is ignored — publishing must go through publish().
        from apps.users.models import UserRole, UserProfile
        role, _ = UserRole.objects.get_or_create(name='Teacher', slug='teacher')
        plain_teacher = User.objects.create_user(email='pt_pub@example.com', password='pw')
        UserProfile.objects.create(user=plain_teacher, role=role)
        plan = self.LessonPlan.objects.create(city=self.city, title='mine', author=plain_teacher, status='draft')
        self.client.force_authenticate(user=plain_teacher)
        resp = self.client.patch(f'/api/v1/lesson-plans/{plan.id}/', {'status': 'published'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        plan.refresh_from_db()
        self.assertEqual(plan.status, 'draft')  # unchanged — status is read-only

    def test_illegal_transition_rejected(self):
        # published → review (via submit) is not a legal edge → 409.
        self.plan.status = self.LessonPlan.STATUS_PUBLISHED
        self.plan.save(update_fields=['status'])
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.post(f'/api/v1/lesson-plans/{self.plan.id}/submit/')
        self.assertEqual(resp.status_code, 409, resp.content)


class LessonPlanP6Test(TestCase):
    """P.6 — PDF export, curriculum standards catalog, rubric CRUD."""

    def setUp(self):

        self.city = make_city()
        from apps.education.models import LessonPlan, LessonActivity, CurriculumStandard
        self.LessonPlan = LessonPlan
        self.CurriculumStandard = CurriculumStandard
        self.client = APIClient()
        self.teacher = User.objects.create_user(email='p6_t@example.com', password='pw', is_staff=True)
        self.tourist = User.objects.create_user(email='p6_tour@example.com', password='pw')
        self.plan = LessonPlan.objects.create(city=self.city, 
            title='Plan P6', summary='s', author=self.teacher,
            status=LessonPlan.STATUS_PUBLISHED, visibility=LessonPlan.VISIBILITY_PUBLIC,
            objectives=['O1'],
        )
        LessonActivity.objects.create(lesson=self.plan, order=0, title='A', activity_type='hook',
                                      instructions='<p>hola</p>', duration_minutes=10)

    def test_standards_seeded_and_public(self):
        self.assertGreaterEqual(self.CurriculumStandard.objects.count(), 5)
        resp = self.client.get('/api/v1/curriculum-standards/')
        self.assertEqual(resp.status_code, 200)
        rows = resp.data['results'] if 'results' in resp.data else resp.data
        self.assertTrue(any(s['code'] == 'CS.4.1.1' for s in rows))

    def test_export_pdf_returns_pdf(self):
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.get(f'/api/v1/lesson-plans/{self.plan.id}/export-pdf/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'application/pdf')
        content = b''.join(resp.streaming_content)
        self.assertTrue(content.startswith(b'%PDF-'))

    def test_export_pdf_requires_auth(self):
        resp = self.client.get(f'/api/v1/lesson-plans/{self.plan.id}/export-pdf/')
        self.assertIn(resp.status_code, (401, 403))

    def test_plan_can_attach_standards(self):
        std = self.CurriculumStandard.objects.first()
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.patch(
            f'/api/v1/lesson-plans/{self.plan.id}/',
            {'standards': [str(std.id)]}, format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.plan.refresh_from_db()
        self.assertEqual(list(self.plan.standards.values_list('id', flat=True)), [std.id])
        # Read shape exposes nested standard detail.
        self.assertTrue(any(s['code'] == std.code for s in resp.data['standards_detail']))

    def test_rubric_crud_with_nested_criteria(self):
        self.client.force_authenticate(user=self.teacher)
        payload = {
            'lesson': str(self.plan.id),
            'title': 'Rúbrica 1',
            'criteria': [
                {'order': 0, 'label': 'Claridad', 'max_points': 4,
                 'levels': [{'level': 'Alto', 'points': 4, 'descriptor': 'x'}]},
                {'order': 1, 'label': 'Contenido', 'max_points': 4, 'levels': []},
            ],
        }
        resp = self.client.post('/api/v1/rubrics/', payload, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        rubric_id = resp.data['id']
        self.assertEqual(len(resp.data['criteria']), 2)
        # Reorder-by-id preserves criterion identity (no unique-order collision).
        first_id = resp.data['criteria'][0]['id']
        patch = {'criteria': [
            {'id': first_id, 'order': 1, 'label': 'Claridad', 'max_points': 4, 'levels': []},
        ]}
        resp2 = self.client.patch(f'/api/v1/rubrics/{rubric_id}/', patch, format='json')
        self.assertEqual(resp2.status_code, 200, resp2.content)
        self.assertEqual(len(resp2.data['criteria']), 1)

    def test_tourist_cannot_write_rubric(self):
        self.client.force_authenticate(user=self.tourist)
        resp = self.client.post('/api/v1/rubrics/', {'lesson': str(self.plan.id), 'title': 'x'}, format='json')
        self.assertEqual(resp.status_code, 403)


class RubricSecurityTest(TestCase):
    """P.6 code-review regressions: rubric ownership + visibility scoping."""

    def setUp(self):

        self.city = make_city()
        from apps.education.models import LessonPlan, Rubric
        from apps.users.models import UserRole, UserProfile
        self.LessonPlan = LessonPlan
        self.Rubric = Rubric
        self.client = APIClient()
        role, _ = UserRole.objects.get_or_create(name='Teacher', slug='teacher')
        self.teacher_a = User.objects.create_user(email='ra@example.com', password='pw')
        UserProfile.objects.create(user=self.teacher_a, role=role)
        self.teacher_b = User.objects.create_user(email='rb@example.com', password='pw')
        UserProfile.objects.create(user=self.teacher_b, role=role)
        # A's private draft plan.
        self.plan_a = LessonPlan.objects.create(city=self.city, 
            title='A private', author=self.teacher_a,
            status=LessonPlan.STATUS_DRAFT, visibility=LessonPlan.VISIBILITY_PRIVATE,
        )

    def test_teacher_cannot_write_rubric_on_another_plan(self):
        self.client.force_authenticate(user=self.teacher_b)
        resp = self.client.post(
            '/api/v1/rubrics/', {'lesson': str(self.plan_a.id), 'title': 'sneaky'}, format='json',
        )
        self.assertEqual(resp.status_code, 403, resp.content)
        self.assertEqual(self.Rubric.objects.count(), 0)

    def test_rubric_of_private_plan_not_listed_to_others(self):
        rubric = self.Rubric.objects.create(lesson=self.plan_a, title='secret')
        # Owner sees it.
        self.client.force_authenticate(user=self.teacher_a)
        resp = self.client.get(f'/api/v1/rubrics/?lesson={self.plan_a.id}')
        self.assertEqual(len(resp.data['results'] if 'results' in resp.data else resp.data), 1)
        # Another teacher does NOT.
        self.client.force_authenticate(user=self.teacher_b)
        resp2 = self.client.get(f'/api/v1/rubrics/?lesson={self.plan_a.id}')
        rows = resp2.data['results'] if 'results' in resp2.data else resp2.data
        self.assertEqual(len(rows), 0)
        # Anonymous does NOT.
        self.client.force_authenticate(user=None)
        resp3 = self.client.get(f'/api/v1/rubrics/?lesson={self.plan_a.id}')
        rows3 = resp3.data['results'] if 'results' in resp3.data else resp3.data
        self.assertEqual(len(rows3), 0)
        self.assertIsNotNone(rubric.id)

    def test_owner_can_create_rubric_on_own_plan(self):
        self.client.force_authenticate(user=self.teacher_a)
        resp = self.client.post(
            '/api/v1/rubrics/', {'lesson': str(self.plan_a.id), 'title': 'mine'}, format='json',
        )
        self.assertEqual(resp.status_code, 201, resp.content)

    def test_duplicate_criterion_order_rejected_400(self):
        self.client.force_authenticate(user=self.teacher_a)
        resp = self.client.post('/api/v1/rubrics/', {
            'lesson': str(self.plan_a.id), 'title': 'dup',
            'criteria': [
                {'order': 0, 'label': 'x', 'max_points': 4, 'levels': []},
                {'order': 0, 'label': 'y', 'max_points': 4, 'levels': []},
            ],
        }, format='json')
        self.assertEqual(resp.status_code, 400, resp.content)


class LessonPlanReviewFix2Test(TestCase):
    """Final-review regressions: duplicate carries standards+rubrics; publish makes
    an unlisted plan public; PDF filename uses the shared slug helper."""

    def setUp(self):

        self.city = make_city()
        from apps.education.models import LessonPlan, LessonActivity, Rubric, RubricCriterion, CurriculumStandard
        self.LessonPlan = LessonPlan
        self.client = APIClient()
        self.teacher = User.objects.create_user(email='rf2@example.com', password='pw', is_staff=True)
        self.plan = LessonPlan.objects.create(city=self.city, 
            title='Fuente', author=self.teacher, subject='CS', objectives=['O'],
        )
        LessonActivity.objects.create(lesson=self.plan, order=0, title='A', activity_type='hook')
        self.plan.standards.set(list(CurriculumStandard.objects.all()[:2]))
        r = Rubric.objects.create(lesson=self.plan, title='R1')
        RubricCriterion.objects.create(rubric=r, order=0, label='Crit', max_points=4, levels=[])

    def test_duplicate_carries_standards_and_rubrics(self):
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.post(f'/api/v1/lesson-plans/{self.plan.id}/duplicate/')
        self.assertEqual(resp.status_code, 201, resp.content)
        clone = self.LessonPlan.objects.get(id=resp.data['id'])
        self.assertEqual(clone.standards.count(), 2)
        self.assertEqual(clone.rubrics.count(), 1)
        self.assertEqual(clone.rubrics.first().criteria.count(), 1)
        # Deep copy — clone's rubric is a distinct row from the source's.
        self.assertNotEqual(clone.rubrics.first().id, self.plan.rubrics.first().id)

    def test_publish_makes_unlisted_plan_public(self):
        self.plan.visibility = self.LessonPlan.VISIBILITY_UNLISTED
        self.plan.status = self.LessonPlan.STATUS_REVIEW
        self.plan.save(update_fields=['visibility', 'status'])
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.post(f'/api/v1/lesson-plans/{self.plan.id}/publish/')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.visibility, self.LessonPlan.VISIBILITY_PUBLIC)
        # Now reachable anonymously.
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(f'/api/v1/lesson-plans/{self.plan.id}/').status_code, 200)


class LessonPlanTeachingFiltersTest(TestCase):
    """A.3/A.6 — teacher-dashboard and discovery filters on the plan list
    (?mine=, ?standard=<uuid|code prefix>)."""

    def setUp(self):
        from apps.education.models import LessonPlan, CurriculumStandard
        self.LessonPlan = LessonPlan
        self.CurriculumStandard = CurriculumStandard
        self.city = make_city()
        self.client = APIClient()
        # Two staff users (stand-in teachers) so both see everything on list —
        # isolating what ?mine= actually filters.
        self.t1 = User.objects.create_user(email='t1@example.com', password='pw', is_staff=True)
        self.t2 = User.objects.create_user(email='t2@example.com', password='pw', is_staff=True)
        self.mine_draft = LessonPlan.objects.create(
            city=self.city, title='Mío borrador', author=self.t1,
            status=LessonPlan.STATUS_DRAFT, visibility=LessonPlan.VISIBILITY_PRIVATE,
        )
        self.mine_pub = LessonPlan.objects.create(
            city=self.city, title='Mío publicado', author=self.t1,
            status=LessonPlan.STATUS_PUBLISHED, visibility=LessonPlan.VISIBILITY_PUBLIC,
        )
        self.other_pub = LessonPlan.objects.create(
            city=self.city, title='Ajeno publicado', author=self.t2,
            status=LessonPlan.STATUS_PUBLISHED, visibility=LessonPlan.VISIBILITY_PUBLIC,
        )

    def _ids(self, resp):
        rows = resp.data['results'] if 'results' in resp.data else resp.data
        return {row['id'] for row in rows}

    def test_mine_returns_only_own_plans(self):
        self.client.force_authenticate(user=self.t1)
        ids = self._ids(self.client.get('/api/v1/lesson-plans/?mine=1'))
        self.assertEqual(ids, {str(self.mine_draft.id), str(self.mine_pub.id)})
        # Without ?mine= the other teacher's published plan is present too.
        ids = self._ids(self.client.get('/api/v1/lesson-plans/'))
        self.assertIn(str(self.other_pub.id), ids)

    def test_mine_ignored_for_anonymous(self):
        resp = self.client.get('/api/v1/lesson-plans/?mine=1')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        # Anonymous has no "mine" — falls back to the public catalog.
        self.assertEqual(self._ids(resp), {str(self.mine_pub.id), str(self.other_pub.id)})

    def test_standard_filter_by_uuid_and_code_prefix(self):
        s1 = self.CurriculumStandard.objects.create(
            code='ZZ.3.1.1', subject='Prueba', grade_level='Básica media', description='d1')
        s2 = self.CurriculumStandard.objects.create(
            code='ZZ.3.1.2', subject='Prueba', grade_level='Básica media', description='d2')
        self.mine_pub.standards.set([s1, s2])
        self.client.force_authenticate(user=self.t1)

        ids = self._ids(self.client.get(f'/api/v1/lesson-plans/?standard={s1.id}'))
        self.assertEqual(ids, {str(self.mine_pub.id)})
        # Code-prefix match ("what do we have for ZZ.3?") — and no duplicate rows
        # even though TWO attached standards match the prefix (distinct()).
        resp = self.client.get('/api/v1/lesson-plans/?standard=ZZ.3')
        rows = resp.data['results'] if 'results' in resp.data else resp.data
        self.assertEqual([row['id'] for row in rows], [str(self.mine_pub.id)])
        ids = self._ids(self.client.get('/api/v1/lesson-plans/?standard=NOPE'))
        self.assertEqual(ids, set())


class LOMHasQuestionsFilterTest(TestCase):
    """A.5 — /lom/?has_questions=1 lists only learning objects carrying a quiz."""

    def setUp(self):
        self.city = make_city()
        self.client = APIClient()
        htype = HeritageType.objects.create(name='Tangible', slug='tangible-hq')
        hcat = HeritageCategory.objects.create(name='Arch', slug='arch-hq')
        parish = Parish.objects.create(city=self.city, name='Parish HQ', canton='Riobamba')

        def make_lom(title, slug):
            item = HeritageItem.objects.create(
                city=self.city, title=title, description='d', heritage_type=htype,
                heritage_category=hcat, parish=parish, location='POINT(0 0)',
                status='published',
            )
            return LOMGeneral.objects.create(
                heritage_item=item, title=title, language='es', description='x')

        self.with_quiz = make_lom('Catedral con quiz', 'cq')
        self.without_quiz = make_lom('Parque sin quiz', 'pq')
        AssessmentQuestion.objects.create(
            lom_general=self.with_quiz, order=0, prompt='¿Año?', question_type='short_answer')
        AssessmentQuestion.objects.create(
            lom_general=self.with_quiz, order=1, prompt='¿Estilo?', question_type='short_answer')

    def test_filter_returns_only_lom_with_questions_no_duplicates(self):
        resp = self.client.get('/api/v1/lom/?has_questions=1')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        rows = resp.data['results'] if 'results' in resp.data else resp.data
        # Exactly one row (two questions must not duplicate it via the join).
        self.assertEqual([row['id'] for row in rows], [str(self.with_quiz.id)])

    def test_unfiltered_list_still_returns_all(self):
        resp = self.client.get('/api/v1/lom/')
        rows = resp.data['results'] if 'results' in resp.data else resp.data
        self.assertEqual(len(rows), 2)


class LessonPlanDuplicateAdaptTest(TestCase):
    """A.7 — duplicate-and-adapt across cities: re-home the copy, re-link
    equivalent content by title, unlink and report what has no equivalent."""

    def setUp(self):
        from apps.education.models import LessonPlan, LessonActivity
        self.LessonPlan = LessonPlan
        self.client = APIClient()
        self.teacher = User.objects.create_user(email='ta@example.com', password='pw', is_staff=True)

        self.city_a = make_city(slug='city-a', name='City A')
        self.city_b = make_city(slug='city-b', name='City B')
        htype = HeritageType.objects.create(name='Tangible', slug='tangible-da')
        hcat = HeritageCategory.objects.create(name='Arch', slug='arch-da')
        parish_a = Parish.objects.create(city=self.city_a, name='PA', canton='A')
        parish_b = Parish.objects.create(city=self.city_b, name='PB', canton='B')

        def make_item(city, parish, title, status_='published'):
            return HeritageItem.objects.create(
                city=city, title=title, description='d', heritage_type=htype,
                heritage_category=hcat, parish=parish, location='POINT(0 0)',
                status=status_,
            )

        # "Catedral" exists in BOTH cities (with LOM+quiz on each side).
        self.item_a = make_item(self.city_a, parish_a, 'Catedral')
        self.item_b = make_item(self.city_b, parish_b, 'Catedral')
        self.lom_a = LOMGeneral.objects.create(
            heritage_item=self.item_a, title='LO Catedral A', language='es', description='x')
        self.lom_b = LOMGeneral.objects.create(
            heritage_item=self.item_b, title='LO Catedral B', language='es', description='x')
        AssessmentQuestion.objects.create(lom_general=self.lom_a, order=0, prompt='¿?')
        # A route that exists ONLY in city A.
        self.route_a = HeritageRoute.objects.create(
            city=self.city_a, title='Ruta Colonial', description='d', status='published')

        self.plan = self.LessonPlan.objects.create(
            city=self.city_a, title='Plan Colonial', author=self.teacher,
            related_route=self.route_a,
            status=self.LessonPlan.STATUS_PUBLISHED,
            visibility=self.LessonPlan.VISIBILITY_PUBLIC,
        )
        LessonActivity.objects.create(
            lesson=self.plan, order=0, title='Visita', activity_type='explore',
            heritage_item=self.item_a,
        )
        LessonActivity.objects.create(
            lesson=self.plan, order=1, title='Quiz', activity_type='assess',
            lom_general=self.lom_a,
        )
        LessonActivity.objects.create(
            lesson=self.plan, order=2, title='Recorrido', activity_type='practice',
            route=self.route_a,
        )

    def test_adapt_relinks_matches_and_drops_the_rest(self):
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.post(
            f'/api/v1/lesson-plans/{self.plan.id}/duplicate/',
            {'city': 'city-b'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        clone = self.LessonPlan.objects.get(id=resp.data['id'])
        self.assertEqual(clone.city_id, self.city_b.id)
        self.assertTrue(clone.title.endswith('(City B)'), clone.title)
        self.assertEqual(clone.status, self.LessonPlan.STATUS_DRAFT)

        by_order = {a.order: a for a in clone.activities.all()}
        # "Catedral" re-linked to city B's item; quiz re-linked to its LOM.
        self.assertEqual(by_order[0].heritage_item_id, self.item_b.id)
        self.assertEqual(by_order[1].lom_general_id, self.lom_b.id)
        # The route has no equivalent — unlinked on the activity AND the plan.
        self.assertIsNone(by_order[2].route_id)
        self.assertIsNone(clone.related_route_id)

        report = resp.data['adaptation']
        self.assertEqual(report['city'], 'city-b')
        self.assertEqual(report['relinked'], 2)   # item + quiz
        self.assertEqual(report['dropped'], 2)    # related_route + activity route
        dropped_fields = {d['field'] for d in report['details'] if d['matched_title'] is None}
        self.assertEqual(dropped_fields, {'related_route', 'route'})

    def test_same_city_duplicate_unchanged(self):
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.post(f'/api/v1/lesson-plans/{self.plan.id}/duplicate/')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        self.assertNotIn('adaptation', resp.data)
        clone = self.LessonPlan.objects.get(id=resp.data['id'])
        self.assertEqual(clone.city_id, self.city_a.id)
        self.assertEqual(clone.activities.get(order=0).heritage_item_id, self.item_a.id)
        self.assertTrue(clone.title.endswith('(copy)'))

    def test_unknown_city_rejected(self):
        self.client.force_authenticate(user=self.teacher)
        resp = self.client.post(
            f'/api/v1/lesson-plans/{self.plan.id}/duplicate/',
            {'city': 'atlantis'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


class SeedCurriculumCommandTest(TestCase):
    """A.9 — the seed_curriculum command loads the catalog idempotently."""

    def test_seed_is_idempotent_and_derives_grades(self):
        from django.core.management import call_command
        from apps.education.models import CurriculumStandard

        call_command('seed_curriculum')
        first = CurriculumStandard.objects.count()
        self.assertGreaterEqual(first, 60)
        call_command('seed_curriculum')
        self.assertEqual(CurriculumStandard.objects.count(), first)

        std = CurriculumStandard.objects.get(code='M.3.3.4', country='EC', framework='MinEduc')
        self.assertEqual(std.grade_level, 'Básica media')
        self.assertEqual(std.subject, 'Matemática')
        # The migration-seeded starter rows stay intact (same codes, refreshed).
        self.assertTrue(CurriculumStandard.objects.filter(code='CS.3.1.10').exists())


class LOMPackageCityScopeTest(TestCase):
    """E5 — /education/lom-packages/ takes the request-city seam like /lom:
    list is city-scoped, detail/download stay reachable cross-city."""

    def setUp(self):
        from django.contrib.gis.geos import Point

        from apps.heritage.models import HeritageCategory, HeritageItem, HeritageType

        self.city = make_city()
        self.other_city = make_city(slug='other-city', name='Other City')
        h_type = HeritageType.objects.create(name='T', slug='t')
        h_cat = HeritageCategory.objects.create(name='C', slug='c')

        def item(title, city):
            return HeritageItem.objects.create(
                city=city, title=title, description='d', heritage_type=h_type,
                heritage_category=h_cat, location=Point(0, 0), status='published',
            )

        self.local_lom = LOMGeneral.objects.create(heritage_item=item('Local', self.city), title='Local LOM')
        self.far_lom = LOMGeneral.objects.create(heritage_item=item('Far', self.other_city), title='Far LOM')

    def _titles(self, data):
        rows = data.get('results', data) if isinstance(data, dict) else data
        return sorted(r['title'] for r in rows)

    def test_list_scopes_by_request_city(self):
        response = self.client.get('/api/v1/education/lom-packages/', HTTP_X_CITY=self.city.slug)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._titles(response.json()), ['Local LOM'])

    def test_list_unscoped_without_city_context(self):
        response = self.client.get('/api/v1/education/lom-packages/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._titles(response.json()), ['Far LOM', 'Local LOM'])

    def test_detail_ignores_city_context(self):
        # Cross-city deep links must keep working (the documented contract).
        response = self.client.get(
            f'/api/v1/education/lom-packages/{self.far_lom.id}/', HTTP_X_CITY=self.city.slug
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['title'], 'Far LOM')


class SeedEducationCommandTest(TestCase):
    """seed_education loads shared content idempotently, links heritage items and
    curriculum standards, sanitizes rich text, and degrades gracefully."""

    def _make_item(self, city, title):
        from apps.heritage.models import HeritageType, HeritageCategory, HeritageItem
        htype, _ = HeritageType.objects.get_or_create(slug='tangible', defaults={'name': 'Tangible'})
        cat, _ = HeritageCategory.objects.get_or_create(slug='architecture', defaults={'name': 'Arquitectura'})
        return HeritageItem.objects.create(
            city=city, title=title, description='x', location=Point(-78.6, -1.6, srid=4326),
            heritage_type=htype, heritage_category=cat, status='published',
        )

    def setUp(self):
        from django.contrib.auth import get_user_model
        User = get_user_model()
        # The seed author is named explicitly (--author-email) outside development.
        User.objects.create_user(username='seed_curator', email='seed@example.com', password='b', is_staff=True)
        # A city whose slug matches data/education/riobamba.py, with the country
        # the linked MinEduc standards live under.
        self.city = make_city(slug='riobamba', name='Riobamba', country='EC')
        # A subset of the heritage items the dataset references, so links resolve.
        for t in ['Catedral de Riobamba', 'Parque Maldonado', 'Hornado de Riobamba',
                  'Leyenda del Luterano']:
            self._make_item(self.city, t)

    def test_seed_is_idempotent_and_links_content(self):
        from django.core.management import call_command
        from apps.education.models import EducationalResource, LessonPlan, LessonActivity
        from apps.education.models import CurriculumStandard

        # Standards the plans align to must exist for the link to bind.
        call_command('seed_curriculum')

        from data.education import riobamba as dataset
        n_plans = len(dataset.LESSON_PLANS)
        n_acts = sum(len(p['activities']) for p in dataset.LESSON_PLANS)

        call_command('seed_education', 'riobamba', author_email='seed@example.com')
        res = EducationalResource.objects.filter(city=self.city).count()
        plans = LessonPlan.objects.filter(city=self.city).count()
        acts = LessonActivity.objects.filter(lesson__city=self.city).count()
        self.assertEqual(res, 4)
        self.assertEqual(plans, n_plans)
        self.assertEqual(acts, n_acts)

        # Re-running does not duplicate (keyed by seed key + seed author;
        # activities upserted by position).
        call_command('seed_education', 'riobamba', author_email='seed@example.com')
        self.assertEqual(EducationalResource.objects.filter(city=self.city).count(), 4)
        self.assertEqual(LessonPlan.objects.filter(city=self.city).count(), n_plans)
        self.assertEqual(LessonActivity.objects.filter(lesson__city=self.city).count(), n_acts)

        # A resource links the heritage items that exist.
        art = EducationalResource.objects.get(
            city=self.city, title__startswith='Riobamba colonial')
        self.assertIn('Catedral de Riobamba',
                      list(art.related_heritage_items.values_list('title', flat=True)))
        # Rich HTML survives but is sanitized (allowlisted tags kept, no script).
        self.assertIn('<h2>', art.content)
        self.assertNotIn('<script', art.content)

        # A plan binds real curriculum standards and its route (route absent here,
        # so the link is simply skipped without error).
        plan = LessonPlan.objects.get(
            city=self.city, title__startswith='Nuestro centro histórico')
        self.assertTrue(plan.standards.filter(code='CS.2.1.4').exists())
        self.assertEqual(plan.status, 'published')
        self.assertEqual(plan.visibility, 'public')

    def test_missing_city_errors(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with self.assertRaises(CommandError):
            call_command('seed_education', 'nonexistent-city-xyz')


class Fase0EducationSecurityTest(TestCase):
    """V3 Fase 0 (A1/A2/A4): LOM sub-resource writes, answer-key exposure and
    unmoderated items in the /learn catalogue."""

    def setUp(self):
        from apps.users.models import UserRole, UserProfile
        from apps.cities.testing import make_city_curator

        self.city = make_city()
        self.client = APIClient()
        self.tourist = User.objects.create_user(email='f0_tourist@example.com', password='pw')
        teacher_role, _ = UserRole.objects.get_or_create(slug='teacher', defaults={'name': 'Teacher'})
        self.teacher = User.objects.create_user(email='f0_teacher@example.com', password='pw')
        UserProfile.objects.create(user=self.teacher, role=teacher_role)
        self.curator = User.objects.create_user(email='f0_curator@example.com', password='pw')
        make_city_curator(self.curator, self.city)

        htype = HeritageType.objects.create(name='Tangible', slug='tangible')
        category = HeritageCategory.objects.create(name='Arq', slug='arq')
        parish = Parish.objects.create(city=self.city, name='P', canton='C')
        common = dict(city=self.city, description='d', heritage_type=htype,
                      heritage_category=category, parish=parish, location='POINT(0 0)')
        self.item = HeritageItem.objects.create(title='Published', status='published', **common)
        self.lom = LOMGeneral.objects.create(heritage_item=self.item, title='LO', language='es')
        self.educational = LOMEducational.objects.create(lom_general=self.lom)
        self.rights = LOMRights.objects.create(lom_general=self.lom)
        self.pending_item = HeritageItem.objects.create(
            title='Pending', status='pending', contributor=self.tourist, **common,
        )
        self.pending_lom = LOMGeneral.objects.create(
            heritage_item=self.pending_item, title='Pending LO', language='es',
        )
        AssessmentQuestion.objects.create(
            lom_general=self.lom, order=1, question_type='single_choice', prompt='¿Cuál?',
            choices=[{'id': 'a', 'text': 'Sí', 'correct': True}, {'id': 'b', 'text': 'No'}],
            correct_response='a',
        )

    # A1 — LOM sub-resources are teacher/curator/staff-writable only.
    def test_plain_user_cannot_write_lom_subresources(self):
        self.client.force_authenticate(user=self.tourist)
        r = self.client.patch(f'/api/v1/lom-educational/{self.educational.id}/',
                              {'difficulty': 'very_difficult'}, format='json')
        self.assertEqual(r.status_code, status.HTTP_403_FORBIDDEN)
        r = self.client.delete(f'/api/v1/lom-rights/{self.rights.id}/')
        self.assertEqual(r.status_code, status.HTTP_403_FORBIDDEN)
        r = self.client.post('/api/v1/lom-relations/', {
            'lom_general': str(self.lom.id), 'kind': 'references',
            'target_url': 'https://example.com',
        }, format='json')
        self.assertEqual(r.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(LOMRights.objects.filter(pk=self.rights.pk).exists())

    def test_teacher_can_write_lom_subresources(self):
        self.client.force_authenticate(user=self.teacher)
        r = self.client.patch(f'/api/v1/lom-educational/{self.educational.id}/',
                              {'difficulty': 'easy'}, format='json')
        self.assertEqual(r.status_code, status.HTTP_200_OK, r.data)

    def test_anonymous_can_still_read_lom_subresources(self):
        r = self.client.get(f'/api/v1/lom-educational/{self.educational.id}/')
        self.assertEqual(r.status_code, status.HTTP_200_OK)

    # A2 — the answer key is for education authors, not every logged-in user.
    def _assert_key_hidden(self, question):
        self.assertNotIn('correct_response', question)
        for choice in question['choices']:
            self.assertNotIn('correct', choice)

    def test_logged_in_learner_does_not_get_answer_key(self):
        self.client.force_authenticate(user=self.tourist)
        r = self.client.get(f'/api/v1/lom-questions/?lom_general={self.lom.id}')
        self._assert_key_hidden(r.data.get('results', r.data)[0])
        r = self.client.get(f'/api/v1/lom/{self.lom.id}/')
        self._assert_key_hidden(r.data['questions'][0])
        r = self.client.get(f'/api/v1/education/lom-packages/{self.lom.id}/download/')
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self._assert_key_hidden(json.loads(r.content)['questions'][0])

    def test_education_authors_get_answer_key(self):
        for user in (self.teacher, self.curator):
            self.client.force_authenticate(user=user)
            r = self.client.get(f'/api/v1/lom/{self.lom.id}/')
            self.assertEqual(r.data['questions'][0]['correct_response'], 'a', user.email)

    def test_qti_export_is_author_only(self):
        url = f'/api/v1/lom-questions/export-qti/?lom_general={self.lom.id}'
        self.client.force_authenticate(user=self.tourist)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(user=self.teacher)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

    # A4 — unmoderated items stay out of the public catalogue.
    def _lom_ids(self, url='/api/v1/lom/'):
        r = self.client.get(url)
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        return {row['id'] for row in r.data.get('results', r.data)}

    def test_catalogue_hides_unmoderated_items(self):
        for url in ('/api/v1/lom/', '/api/v1/education/lom-packages/'):
            ids = self._lom_ids(url)
            self.assertIn(str(self.lom.id), ids, url)
            self.assertNotIn(str(self.pending_lom.id), ids, url)
        r = self.client.get(f'/api/v1/lom/{self.pending_lom.id}/')
        self.assertEqual(r.status_code, status.HTTP_404_NOT_FOUND)

    def test_contributor_and_city_curator_still_see_pending_lom(self):
        for user in (self.tourist, self.curator):
            self.client.force_authenticate(user=user)
            self.assertIn(str(self.pending_lom.id), self._lom_ids(), user.email)
        self.client.force_authenticate(user=self.teacher)
        self.assertNotIn(str(self.pending_lom.id), self._lom_ids())


class Fase0LicensingTest(TestCase):
    """V3 Fase 0 (C1): structured Creative Commons licences."""

    def setUp(self):
        self.city = make_city()
        self.client = APIClient()
        self.staff = User.objects.create_user(email='lic_staff@example.com', password='pw', is_staff=True)
        htype = HeritageType.objects.create(name='Tangible', slug='tangible')
        category = HeritageCategory.objects.create(name='Arq', slug='arq')
        parish = Parish.objects.create(city=self.city, name='P')
        self.item = HeritageItem.objects.create(
            city=self.city, title='Item', description='d', heritage_type=htype,
            heritage_category=category, parish=parish, location='POINT(0 0)', status='published',
        )
        self.lom = LOMGeneral.objects.create(heritage_item=self.item, title='LO', language='es')
        self.rights = LOMRights.objects.create(lom_general=self.lom)

    def test_rights_licence_is_validated_and_exposed(self):
        self.client.force_authenticate(user=self.staff)
        url = f'/api/v1/lom-rights/{self.rights.id}/'
        bad = self.client.patch(url, {'license': 'GPL-3.0'}, format='json')
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        ok = self.client.patch(url, {'license': 'CC-BY-SA-4.0', 'attribution': 'Foto: Ana'}, format='json')
        self.assertEqual(ok.status_code, status.HTTP_200_OK, ok.data)
        r = self.client.get(f'/api/v1/lom/{self.lom.id}/')
        self.assertEqual(r.data['rights']['license'], 'CC-BY-SA-4.0')

    def test_ieee_lom_xml_carries_licence_statement(self):
        self.rights.license = 'CC-BY-4.0'
        self.rights.attribution = 'Ana Pérez'
        self.rights.save()
        from apps.education.serializers import LOMGeneralSerializer
        xml = build_ieee_lom_xml(LOMGeneralSerializer(self.lom).data)
        text = xml if isinstance(xml, str) else xml.decode('utf-8')
        self.assertIn('CC BY 4.0', text)
        self.assertIn('https://creativecommons.org/licenses/by/4.0/', text)
        self.assertIn('Ana Pérez', text)

    def test_new_lesson_plans_default_to_cc_by_sa(self):
        from apps.education.models import LessonPlan
        plan = LessonPlan.objects.create(city=self.city, title='P', author=self.staff)
        self.assertEqual(plan.license, 'CC-BY-SA-4.0')
        self.client.force_authenticate(user=self.staff)
        r = self.client.get(f'/api/v1/lesson-plans/{plan.id}/')
        self.assertEqual(r.data['license'], 'CC-BY-SA-4.0')

    def test_migration_parses_free_text_licences(self):
        import importlib
        migration = importlib.import_module(
            'apps.education.migrations.0015_educationalresource_license_lessonplan_license_and_more'
        )
        from django.apps import apps as django_apps
        # Conservative: only one unambiguous 4.0 / CC0 statement converts.
        cases = {
            'CC BY 4.0': 'CC-BY-4.0', 'cc-by-nc-sa 4.0': 'CC-BY-NC-SA-4.0', 'CC0': 'CC0-1.0',
            'Licencia CC BY-SA': '', 'CC BY-SA 3.0 IGO': '', 'No es CC BY 4.0': '',
            'CC BY 4.0 y CC BY-SA 3.0': '', 'Todos los derechos': '',
        }
        for text, expected in cases.items():
            self.rights.description, self.rights.license = text, ''
            self.rights.save()
            migration.license_from_rights_description(django_apps, None)
            self.rights.refresh_from_db()
            self.assertEqual(self.rights.license, expected, text)



class Fase0AdversarialFixesTest(TestCase):
    """Regressions from the Fase 0 adversarial review: package exports and LOM
    sub-resources must not leak unmoderated items; duplicating a plan respects
    its licence; the LOM rights statement isn't duplicated."""

    def setUp(self):
        from apps.users.models import UserRole, UserProfile
        from apps.cities.testing import make_city_curator
        from apps.education.models import LessonPlan

        self.LessonPlan = LessonPlan
        self.city = make_city()
        self.client = APIClient()
        self.owner = User.objects.create_user(email='adv_owner@example.com', password='pw')
        self.stranger = User.objects.create_user(email='adv_stranger@example.com', password='pw')
        role, _ = UserRole.objects.get_or_create(slug='teacher', defaults={'name': 'Teacher'})
        self.teacher = User.objects.create_user(email='adv_teacher@example.com', password='pw')
        UserProfile.objects.create(user=self.teacher, role=role)
        self.other_teacher = User.objects.create_user(email='adv_teacher2@example.com', password='pw')
        UserProfile.objects.create(user=self.other_teacher, role=role)
        # Duplicating is teacher-gated; this curator also teaches.
        self.curator = User.objects.create_user(email='adv_curator@example.com', password='pw')
        UserProfile.objects.create(user=self.curator, role=role)
        make_city_curator(self.curator, self.city)

        htype = HeritageType.objects.create(name='Tangible', slug='tangible')
        category = HeritageCategory.objects.create(name='Arq', slug='arq')
        parish = Parish.objects.create(city=self.city, name='P')
        common = dict(city=self.city, description='d', heritage_type=htype, heritage_category=category,
                      parish=parish, location='POINT(0 0)')
        self.pending = HeritageItem.objects.create(title='Pending', status='pending', contributor=self.owner, **common)
        self.pending_lom = LOMGeneral.objects.create(heritage_item=self.pending, title='P', language='es')
        LOMRights.objects.create(lom_general=self.pending_lom)
        LOMEducational.objects.create(lom_general=self.pending_lom)
        AssessmentQuestion.objects.create(lom_general=self.pending_lom, order=1,
                                          question_type='true_false', prompt='PendingQ?')

    # 1 — package exports
    def test_packages_do_not_export_unmoderated_items(self):
        self.client.force_authenticate(user=self.stranger)
        r = self.client.get(f'/api/v1/education/scorm-packages/{self.pending.id}/download/')
        self.assertEqual(r.status_code, status.HTTP_404_NOT_FOUND)
        r = self.client.get(f'/api/v1/education/collection-packages/download/?ids={self.pending.id}')
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        route = HeritageRoute.objects.create(
            city=self.city, title='Draft route', description='d', creator=self.owner, status='draft',
        )
        RouteStop.objects.create(route=route, heritage_item=self.pending, order=1)
        r = self.client.get(f'/api/v1/education/route-packages/{route.id}/download/')
        self.assertEqual(r.status_code, status.HTTP_404_NOT_FOUND)

    def test_contributor_can_still_export_own_pending_item(self):
        self.client.force_authenticate(user=self.owner)
        r = self.client.get(f'/api/v1/education/scorm-packages/{self.pending.id}/download/')
        self.assertEqual(r.status_code, status.HTTP_200_OK)

    def test_published_route_skips_unmoderated_stops(self):
        published = HeritageItem.objects.create(
            city=self.city, title='Pub', description='d', status='published',
            heritage_type=self.pending.heritage_type, heritage_category=self.pending.heritage_category,
            parish=self.pending.parish, location='POINT(0 0)',
        )
        route = HeritageRoute.objects.create(
            city=self.city, title='Pub route', description='d', creator=self.owner, status='published',
        )
        RouteStop.objects.create(route=route, heritage_item=self.pending, order=1)
        RouteStop.objects.create(route=route, heritage_item=published, order=2)
        self.client.force_authenticate(user=self.stranger)
        r = self.client.get(f'/api/v1/education/route-packages/{route.id}/download/')
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        with zipfile.ZipFile(io.BytesIO(b''.join(r.streaming_content))) as zf:
            blob = ' '.join(zf.read(n).decode('utf-8', 'ignore') for n in zf.namelist()
                            if n.endswith(('.html', '.xml', '.json')))
        self.assertIn('Pub', blob)
        self.assertNotIn('Pending', blob)

    # 2 — LOM sub-resources
    def test_lom_subresources_hide_unmoderated_items(self):
        for url in ('/api/v1/lom-educational/', '/api/v1/lom-rights/', '/api/v1/lom-questions/',
                    f'/api/v1/lom-questions/?lom_general={self.pending_lom.id}'):
            r = self.client.get(url)
            self.assertEqual(r.status_code, status.HTTP_200_OK, url)
            self.assertEqual(len(r.data.get('results', r.data)), 0, url)
        self.client.force_authenticate(user=self.owner)
        r = self.client.get('/api/v1/lom-rights/')
        self.assertEqual(len(r.data.get('results', r.data)), 1)

    # 3 — licences on duplicate
    def _plan(self, license, author=None):
        plan = self.LessonPlan.objects.create(
            city=self.city, title='Plan', author=author or self.teacher, license=license,
            status=self.LessonPlan.STATUS_PUBLISHED, visibility=self.LessonPlan.VISIBILITY_PUBLIC,
        )
        return plan

    def test_duplicate_keeps_the_source_licence(self):
        plan = self._plan('CC-BY-NC-4.0')
        self.client.force_authenticate(user=self.other_teacher)
        r = self.client.post(f'/api/v1/lesson-plans/{plan.id}/duplicate/', {}, format='json')
        self.assertEqual(r.status_code, status.HTTP_201_CREATED, r.data)
        self.assertEqual(self.LessonPlan.objects.get(pk=r.data['id']).license, 'CC-BY-NC-4.0')

    def test_closed_licences_are_not_adaptable_by_others(self):
        for license in ('all-rights-reserved', 'CC-BY-ND-4.0', 'CC-BY-NC-ND-4.0', ''):
            plan = self._plan(license)
            self.client.force_authenticate(user=self.other_teacher)
            r = self.client.post(f'/api/v1/lesson-plans/{plan.id}/duplicate/', {}, format='json')
            self.assertEqual(r.status_code, status.HTTP_403_FORBIDDEN, license)
            self.assertEqual(r.data['code'], 'license_forbids_derivatives')

    def test_author_and_city_curator_may_duplicate_closed_plans(self):
        plan = self._plan('all-rights-reserved')
        for user in (self.teacher, self.curator):
            self.client.force_authenticate(user=user)
            r = self.client.post(f'/api/v1/lesson-plans/{plan.id}/duplicate/', {}, format='json')
            self.assertEqual(r.status_code, status.HTTP_201_CREATED, user.email)
            self.assertEqual(self.LessonPlan.objects.get(pk=r.data['id']).license, 'all-rights-reserved')

    # plausible — rights statement emitted once
    def test_lom_rights_statement_not_duplicated(self):
        rights = self.pending_lom.rights
        rights.license, rights.description = 'CC-BY-4.0', 'CC BY 4.0'
        rights.save()
        from apps.education.serializers import LOMGeneralSerializer
        xml = build_ieee_lom_xml(LOMGeneralSerializer(self.pending_lom).data)
        self.assertEqual(xml.count('CC BY 4.0'), 1)
