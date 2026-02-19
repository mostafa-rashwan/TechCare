from django.db import migrations, models


def keep_only_the_day(apps, schema_editor):
    """`date` used to be a date and time. SQLite stores it as text, so cut the time off."""
    if schema_editor.connection.vendor == 'sqlite':
        schema_editor.execute('UPDATE doctor_doctorrequest SET date = substr(date, 1, 10)')


class Migration(migrations.Migration):
    dependencies = [('doctor', '0006_doctorrequest_donor_alter_doctorrequest_doctor_and_more')]

    operations = [
        migrations.RenameField('doctorrequest', 'doctor_done', 'provider_done'),
        migrations.AlterField('doctorrequest', 'date', models.DateField()),
        migrations.RunPython(keep_only_the_day, migrations.RunPython.noop),
    ]
