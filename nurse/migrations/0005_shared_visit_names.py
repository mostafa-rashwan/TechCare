from django.db import migrations, models
from django.db.models import Sum


def keep_only_the_day(apps, schema_editor):
    """`date` used to be a date and time. SQLite stores it as text, so cut the time off."""
    if schema_editor.connection.vendor == 'sqlite':
        schema_editor.execute('UPDATE nurse_nurserequest SET date = substr(date, 1, 10)')


def save_total_price(apps, schema_editor):
    """The price was added up from the services each time, so editing a service changed old visits."""
    for visit in apps.get_model('nurse', 'NurseRequest').objects.annotate(total=Sum('service__price')):
        visit.total_price = visit.total or 0
        visit.save(update_fields=['total_price'])


class Migration(migrations.Migration):
    dependencies = [('nurse', '0004_nurserequest_donor_alter_nurserequest_nurse_and_more')]

    operations = [
        migrations.RenameField('nurserequest', 'nurse_done', 'provider_done'),
        migrations.RenameField('nurserequest', 'governrate', 'governorate'),
        migrations.AlterField('nurserequest', 'date', models.DateField()),
        migrations.RunPython(keep_only_the_day, migrations.RunPython.noop),
        migrations.AddField('nurserequest', 'total_price', models.DecimalField(decimal_places=2, default=0, max_digits=10)),
        migrations.RunPython(save_total_price, migrations.RunPython.noop),
    ]
