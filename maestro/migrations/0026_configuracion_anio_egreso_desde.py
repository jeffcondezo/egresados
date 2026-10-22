# Generated manually for indicadores de cobertura

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('maestro', '0025_egresado_trayectoria_id_gen_cod_fac_cod_eap'),
    ]

    operations = [
        migrations.AddField(
            model_name='configuracionloginegresado',
            name='anio_egreso_desde',
            field=models.PositiveSmallIntegerField(
                default=2015,
                help_text=(
                    'Solo se contabilizan en indicadores de cobertura los alumnos '
                    'con Anio_Egre mayor o igual a este valor.'
                ),
                verbose_name='Año de egreso desde (indicadores)',
            ),
        ),
    ]
