from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Optional

from django.db.models import Q, QuerySet
from django.utils.dateparse import parse_date

from .models import (
    Encuesta,
    Pregunta,
    RespuestaEncuesta,
    RespuestaMatriz,
    RespuestaPregunta,
    RespuestaPreguntaOpcion,
)


@dataclass(frozen=True)
class ReporteFiltros:
    escuela: str = ''
    fecha_desde: Optional[datetime] = None
    fecha_hasta: Optional[datetime] = None
    pregunta_id: Optional[int] = None
    tipo: str = ''  # unica | multiple | texto | matriz
    opcion_id: Optional[int] = None
    contiene: str = ''
    fila_id: Optional[int] = None
    matriz_opcion_id: Optional[int] = None


def _parse_int(value: Any) -> Optional[int]:
    try:
        if value is None or value == '':
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def normalizar_params(params: Any) -> ReporteFiltros:
    escuela = (params.get('escuela') or '').strip()

    fecha_desde = None
    if (params.get('desde') or '').strip():
        d = parse_date((params.get('desde') or '').strip())
        if d:
            fecha_desde = datetime(d.year, d.month, d.day, 0, 0, 0)

    fecha_hasta = None
    if (params.get('hasta') or '').strip():
        d = parse_date((params.get('hasta') or '').strip())
        if d:
            fecha_hasta = datetime(d.year, d.month, d.day, 23, 59, 59)

    pregunta_id = _parse_int(params.get('pregunta'))
    tipo = (params.get('tipo') or '').strip()
    opcion_id = _parse_int(params.get('opcion'))
    contiene = (params.get('contiene') or '').strip()
    fila_id = _parse_int(params.get('fila'))
    matriz_opcion_id = _parse_int(params.get('matriz_opcion'))

    return ReporteFiltros(
        escuela=escuela,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        pregunta_id=pregunta_id,
        tipo=tipo,
        opcion_id=opcion_id,
        contiene=contiene,
        fila_id=fila_id,
        matriz_opcion_id=matriz_opcion_id,
    )


def aplicar_filtros_respuestas(
    encuesta: Encuesta,
    filtros: ReporteFiltros,
) -> QuerySet[RespuestaEncuesta]:
    qs = RespuestaEncuesta.objects.filter(encuesta=encuesta).select_related('egresado')

    if filtros.escuela:
        qs = qs.filter(egresado__escuela=filtros.escuela)
    if filtros.fecha_desde:
        qs = qs.filter(completada_en__gte=filtros.fecha_desde)
    if filtros.fecha_hasta:
        qs = qs.filter(completada_en__lte=filtros.fecha_hasta)

    # Filtro por pregunta (uno a la vez, pero soporta varios tipos)
    if filtros.pregunta_id and filtros.tipo:
        if filtros.tipo == 'unica' and filtros.opcion_id:
            resp_ids = RespuestaPregunta.objects.filter(
                respuesta_encuesta__encuesta=encuesta,
                pregunta_id=filtros.pregunta_id,
                opcion_id=filtros.opcion_id,
            ).values_list('respuesta_encuesta_id', flat=True)
            qs = qs.filter(pk__in=resp_ids)
        elif filtros.tipo == 'multiple' and filtros.opcion_id:
            resp_ids = RespuestaPreguntaOpcion.objects.filter(
                respuesta_pregunta__respuesta_encuesta__encuesta=encuesta,
                respuesta_pregunta__pregunta_id=filtros.pregunta_id,
                opcion_id=filtros.opcion_id,
            ).values_list('respuesta_pregunta__respuesta_encuesta_id', flat=True)
            qs = qs.filter(pk__in=resp_ids)
        elif filtros.tipo == 'texto' and filtros.contiene:
            resp_ids = RespuestaPregunta.objects.filter(
                respuesta_encuesta__encuesta=encuesta,
                pregunta_id=filtros.pregunta_id,
                valor_texto__icontains=filtros.contiene,
            ).values_list('respuesta_encuesta_id', flat=True)
            qs = qs.filter(pk__in=resp_ids)
        elif filtros.tipo == 'matriz' and filtros.fila_id and filtros.matriz_opcion_id:
            resp_ids = RespuestaMatriz.objects.filter(
                respuesta_encuesta__encuesta=encuesta,
                fila_id=filtros.fila_id,
                opcion_id=filtros.matriz_opcion_id,
            ).values_list('respuesta_encuesta_id', flat=True)
            qs = qs.filter(pk__in=resp_ids)

    return qs


def metadata_preguntas(encuesta: Encuesta) -> Dict[str, Any]:
    """Metadata mínima para construir el UI de filtros en JS."""
    preguntas = list(
        encuesta.preguntas.prefetch_related('opciones', 'filas_matriz').order_by('orden', 'pk')
    )
    items = []
    for p in preguntas:
        items.append(
            {
                'id': p.pk,
                'orden': p.orden,
                'titulo': p.titulo,
                'tipo': p.tipo,
                'opciones': [{'id': o.pk, 'texto': o.texto} for o in p.opciones.all()],
                'filas': [{'id': f.pk, 'texto': f.texto} for f in p.filas_matriz.all()],
            }
        )
    escuelas = list(
        RespuestaEncuesta.objects.filter(encuesta=encuesta)
        .exclude(egresado__escuela='')
        .values_list('egresado__escuela', flat=True)
        .distinct()
        .order_by('egresado__escuela')
    )
    return {'preguntas': items, 'escuelas': escuelas}

