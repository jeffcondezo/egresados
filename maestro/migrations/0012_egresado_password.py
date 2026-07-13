from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('maestro', '0011_login_egresado_sqlserver'),
    ]

    operations = [
        migrations.AddField(
            model_name='egresado',
            name='password',
            field=models.CharField(blank=True, max_length=128, verbose_name='Contraseña'),
        ),
    ]
