from django.db import migrations


def seed_researcher_role(apps, schema_editor):
    UserRole = apps.get_model('users', 'UserRole')
    UserRole.objects.update_or_create(
        slug='researcher',
        defaults={
            'name': 'Researcher',
            'permissions': {'can_create_studies': True},
            'description': 'Creates and runs research studies (granted by staff)',
        },
    )


class Migration(migrations.Migration):

    dependencies = [
        ('research', '0001_initial'),
        ('users', '0003_seed_core_roles'),
    ]

    operations = [
        migrations.RunPython(seed_researcher_role, migrations.RunPython.noop),
    ]
