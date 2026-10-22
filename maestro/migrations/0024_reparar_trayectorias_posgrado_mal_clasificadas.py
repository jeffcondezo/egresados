from django.db import migrations


def reparar_trayectorias_posgrado(apps, schema_editor):
    EgresadoTrayectoria = apps.get_model('maestro', 'EgresadoTrayectoria')
    Egresado = apps.get_model('maestro', 'Egresado')

    for t in EgresadoTrayectoria.objects.all().iterator():
        texto = f'{t.escuela or ""} {t.facultad or ""} {t.programa_posgrado or ""}'.upper()
        es_posgrado = (
            t.nivel_academico == 'posgrado'
            or 'MAESTR' in texto
            or 'DOCTOR' in texto
            or 'POSGRADO' in texto
        )
        if not es_posgrado:
            continue

        tipo = (t.tipo_posgrado or '').strip()
        if not tipo:
            if 'DOCTOR' in texto:
                tipo = 'doctorado'
            elif 'SEGUNDA' in texto and 'ESPECIAL' in texto:
                tipo = 'segundas_especialidades'
            else:
                tipo = 'maestria'

        programa = (t.programa_posgrado or '').strip() or (t.escuela or '').strip()
        updates = []
        if t.nivel_academico != 'posgrado':
            t.nivel_academico = 'posgrado'
            updates.append('nivel_academico')
        if t.tipo_posgrado != tipo:
            t.tipo_posgrado = tipo
            updates.append('tipo_posgrado')
        if t.programa_posgrado != programa:
            t.programa_posgrado = programa
            updates.append('programa_posgrado')
        if updates:
            t.save(update_fields=updates)

        egresado = Egresado.objects.filter(pk=t.egresado_id).first()
        if egresado and (
            egresado.nivel_academico != 'posgrado'
            or egresado.tipo_posgrado != tipo
            or egresado.programa_posgrado != programa
        ):
            egresado.nivel_academico = 'posgrado'
            egresado.tipo_posgrado = tipo
            egresado.programa_posgrado = programa
            if programa and not (egresado.escuela or '').strip():
                egresado.escuela = programa
            egresado.save(
                update_fields=[
                    'nivel_academico',
                    'tipo_posgrado',
                    'programa_posgrado',
                    'escuela',
                ]
            )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('maestro', '0023_backfill_trayectorias_desde_perfil_plano'),
    ]

    operations = [
        migrations.RunPython(reparar_trayectorias_posgrado, noop_reverse),
    ]
