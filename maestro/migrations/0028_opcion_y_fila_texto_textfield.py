from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('maestro', '0027_pregunta_titulo_textfield'),
    ]

    operations = [
        migrations.AlterField(
            model_name='opcionpregunta',
            name='texto',
            field=models.TextField(verbose_name='Opción'),
        ),
        migrations.AlterField(
            model_name='filamatrizpregunta',
            name='texto',
            field=models.TextField(verbose_name='Ítem'),
        ),
    ]
