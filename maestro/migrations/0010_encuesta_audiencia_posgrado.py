from django.db import migrations, models


def migrar_segunda_especialidad_y_alcance(apps, schema_editor):
    Encuesta = apps.get_model('maestro', 'Encuesta')
    for encuesta in Encuesta.objects.filter(nivel='segunda_especialidad'):
        encuesta.nivel = 'posgrado'
        encuesta.tipo_posgrado = 'segundas_especialidades'
        encuesta.save(update_fields=['nivel', 'tipo_posgrado'])

    for encuesta in Encuesta.objects.filter(
        nivel='pregrado',
        alcance='escuela',
    ).exclude(escuela=''):
        if not encuesta.carreras_pregrado:
            encuesta.carreras_pregrado = [encuesta.escuela]
            encuesta.save(update_fields=['carreras_pregrado'])


class Migration(migrations.Migration):

    dependencies = [
        ('maestro', '0009_regla_ocultacion_pregunta'),
    ]

    operations = [
        migrations.AddField(
            model_name='egresado',
            name='nivel_academico',
            field=models.CharField(
                choices=[('pregrado', 'Pregrado'), ('posgrado', 'Posgrado')],
                default='pregrado',
                max_length=20,
                verbose_name='Nivel académico',
            ),
        ),
        migrations.AddField(
            model_name='egresado',
            name='programa_posgrado',
            field=models.CharField(blank=True, max_length=180, verbose_name='Programa de posgrado'),
        ),
        migrations.AddField(
            model_name='egresado',
            name='tipo_posgrado',
            field=models.CharField(blank=True, max_length=30, verbose_name='Tipo de posgrado'),
        ),
        migrations.AddField(
            model_name='encuesta',
            name='carreras_pregrado',
            field=models.JSONField(blank=True, default=list, verbose_name='Carreras de pregrado'),
        ),
        migrations.AddField(
            model_name='encuesta',
            name='programas_posgrado',
            field=models.JSONField(blank=True, default=list, verbose_name='Programas de posgrado'),
        ),
        migrations.AddField(
            model_name='encuesta',
            name='tipo_posgrado',
            field=models.CharField(blank=True, max_length=30, verbose_name='Tipo de posgrado'),
        ),
        migrations.AlterField(
            model_name='encuesta',
            name='nivel',
            field=models.CharField(
                choices=[('pregrado', 'Pregrado'), ('posgrado', 'Posgrado')],
                default='pregrado',
                max_length=30,
                verbose_name='Dirigida a',
            ),
        ),
        migrations.RunPython(migrar_segunda_especialidad_y_alcance, migrations.RunPython.noop),
    ]
