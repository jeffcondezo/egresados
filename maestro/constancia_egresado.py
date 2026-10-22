"""Elegibilidad y contexto para la constancia de egresado."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

from django.db.models import Exists, Max, OuterRef
from django.utils import timezone

from .models import (
    Egresado,
    EgresadoTrayectoria,
    Encuesta,
    ObligacionReenvioEncuesta,
    RespuestaEncuesta,
)

MESES_ES = [
    '',
    'enero',
    'febrero',
    'marzo',
    'abril',
    'mayo',
    'junio',
    'julio',
    'agosto',
    'septiembre',
    'octubre',
    'noviembre',
    'diciembre',
]
DIAS_ES = [
    'Lunes',
    'Martes',
    'Miércoles',
    'Jueves',
    'Viernes',
    'Sábado',
    'Domingo',
]


def fecha_emision_espanol(fecha: Optional[datetime] = None) -> str:
    fecha_local = timezone.localtime(fecha or timezone.now())
    dia_nombre = DIAS_ES[fecha_local.weekday()]
    mes = MESES_ES[fecha_local.month]
    return f'{dia_nombre}, {fecha_local.day} de {mes} de {fecha_local.year}'


def encuestas_visibles_para_egresado(egresado: Egresado) -> List[Encuesta]:
    respuesta_subq = RespuestaEncuesta.objects.filter(
        encuesta=OuterRef('pk'),
        egresado=egresado,
    )
    candidatas = (
        Encuesta.objects.filter(estado=Encuesta.ESTADO_PUBLICADA)
        .annotate(ya_respondio=Exists(respuesta_subq))
        .order_by('-actualizado_en')
    )
    return [encuesta for encuesta in candidatas if encuesta.visible_para_egresado(egresado)]


def encuestas_pendientes_para_egresado(
    egresado: Egresado,
    *,
    solo_obligatorias: bool = False,
) -> List[Encuesta]:
    visibles = encuestas_visibles_para_egresado(egresado)
    if solo_obligatorias:
        visibles = [encuesta for encuesta in visibles if encuesta.es_obligatoria]
    respondidas = set(
        RespuestaEncuesta.objects.filter(
            egresado=egresado,
            encuesta__in=visibles,
        ).values_list('encuesta_id', flat=True)
    )
    reenvio_pendiente_ids = set(
        ObligacionReenvioEncuesta.objects.filter(
            egresado=egresado,
            activa=True,
            cumplida_en__isnull=True,
        ).values_list('encuesta_id', flat=True)
    )
    pendientes: List[Encuesta] = []
    for encuesta in visibles:
        if encuesta.pk in reenvio_pendiente_ids:
            pendientes.append(encuesta)
        elif encuesta.pk not in respondidas:
            pendientes.append(encuesta)
    return pendientes


def encuestas_obligatorias_pendientes_para_egresado(egresado: Egresado) -> List[Encuesta]:
    return encuestas_pendientes_para_egresado(egresado, solo_obligatorias=True)


def puede_descargar_constancia(egresado: Egresado) -> bool:
    return len(encuestas_obligatorias_pendientes_para_egresado(egresado)) == 0


@dataclass(frozen=True)
class ContextoConstancia:
    apellidos: str
    nombres: str
    sexo: str
    dni: str
    programa_egreso: str
    anio_egreso: str
    correo: str
    domicilio: str
    celular: str
    estado_encuesta: str
    estado_datos: str
    fecha_emision: str
    nombre_completo: str


def _programa_egreso(egresado: Egresado) -> str:
    if egresado.nivel_academico == Egresado.NIVEL_ACADEMICO_POSGRADO:
        valor = (egresado.programa_posgrado or egresado.escuela or '').strip()
    else:
        valor = (egresado.escuela or '').strip()
    return valor or 'No registrado'


def programa_desde_trayectoria(trayectoria: EgresadoTrayectoria) -> str:
    if trayectoria.nivel_academico == Egresado.NIVEL_ACADEMICO_POSGRADO:
        valor = (trayectoria.programa_posgrado or trayectoria.escuela or '').strip()
    else:
        valor = (trayectoria.escuela or '').strip()
    return valor or 'No registrado'


def etiqueta_trayectoria_constancia(trayectoria: EgresadoTrayectoria) -> str:
    """Texto legible para listar opciones al elegir constancia."""
    programa = programa_desde_trayectoria(trayectoria)
    nivel = trayectoria.get_nivel_academico_display()
    partes = [nivel]
    if trayectoria.tipo_posgrado:
        partes.append(trayectoria.tipo_posgrado)
    partes.append(programa)
    if trayectoria.anio_egreso:
        partes.append(f'Egreso {trayectoria.anio_egreso}')
    return ' · '.join(partes)


def _estado_encuesta(egresado: Egresado) -> str:
    visibles = encuestas_visibles_para_egresado(egresado)
    if not visibles:
        return 'Sin encuestas asignadas'
    encuesta_ids = [encuesta.pk for encuesta in visibles]
    ultima = RespuestaEncuesta.objects.filter(
        egresado=egresado,
        encuesta_id__in=encuesta_ids,
    ).aggregate(max_fecha=Max('completada_en'))['max_fecha']
    if not ultima:
        return 'Pendiente'
    fecha = timezone.localtime(ultima).strftime('%Y-%m-%d')
    return f'Finalizado el {fecha}'


def _estado_datos(egresado: Egresado) -> str:
    if not egresado.datos_actualizados_en:
        return 'Sin actualización registrada'
    fecha = timezone.localtime(egresado.datos_actualizados_en)
    return f'Datos Actualizados el {fecha.strftime("%Y-%m-%d %H:%M:%S")}'


def contexto_constancia(
    egresado: Egresado,
    trayectoria: Optional[EgresadoTrayectoria] = None,
) -> ContextoConstancia:
    apellidos = ' '.join(
        parte
        for parte in [egresado.apellido_paterno, egresado.apellido_materno]
        if parte
    ).strip()
    sexo = dict(Egresado.SEXO_CHOICES).get(egresado.sexo, '') or 'No registrado'
    if trayectoria is not None:
        programa_egreso = programa_desde_trayectoria(trayectoria)
        anio_egreso = (
            str(trayectoria.anio_egreso) if trayectoria.anio_egreso else 'No registrado'
        )
    else:
        programa_egreso = _programa_egreso(egresado)
        anio_egreso = str(egresado.anio_egreso) if egresado.anio_egreso else 'No registrado'
    return ContextoConstancia(
        apellidos=apellidos or 'No registrado',
        nombres=(egresado.nombres or '').strip() or 'No registrado',
        sexo=sexo.upper() if sexo != 'No registrado' else sexo,
        dni=egresado.dni,
        programa_egreso=programa_egreso,
        anio_egreso=anio_egreso,
        correo=(egresado.correo or '').strip() or 'No registrado',
        domicilio=(egresado.direccion or '').strip() or 'No registrado',
        celular=(egresado.celular or '').strip() or 'No registrado',
        estado_encuesta=_estado_encuesta(egresado),
        estado_datos=_estado_datos(egresado),
        fecha_emision=fecha_emision_espanol(),
        nombre_completo=egresado.nombre_completo,
    )


def asegurar_constancia_token(egresado: Egresado) -> str:
    if egresado.constancia_token:
        return str(egresado.constancia_token)
    token = uuid.uuid4()
    egresado.constancia_token = token
    egresado.save(update_fields=['constancia_token'])
    return str(token)
