"""Turn the single EventContent record into summit Editions.

The existing event details become the first (current) edition, and all
existing speakers, sponsors, award categories and ticket types are attached to
it. Gallery albums are linked to the edition with the same year, if any.
Feature cards are left unassigned so they keep showing on every edition.
"""
import django.db.models.deletion
from django.db import migrations, models
from django.utils.text import slugify

import summit.models


def forwards(apps, schema_editor):
    Edition = apps.get_model('summit', 'Edition')
    scoped = [apps.get_model('summit', m) for m in ('Speaker', 'Sponsor', 'AwardCategory', 'TicketType')]

    editions = list(Edition.objects.order_by('-event_date', '-id'))
    if not editions and any(m.objects.exists() for m in scoped):
        editions = [Edition.objects.create()]

    used = set()
    for i, ed in enumerate(editions):
        ed.year = ed.event_date.year if ed.event_date else ed.year
        ed.name = f'{ed.year} Edition'
        base = slugify(ed.name) or 'edition'
        slug, n = base, 2
        while slug in used:
            slug, n = f'{base}-{n}', n + 1
        used.add(slug)
        ed.slug = slug
        ed.is_current = i == 0
        ed.is_published = True
        ed.save()

    if not editions:
        return
    current = editions[0]
    for model in scoped:
        model.objects.filter(edition__isnull=True).update(edition=current)

    GalleryAlbum = apps.get_model('summit', 'GalleryAlbum')
    for ed in editions:
        GalleryAlbum.objects.filter(edition__isnull=True, year=ed.year).update(edition=ed)


class Migration(migrations.Migration):

    dependencies = [
        ('summit', '0009_awards_email'),
    ]

    operations = [
        migrations.RenameModel('EventContent', 'Edition'),
        migrations.AlterModelOptions(
            name='edition',
            options={'ordering': ['-year', '-event_date', '-id'], 'verbose_name': 'Edition', 'verbose_name_plural': 'Editions'},
        ),
        migrations.AddField(
            model_name='edition',
            name='name',
            field=models.CharField(default='New Edition', help_text="Short label, e.g. '2026 Edition'. Used in the admin and the archive.", max_length=100),
        ),
        migrations.AddField(
            model_name='edition',
            name='year',
            field=models.PositiveSmallIntegerField(default=summit.models.current_year),
        ),
        migrations.AddField(
            model_name='edition',
            name='slug',
            field=models.SlugField(blank=True, max_length=120, null=True),
        ),
        migrations.AddField(
            model_name='edition',
            name='is_current',
            field=models.BooleanField(default=False, help_text='The current edition is the one shown on the home page and used for registration and nominations. Only one edition can be current.'),
        ),
        migrations.AddField(
            model_name='edition',
            name='is_published',
            field=models.BooleanField(default=True, help_text='Untick to keep a draft edition off the public archive while you prepare it. Staff can still preview it.'),
        ),
        migrations.AddField(
            model_name='edition',
            name='recap',
            field=models.TextField(blank=True, help_text="Optional summary shown on this edition's archive page once it is over (highlights, outcomes, thanks)."),
        ),
        migrations.AddField(
            model_name='speaker',
            name='edition',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name='speakers', to='summit.edition'),
        ),
        migrations.AddField(
            model_name='sponsor',
            name='edition',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name='sponsors', to='summit.edition'),
        ),
        migrations.AddField(
            model_name='awardcategory',
            name='edition',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name='award_categories', to='summit.edition'),
        ),
        migrations.AddField(
            model_name='tickettype',
            name='edition',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name='ticket_types', to='summit.edition'),
        ),
        migrations.AddField(
            model_name='highlight',
            name='edition',
            field=models.ForeignKey(blank=True, help_text='Leave blank to show this card on every edition.', null=True, on_delete=django.db.models.deletion.CASCADE, related_name='highlights', to='summit.edition'),
        ),
        migrations.AddField(
            model_name='galleryalbum',
            name='edition',
            field=models.ForeignKey(blank=True, help_text='Optional. Albums linked to an edition appear on its archive page.', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='albums', to='summit.edition'),
        ),
        migrations.RunPython(forwards, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='edition',
            name='slug',
            field=models.SlugField(blank=True, help_text='Used in the archive web address. Filled in automatically.', max_length=120, unique=True),
        ),
        migrations.AlterField(
            model_name='speaker',
            name='edition',
            field=models.ForeignKey(help_text='The summit edition this belongs to', on_delete=django.db.models.deletion.CASCADE, related_name='speakers', to='summit.edition'),
        ),
        migrations.AlterField(
            model_name='sponsor',
            name='edition',
            field=models.ForeignKey(help_text='The summit edition this belongs to', on_delete=django.db.models.deletion.CASCADE, related_name='sponsors', to='summit.edition'),
        ),
        migrations.AlterField(
            model_name='awardcategory',
            name='edition',
            field=models.ForeignKey(help_text='The summit edition this belongs to', on_delete=django.db.models.deletion.CASCADE, related_name='award_categories', to='summit.edition'),
        ),
        migrations.AlterField(
            model_name='tickettype',
            name='edition',
            field=models.ForeignKey(help_text='The summit edition this belongs to', on_delete=django.db.models.deletion.CASCADE, related_name='ticket_types', to='summit.edition'),
        ),
        migrations.AlterField(
            model_name='tickettype',
            name='code',
            field=models.SlugField(help_text="Short internal identifier, e.g. 'vip'"),
        ),
        migrations.AddConstraint(
            model_name='tickettype',
            constraint=models.UniqueConstraint(fields=('edition', 'code'), name='unique_ticket_code_per_edition'),
        ),
    ]
