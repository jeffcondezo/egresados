from django.db import migrations, models
import django.db.models.deletion


def crear_config_default(apps, schema_editor):
    ConfiguracionLoginEgresado = apps.get_model('maestro', 'ConfiguracionLoginEgresado')
    ConfiguracionLoginEgresado.objects.get_or_create(
        pk=1,
        defaults={'situaciones_alumno_permitidas': [2, 3, 4, 13, 14]},
    )


class Migration(migrations.Migration):

    dependencies = [
        ('maestro', '0010_encuesta_audiencia_posgrado'),
    ]

    operations = [
        migrations.AddField(
            model_name='gestor',
            name='es_administrador',
            field=models.BooleanField(
                default=False,
                help_text='Puede acceder a la configuración del sistema.',
                verbose_name='Es administrador',
            ),
        ),
        migrations.CreateModel(
            name='ConfiguracionLoginEgresado',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                (
                    'situaciones_alumno_permitidas',
                    models.JSONField(
                        default=list,
                        help_text='Valores de Id_Sit_Alum aceptados para el login de egresados.',
                        verbose_name='Situaciones de alumno permitidas',
                    ),
                ),
                ('actualizado_en', models.DateTimeField(auto_now=True, verbose_name='Actualizado en')),
                (
                    'actualizado_por',
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name='configs_login_egresado',
                        to='maestro.gestor',
                        verbose_name='Actualizado por',
                    ),
                ),
            ],
            options={
                'verbose_name': 'Configuración de login de egresados',
                'verbose_name_plural': 'Configuración de login de egresados',
            },
        ),
        migrations.RunPython(crear_config_default, migrations.RunPython.noop),
    ]
