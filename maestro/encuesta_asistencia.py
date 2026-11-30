from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

from django.db.models import QuerySet

from .encuesta_reportes import partes_fecha_hora_respuesta
from .models import Encuesta, Egresado, RespuestaEncuesta
from .reportes_filtros import ReporteFiltros, aplicar_filtros_egresado_qs


@dataclass(frozen=True)
class ResumenAsistenciaEncuesta:
    total_elegibles: int
    total_completados: int
    total_pendientes: int
    total_completados_filtrados: int

    @property
    def porcentaje_avance(self) -> float:
        if not self.total_elegibles:
            return 0.0
        return round((self.total_completados * 100.0) / float(self.total_elegibles), 2)


@dataclass(frozen=True)
class FilaAsistenciaAlumno:
    egresado_id: int
    dni: str
    codigo: str
    facultad: str
    escuela: str
    situacion_academica: str
    tiempo_estudio: str
    nombre_completo: str = ''
    completada_en: Optional[datetime] = None
    estado_cuenta: str = ''


def egresados_elegibles(encuesta: Encuesta, filtros: Optional[ReporteFiltros] = None) -> List[Egresado]:
    if encuesta.estado != Encuesta.ESTADO_PUBLICADA:
        return []

    egresados = Egresado.objects.all().order_by(
        'apellido_paterno',
        'apellido_materno',
        'nombres',
        'dni',
    )
    if filtros:
        egresados = aplicar_filtros_egresado_qs(egresados, filtros)

    return [egresado for egresado in egresados if encuesta.visible_para_egresado(egresado)]


def _ids_elegibles(encuesta: Encuesta, filtros: Optional[ReporteFiltros] = None) -> List[int]:
    return [egresado.pk for egresado in egresados_elegibles(encuesta, filtros)]


def _ids_reenvio_pendiente(encuesta: Encuesta) -> set[int]:
    from .encuesta_reenvio import obligaciones_activas_qs

    return set(
        obligaciones_activas_qs(encuesta).values_list('egresado_id', flat=True)
    )


def completados_para_encuesta(
    encuesta: Encuesta,
    filtros: Optional[ReporteFiltros] = None,
) -> QuerySet[RespuestaEncuesta]:
    reenvio_ids = _ids_reenvio_pendiente(encuesta)
    qs = RespuestaEncuesta.objects.filter(
        encuesta=encuesta,
        egresado_id__in=_ids_elegibles(encuesta, filtros),
    ).exclude(egresado_id__in=reenvio_ids).select_related('egresado')

    # Año de egreso ya se aplica vía _ids_elegibles / egresados_elegibles.
    # Fechas de completado (legado YYYY-MM-DD) siguen opcionales.
    if filtros and filtros.fecha_desde:
        qs = qs.filter(completada_en__gte=filtros.fecha_desde)
    if filtros and filtros.fecha_hasta:
        qs = qs.filter(completada_en__lte=filtros.fecha_hasta)

    return qs.order_by('-completada_en', 'egresado__apellido_paterno', 'egresado__dni')


def pendientes_para_encuesta(
    encuesta: Encuesta,
    filtros: Optional[ReporteFiltros] = None,
) -> List[Egresado]:
    elegibles = egresados_elegibles(encuesta, filtros)
    respondieron_ids = set(
        RespuestaEncuesta.objects.filter(encuesta=encuesta).values_list('egresado_id', flat=True)
    )
    reenvio_ids = _ids_reenvio_pendiente(encuesta)
    pendientes: List[Egresado] = []
    for egresado in elegibles:
        if egresado.pk not in respondieron_ids or egresado.pk in reenvio_ids:
            pendientes.append(egresado)
    return pendientes


def resumen_asistencia(
    encuesta: Encuesta,
    filtros: Optional[ReporteFiltros] = None,
) -> ResumenAsistenciaEncuesta:
    elegibles = egresados_elegibles(encuesta, filtros)
    elegibles_ids = [egresado.pk for egresado in elegibles]
    completados_base = RespuestaEncuesta.objects.filter(
        encuesta=encuesta,
        egresado_id__in=elegibles_ids,
    )
    completados_filtrados = completados_para_encuesta(encuesta, filtros)
    total_completados = completados_base.exclude(
        egresado_id__in=_ids_reenvio_pendiente(encuesta),
    ).count()
    return ResumenAsistenciaEncuesta(
        total_elegibles=len(elegibles),
        total_completados=total_completados,
        total_pendientes=max(len(elegibles) - total_completados, 0),
        total_completados_filtrados=completados_filtrados.count(),
    )


def _fila_desde_egresado(
    egresado: Egresado,
    *,
    completada_en: Optional[datetime] = None,
    estado_cuenta: str = '',
) -> FilaAsistenciaAlumno:
    return FilaAsistenciaAlumno(
        egresado_id=egresado.pk,
        dni=egresado.dni,
        codigo=egresado.codigo or '',
        facultad=egresado.facultad or '',
        escuela=egresado.escuela or '',
        situacion_academica=egresado.situacion_academica or '',
        tiempo_estudio=egresado.tiempo_estudio or '',
        nombre_completo=egresado.nombre_completo,
        completada_en=completada_en,
        estado_cuenta=estado_cuenta,
    )


def filas_completados(
    encuesta: Encuesta,
    filtros: Optional[ReporteFiltros] = None,
) -> List[FilaAsistenciaAlumno]:
    return [
        _fila_desde_egresado(
            respuesta.egresado,
            completada_en=respuesta.completada_en,
        )
        for respuesta in completados_para_encuesta(encuesta, filtros)
    ]


def filas_pendientes(
    encuesta: Encuesta,
    filtros: Optional[ReporteFiltros] = None,
) -> List[FilaAsistenciaAlumno]:
    return [
        _fila_desde_egresado(
            egresado,
            estado_cuenta='Activo' if egresado.tiene_password_configurada else 'Pendiente activación',
        )
        for egresado in pendientes_para_encuesta(encuesta, filtros)
    ]


def filas_completados_pagina(page) -> List[FilaAsistenciaAlumno]:
    return [
        _fila_desde_egresado(
            respuesta.egresado,
            completada_en=respuesta.completada_en,
        )
        for respuesta in page.object_list
    ]


def filas_pendientes_pagina(page) -> List[FilaAsistenciaAlumno]:
    return [
        _fila_desde_egresado(
            egresado,
            estado_cuenta='Activo' if egresado.tiene_password_configurada else 'Pendiente activación',
        )
        for egresado in page.object_list
    ]


def fila_asistencia_excel_row(fila: FilaAsistenciaAlumno, *, incluir_completada: bool = False) -> list:
    row = [
        fila.dni,
        fila.codigo,
        fila.facultad,
        fila.escuela,
        fila.situacion_academica,
        fila.tiempo_estudio,
        fila.nombre_completo,
    ]
    if incluir_completada:
        fecha, hora = partes_fecha_hora_respuesta(fila.completada_en)
        row.extend([fecha, hora])
    else:
        row.append(fila.estado_cuenta)
    return row


HEADERS_EXCEL_COMPLETADOS = [
    'DNI',
    'Código',
    'Facultad',
    'Escuela',
    'Situación académica',
    'Tiempo de estudio',
    'Nombre',
    'Fecha de respuesta',
    'Hora de respuesta',
]

HEADERS_EXCEL_PENDIENTES = [
    'DNI',
    'Código',
    'Facultad',
    'Escuela',
    'Situación académica',
    'Tiempo de estudio',
    'Nombre',
    'Estado de cuenta',
]
