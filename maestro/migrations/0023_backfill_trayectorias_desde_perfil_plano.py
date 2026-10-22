from django.db import migrations


def backfill_trayectorias(apps, schema_editor):
    Egresado = apps.get_model('maestro', 'Egresado')
    EgresadoTrayectoria = apps.get_model('maestro', 'EgresadoTrayectoria')

    for egresado in Egresado.objects.all().iterator():
        if EgresadoTrayectoria.objects.filter(egresado_id=egresado.pk).exists():
            continue

        escuela = (egresado.escuela or '').strip()
        facultad = (egresado.facultad or '').strip()
        codigo = (egresado.codigo or '').strip()
        programa = (egresado.programa_posgrado or '').strip()
        if not any(
            [
                escuela,
                facultad,
                codigo,
                programa,
                egresado.anio_ingreso,
                egresado.anio_egreso,
                (egresado.id_sit_alum or '').strip(),
                (egresado.situacion_academica or '').strip(),
            ]
        ):
            continue

        if not escuela and egresado.nivel_academico == 'posgrado':
            escuela = programa

        EgresadoTrayectoria.objects.create(
            egresado_id=egresado.pk,
            codigo=codigo,
            id_alumno='',
            id_sit_alum=(egresado.id_sit_alum or '').strip(),
            situacion_academica=(egresado.situacion_academica or '').strip(),
            anio_ingreso=egresado.anio_ingreso,
            anio_egreso=egresado.anio_egreso,
            tiempo_estudio=(egresado.tiempo_estudio or '').strip(),
            facultad=facultad,
            escuela=escuela,
            id_niv_acad='',
            nivel_academico=egresado.nivel_academico or 'pregrado',
            tipo_posgrado=(egresado.tipo_posgrado or '').strip(),
            programa_posgrado=programa,
        )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('maestro', '0022_gestor_usuario_escuela_y_programas'),
    ]

    operations = [
        migrations.RunPython(backfill_trayectorias, noop_reverse),
    ]
