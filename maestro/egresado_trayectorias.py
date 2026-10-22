"""Helpers de trayectorias académicas del egresado."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from django.db.models import Count, Exists, OuterRef, Q, QuerySet

from .models import Egresado, EgresadoTrayectoria, ProgramaAcademico
from .utils import normalizar_escuela


def tiene_datos_academicos_planos(egresado: Egresado) -> bool:
    return bool(
        (egresado.escuela or '').strip()
        or (egresado.facultad or '').strip()
        or (egresado.codigo or '').strip()
        or (egresado.programa_posgrado or '').strip()
        or egresado.anio_ingreso
        or egresado.anio_egreso
        or (egresado.id_sit_alum or '').strip()
        or (egresado.situacion_academica or '').strip()
    )


def inferir_clasificacion_academica(
    *,
    escuela: str = '',
    facultad: str = '',
    programa_posgrado: str = '',
    nivel_academico: str = '',
    tipo_posgrado: str = '',
) -> tuple[str, str, str]:
    """
    Devuelve (nivel_academico, tipo_posgrado, programa_posgrado).
    Corrige casos históricos donde una maestría quedó marcada como pregrado
    y el nombre del programa quedó solo en escuela.
    """
    escuela_txt = (escuela or '').strip()
    facultad_txt = (facultad or '').strip()
    programa = (programa_posgrado or '').strip() or escuela_txt
    tipo = (tipo_posgrado or '').strip()
    nivel = (nivel_academico or '').strip()
    texto = f'{escuela_txt} {facultad_txt} {programa}'.upper()

    if not tipo:
        if 'DOCTORADO' in texto or 'DOCTOR' in texto:
            tipo = ProgramaAcademico.TIPO_DOCTORADO
        elif 'SEGUNDA' in texto and 'ESPECIAL' in texto:
            tipo = ProgramaAcademico.TIPO_SEGUNDAS_ESPECIALIDADES
        elif 'MAESTR' in texto:
            tipo = ProgramaAcademico.TIPO_MAESTRIA

    es_posgrado = (
        nivel == Egresado.NIVEL_ACADEMICO_POSGRADO
        or bool(tipo)
        or 'POSGRADO' in texto
        or 'MAESTR' in texto
        or 'DOCTOR' in texto
    )

    if es_posgrado:
        if not tipo:
            tipo = ProgramaAcademico.TIPO_MAESTRIA
        if not programa:
            programa = escuela_txt
        return Egresado.NIVEL_ACADEMICO_POSGRADO, tipo, programa

    return (
        nivel or Egresado.NIVEL_ACADEMICO_PREGRADO,
        '',
        '',
    )


def asegurar_trayectorias_desde_perfil_plano(egresado: Egresado) -> bool:
    """
    Si el egresado no tiene trayectorias, crea una a partir del perfil plano
    (cuentas históricas) para unificar la vista y el filtrado de encuestas.
    """
    if egresado.trayectorias.exists():
        return reparar_clasificacion_trayectorias(egresado)

    if not tiene_datos_academicos_planos(egresado):
        return False

    escuela = (egresado.escuela or '').strip()
    nivel, tipo_pg, programa = inferir_clasificacion_academica(
        escuela=escuela,
        facultad=egresado.facultad or '',
        programa_posgrado=egresado.programa_posgrado or '',
        nivel_academico=egresado.nivel_academico or '',
        tipo_posgrado=egresado.tipo_posgrado or '',
    )
    if not escuela and programa:
        escuela = programa

    EgresadoTrayectoria.objects.create(
        egresado=egresado,
        codigo=(egresado.codigo or '').strip(),
        id_alumno='',
        id_sit_alum=(egresado.id_sit_alum or '').strip(),
        situacion_academica=(egresado.situacion_academica or '').strip(),
        anio_ingreso=egresado.anio_ingreso,
        anio_egreso=egresado.anio_egreso,
        tiempo_estudio=(egresado.tiempo_estudio or '').strip(),
        facultad=(egresado.facultad or '').strip(),
        escuela=escuela,
        id_niv_acad='',
        nivel_academico=nivel,
        tipo_posgrado=tipo_pg,
        programa_posgrado=programa if nivel == Egresado.NIVEL_ACADEMICO_POSGRADO else '',
    )

    if (
        egresado.nivel_academico != nivel
        or egresado.tipo_posgrado != tipo_pg
        or egresado.programa_posgrado != (
            programa if nivel == Egresado.NIVEL_ACADEMICO_POSGRADO else ''
        )
    ):
        egresado.nivel_academico = nivel
        egresado.tipo_posgrado = tipo_pg
        egresado.programa_posgrado = (
            programa if nivel == Egresado.NIVEL_ACADEMICO_POSGRADO else ''
        )
        egresado.save(
            update_fields=['nivel_academico', 'tipo_posgrado', 'programa_posgrado']
        )
    return True


def reparar_clasificacion_trayectorias(egresado: Egresado) -> bool:
    """Reclasifica trayectorias mal etiquetadas como pregrado siendo posgrado."""
    cambiado = False
    for trayectoria in egresado.trayectorias.all():
        nivel, tipo_pg, programa = inferir_clasificacion_academica(
            escuela=trayectoria.escuela or '',
            facultad=trayectoria.facultad or '',
            programa_posgrado=trayectoria.programa_posgrado or '',
            nivel_academico=trayectoria.nivel_academico or '',
            tipo_posgrado=trayectoria.tipo_posgrado or '',
        )
        updates: list[str] = []
        if trayectoria.nivel_academico != nivel:
            trayectoria.nivel_academico = nivel
            updates.append('nivel_academico')
        if trayectoria.tipo_posgrado != tipo_pg:
            trayectoria.tipo_posgrado = tipo_pg
            updates.append('tipo_posgrado')
        programa_final = programa if nivel == Egresado.NIVEL_ACADEMICO_POSGRADO else ''
        if trayectoria.programa_posgrado != programa_final:
            trayectoria.programa_posgrado = programa_final
            updates.append('programa_posgrado')
        if (
            nivel == Egresado.NIVEL_ACADEMICO_POSGRADO
            and not (trayectoria.escuela or '').strip()
            and programa_final
        ):
            trayectoria.escuela = programa_final
            updates.append('escuela')
        if updates:
            trayectoria.save(update_fields=updates)
            cambiado = True

    if cambiado:
        principal = egresado.trayectorias.first()
        if principal:
            egresado.nivel_academico = principal.nivel_academico
            egresado.tipo_posgrado = principal.tipo_posgrado
            egresado.programa_posgrado = principal.programa_posgrado
            if principal.escuela:
                egresado.escuela = principal.escuela
            if principal.facultad:
                egresado.facultad = principal.facultad
            egresado.save(
                update_fields=[
                    'nivel_academico',
                    'tipo_posgrado',
                    'programa_posgrado',
                    'escuela',
                    'facultad',
                ]
            )
    return cambiado


def trayectoria_tiene_clave_sql_completa(trayectoria: EgresadoTrayectoria) -> bool:
    return bool(
        (trayectoria.id_gen or '').strip()
        and (trayectoria.cod_fac or '').strip()
        and (trayectoria.cod_eap or '').strip()
    )


def _nombre_programa_trayectoria(trayectoria: EgresadoTrayectoria) -> str:
    if trayectoria.nivel_academico == Egresado.NIVEL_ACADEMICO_POSGRADO:
        return (
            (trayectoria.programa_posgrado or '').strip()
            or (trayectoria.escuela or '').strip()
        )
    return (trayectoria.escuela or '').strip()


def _clave_dedupe_trayectoria(trayectoria: EgresadoTrayectoria) -> tuple[str, str, str]:
    return (
        (trayectoria.codigo or '').strip().lower(),
        (trayectoria.nivel_academico or '').strip().lower(),
        normalizar_escuela(_nombre_programa_trayectoria(trayectoria)),
    )


def egresados_con_claves_sql_incompletas() -> QuerySet[Egresado]:
    """
    Egresados sin trayectorias, o con al menos una trayectoria sin
    Id_Gen / Cod_Fac / Cod_EAP completos.
    """
    incompleta = EgresadoTrayectoria.objects.filter(egresado_id=OuterRef('pk')).filter(
        Q(id_gen='') | Q(cod_fac='') | Q(cod_eap='')
    )
    return (
        Egresado.objects.annotate(
            n_trayectorias=Count('trayectorias'),
            tiene_trayectoria_incompleta=Exists(incompleta),
        )
        .filter(Q(n_trayectorias=0) | Q(tiene_trayectoria_incompleta=True))
        .order_by('apellido_paterno', 'apellido_materno', 'nombres', 'dni')
        .distinct()
    )


def eliminar_trayectorias_duplicadas_sin_clave(egresado: Egresado) -> int:
    """
    Si ya existe una trayectoria con Id_Gen/Cod_Fac/Cod_EAP para el mismo
    código + nivel + escuela/programa, elimina las incompletas equivalentes.
    """
    trayectorias = list(egresado.trayectorias.all())
    completas = [t for t in trayectorias if trayectoria_tiene_clave_sql_completa(t)]
    if not completas:
        return 0

    claves_completas = {_clave_dedupe_trayectoria(t) for t in completas}
    eliminadas = 0
    for trayectoria in trayectorias:
        if trayectoria_tiene_clave_sql_completa(trayectoria):
            continue
        if _clave_dedupe_trayectoria(trayectoria) in claves_completas:
            trayectoria.delete()
            eliminadas += 1
    return eliminadas


@dataclass
class ResultadoSyncClavesTrayectoria:
    revisados: int = 0
    actualizados_desde_sql: int = 0
    sin_datos_sql: int = 0
    solo_dedupe_local: int = 0
    trayectorias_eliminadas: int = 0
    errores: int = 0
    sql_disponible: bool = True


def sincronizar_claves_sql_trayectorias(
    egresados: Optional[Sequence[Egresado]] = None,
    *,
    situaciones: Optional[Sequence[str]] = None,
) -> ResultadoSyncClavesTrayectoria:
    """
    Para egresados incompletos: vuelve a leer trayectorias desde SQL Server
    (con Id_Gen, Cod_Fac, Cod_EAP) y elimina duplicados locales sin clave.
    """
    from .egresado_sqlserver import (
        SQLServerLookupError,
        _aplicar_trayectoria_a_egresado,
        buscar_personas_y_trayectorias_por_dni,
        guardar_trayectorias_egresado,
    )
    from .models import ConfiguracionLoginEgresado

    resultado = ResultadoSyncClavesTrayectoria()
    if egresados is None:
        lista = list(egresados_con_claves_sql_incompletas().prefetch_related('trayectorias'))
    else:
        lista = list(egresados)

    if situaciones is None:
        situaciones = ConfiguracionLoginEgresado.get_solo().situaciones_como_texto()

    for egresado in lista:
        resultado.revisados += 1
        try:
            persona, filas = buscar_personas_y_trayectorias_por_dni(
                egresado.dni,
                situaciones or [],
            )
        except SQLServerLookupError:
            resultado.sql_disponible = False
            resultado.errores += 1
            # Aun sin SQL, limpia duplicados locales si ya hay alguna completa.
            eliminadas = eliminar_trayectorias_duplicadas_sin_clave(egresado)
            resultado.trayectorias_eliminadas += eliminadas
            if eliminadas:
                resultado.solo_dedupe_local += 1
            continue

        if persona and filas:
            guardar_trayectorias_egresado(egresado, filas)
            _aplicar_trayectoria_a_egresado(egresado, filas[0])
            egresado.save()
            resultado.actualizados_desde_sql += 1
            eliminadas = eliminar_trayectorias_duplicadas_sin_clave(egresado)
            resultado.trayectorias_eliminadas += eliminadas
        else:
            resultado.sin_datos_sql += 1
            eliminadas = eliminar_trayectorias_duplicadas_sin_clave(egresado)
            resultado.trayectorias_eliminadas += eliminadas
            if eliminadas:
                resultado.solo_dedupe_local += 1

    return resultado

