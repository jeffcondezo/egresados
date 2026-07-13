from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('maestro', '0012_egresado_password'),
    ]

    operations = [
        migrations.AddField(
            model_name='egresado',
            name='id_sit_alum',
            field=models.CharField(blank=True, max_length=10, verbose_name='Id. situación académica'),
        ),
        migrations.AddField(
            model_name='egresado',
            name='situacion_academica',
            field=models.CharField(blank=True, max_length=120, verbose_name='Situación académica'),
        ),
        migrations.AddField(
            model_name='egresado',
            name='tiempo_estudio',
            field=models.CharField(blank=True, max_length=80, verbose_name='Tiempo de estudio'),
        ),
    ]
