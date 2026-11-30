# Generated manually

from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ('maestro', '0028_opcion_y_fila_texto_textfield'),
    ]

    operations = [
        migrations.AddField(
            model_name='egresado',
            name='registrado_en',
            field=models.DateTimeField(
                auto_now_add=True,
                default=django.utils.timezone.now,
                help_text='Fecha y hora en que el egresado se registró en el portal.',
                verbose_name='Fecha de registro',
            ),
            preserve_default=False,
        ),
    ]
