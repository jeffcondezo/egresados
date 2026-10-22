from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('maestro', '0026_configuracion_anio_egreso_desde'),
    ]

    operations = [
        migrations.AlterField(
            model_name='pregunta',
            name='titulo',
            field=models.TextField(verbose_name='Pregunta'),
        ),
    ]
