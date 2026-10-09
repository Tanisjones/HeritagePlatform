"""Seed a starter inquiry for a city: one public research question, three
public visualizations of the published catalogue and a published data story.

Generic (no per-city dataset): the charts are specs over whatever the city
has published, so it works for any seeded city. Idempotent — keyed by
(city, title); re-running refreshes the specs and blocks.

    python manage.py seed_inquiry riobamba [--author-email x@y.z]

Run after seed_city <slug>. Like the other seeders it is never run in prod by
the entrypoint.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.cities.models import City
from apps.heritage.models import HeritageItem, Parish

from ...engine import validate_spec
from ...models import DataStory, ResearchQuestion, Visualization

def starter_visualizations(city):
    """Three charts that suit the data the city actually has: a timeline by
    century only if items carry years (else by historical period), a parish
    map only if parishes have boundaries (else bars by parish)."""
    items = HeritageItem.objects.filter(city=city, status='published')
    dated = items.filter(date_start__isnull=False).exists()
    mapped = Parish.objects.filter(city=city, boundary__isnull=False).exists()
    return [
        ('¿De qué época es el patrimonio catalogado?',
         'Fichas publicadas por siglo de origen (solo las que tienen fecha).' if dated
         else 'Fichas publicadas por periodo histórico.',
         {'source': 'heritage_items', 'group_by': ['century'], 'chart': 'timeline'} if dated
         else {'source': 'heritage_items', 'group_by': ['historical_period'], 'chart': 'bar'}),
        ('Fichas por categoría', 'Cuántas fichas publicadas hay de cada categoría.',
         {'source': 'heritage_items', 'group_by': ['heritage_category'], 'chart': 'bar'}),
        ('Patrimonio por parroquia', 'Fichas publicadas en cada parroquia de la ciudad.',
         {'source': 'heritage_items', 'chart': 'choropleth'} if mapped
         else {'source': 'heritage_items', 'group_by': ['parish'], 'chart': 'bar'}),
    ]


class Command(BaseCommand):
    help = 'Seed a starter research question, visualizations and data story for a city (idempotent).'

    def add_arguments(self, parser):
        parser.add_argument('slug')
        parser.add_argument('--author-email', default=None)

    def handle(self, slug, author_email=None, **options):
        city = City.objects.filter(slug=slug).first()
        if city is None:
            raise CommandError(f'Unknown city "{slug}". Run seed_city {slug} first.')
        User = get_user_model()
        author = (User.objects.filter(email=author_email).first() if author_email
                  else User.objects.filter(is_superuser=True).order_by('id').first())
        if author is None:
            raise CommandError('No author: pass --author-email or create a superuser.')
        if not HeritageItem.objects.filter(city=city, status='published').exists():
            self.stdout.write(self.style.WARNING(f'{city.name} has no published items yet; charts will be empty.'))
        with transaction.atomic():
            question, _ = ResearchQuestion.objects.update_or_create(
                city=city, title=f'¿Qué patrimonio de {city.name} está documentado, y de qué época?',
                defaults={'author': author, 'visibility': 'public', 'status': 'open', 'description': (
                    'Una pregunta de partida para explorar el catálogo: qué tipos de patrimonio, de qué siglos y '
                    'en qué parroquias. El catálogo refleja lo que se ha documentado, no todo lo que existe.')},
            )
            visualizations = []
            for title, description, spec in starter_visualizations(city):
                viz, _ = Visualization.objects.update_or_create(
                    city=city, title=title, question=question,
                    defaults={'author': author, 'description': description, 'spec': validate_spec(spec),
                              'visibility': 'public'},
                )
                visualizations.append(viz)
            blocks = [
                {'type': 'text', 'html': f'<p>¿Qué sabemos del patrimonio de {city.name} a partir de lo que '
                                         'la ciudadanía y los curadores han documentado en la plataforma?</p>'},
                {'type': 'viz', 'visualization': str(visualizations[0].id),
                 'caption': 'Muchas fichas, sobre todo inmateriales, no tienen una fecha o un periodo claros.'},
                {'type': 'text', 'html': '<p>Las categorías muestran qué se ha documentado más.</p>'},
                {'type': 'viz', 'visualization': str(visualizations[1].id), 'caption': ''},
                {'type': 'viz', 'visualization': str(visualizations[2].id),
                 'caption': 'Más fichas en una parroquia puede significar más patrimonio o más personas documentando.'},
                {'type': 'text', 'html': '<p>¿Qué falta? Proponed una campaña para documentar lo que no aparece.</p>'},
            ]
            story, _ = DataStory.objects.update_or_create(
                city=city, title=f'El patrimonio de {city.name} en datos',
                defaults={'author': author, 'question': question, 'blocks': blocks,
                          'summary': 'Una primera lectura del catálogo: épocas, categorías y parroquias.'},
            )
            story.publish()
            story.save()
        self.stdout.write(self.style.SUCCESS(
            f'Inquiry for {city.name}: 1 question, {len(visualizations)} visualizations, 1 published story.'))
