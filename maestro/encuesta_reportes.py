from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from django.db.models import Count, Min, Max, QuerySet
from django.utils import timezone

from .models import (
    Encuesta,
    FilaMatrizPregunta,
    OpcionPregunta,
    Pregunta,
    RespuestaEncuesta,
    RespuestaMatriz,
    RespuestaPregunta,
    RespuestaPreguntaCurso,
    RespuestaPreguntaOpcion,
)


def partes_fecha_hora_respuesta(value: Optional[datetime]) -> Tuple[str, str]:
    """Separa completada_en en (fecha YYYY-MM-DD, hora HH:MM:SS) zona local."""
    if value is None:
        return '', ''
    dt = timezone.localtime(value) if timezone.is_aware(value) else value
    return dt.strftime('%Y-%m-%d'), dt.strftime('%H:%M:%S')


@dataclass(frozen=True)
class ResumenEncuesta:
    total_respuestas: int
    fecha_min: Optional[datetime]
    fecha_max: Optional[datetime]


def resumen_encuesta(
    encuesta: Encuesta,
    respuestas_qs: Optional[QuerySet[RespuestaEncuesta]] = None,
) -> ResumenEncuesta:
    qs = respuestas_qs if respuestas_qs is not None else RespuestaEncuesta.objects.filter(encuesta=encuesta)
    agg = qs.aggregate(
        total=Count('pk'),
        fmin=Min('completada_en'),
        fmax=Max('completada_en'),
    )
    return ResumenEncuesta(
        total_respuestas=int(agg['total'] or 0),
        fecha_min=agg['fmin'],
        fecha_max=agg['fmax'],
    )


def _pct(count: int, total: int) -> float:
    if not total:
        return 0.0
    return round((count * 100.0) / float(total), 2)


def _respuestas_base(
    encuesta: Encuesta,
    respuestas_qs: Optional[QuerySet[RespuestaEncuesta]] = None,
) -> QuerySet[RespuestaEncuesta]:
    qs = respuestas_qs if respuestas_qs is not None else RespuestaEncuesta.objects.filter(encuesta=encuesta)
    return qs.select_related('egresado')  # egresado puede ser null (empleadores)


def resultados_por_pregunta(
    encuesta: Encuesta,
    respuestas_qs: Optional[QuerySet[RespuestaEncuesta]] = None,
) -> List[dict]:
    preguntas = list(encuesta.preguntas.all().order_by('orden', 'pk'))
    respuestas = respuestas_qs if respuestas_qs is not None else RespuestaEncuesta.objects.filter(encuesta=encuesta)
    total_respuestas = respuestas.count()

    # Selección única (RespuestaPregunta.opcion)
    conteo_unica = (
        RespuestaPregunta.objects.filter(respuesta_encuesta__in=respuestas)
        .exclude(opcion_id=None)
        .values('pregunta_id', 'opcion_id', 'opcion__texto')
        .annotate(count=Count('pk'))
    )
    unica_map: Dict[int, List[dict]] = {}
    for row in conteo_unica:
        pid = int(row['pregunta_id'])
        unica_map.setdefault(pid, []).append(
            {
                'opcion_id': int(row['opcion_id']),
                'texto': row['opcion__texto'],
                'count': int(row['count']),
            }
        )

    # Selección múltiple (RespuestaPreguntaOpcion)
    conteo_multiple = (
        RespuestaPreguntaOpcion.objects.filter(
            respuesta_pregunta__respuesta_encuesta__in=respuestas
        )
        .values(
            'respuesta_pregunta__pregunta_id',
            'opcion_id',
            'opcion__texto',
        )
        .annotate(count=Count('pk'))
    )
    multiple_map: Dict[int, List[dict]] = {}
    for row in conteo_multiple:
        pid = int(row['respuesta_pregunta__pregunta_id'])
        multiple_map.setdefault(pid, []).append(
            {
                'opcion_id': int(row['opcion_id']),
                'texto': row['opcion__texto'],
                'count': int(row['count']),
            }
        )

    conteo_cursos = (
        RespuestaPreguntaCurso.objects.filter(
            respuesta_pregunta__respuesta_encuesta__in=respuestas
        )
        .values(
            'respuesta_pregunta__pregunta_id',
            'clave',
            'etiqueta',
        )
        .annotate(count=Count('pk'))
    )
    cursos_map: Dict[int, List[dict]] = {}
    for row in conteo_cursos:
        pid = int(row['respuesta_pregunta__pregunta_id'])
        cursos_map.setdefault(pid, []).append(
            {
                'clave': row['clave'],
                'texto': row['etiqueta'],
                'count': int(row['count']),
            }
        )

    # Texto / entero / decimal
    rp_qs = (
        RespuestaPregunta.objects.filter(respuesta_encuesta__in=respuestas)
        .select_related('pregunta', 'respuesta_encuesta__egresado', 'opcion')
        .only(
            'pk',
            'pregunta_id',
            'valor_texto',
            'valor_entero',
            'valor_decimal',
            'opcion_id',
            'respuesta_encuesta_id',
            'respuesta_encuesta__completada_en',
            'respuesta_encuesta__egresado__dni',
            'respuesta_encuesta__egresado__apellido_paterno',
            'respuesta_encuesta__egresado__apellido_materno',
            'respuesta_encuesta__egresado__nombres',
            'respuesta_encuesta__egresado__escuela',
        )
    )
    texto_map: Dict[int, List[str]] = {}
    entero_map: Dict[int, List[int]] = {}
    decimal_map: Dict[int, List[Decimal]] = {}
    for rp in rp_qs:
        pid = rp.pregunta_id
        if rp.valor_texto:
            texto_map.setdefault(pid, []).append(rp.valor_texto)
        if rp.valor_entero is not None:
            entero_map.setdefault(pid, []).append(int(rp.valor_entero))
        if rp.valor_decimal is not None:
            decimal_map.setdefault(pid, []).append(rp.valor_decimal)

    # Matriz: RespuestaMatriz por fila y columna
    matriz_conteo = (
        RespuestaMatriz.objects.filter(respuesta_encuesta__in=respuestas)
        .values(
            'fila_id',
            'fila__pregunta_id',
            'fila__texto',
            'opcion_id',
            'opcion__texto',
        )
        .annotate(count=Count('pk'))
    )
    matriz_map: Dict[int, Dict[int, dict]] = {}
    for row in matriz_conteo:
        pid = int(row['fila__pregunta_id'])
        fila_id = int(row['fila_id'])
        matriz_map.setdefault(pid, {})
        fila_entry = matriz_map[pid].setdefault(
            fila_id,
            {'fila_id': fila_id, 'fila_texto': row['fila__texto'], 'columnas': []},
        )
        fila_entry['columnas'].append(
            {
                'opcion_id': int(row['opcion_id']),
                'texto': row['opcion__texto'],
                'count': int(row['count']),
            }
        )

    items: List[dict] = []
    for pregunta in preguntas:
        item: dict = {
            'pregunta': pregunta,
            'tipo': pregunta.tipo,
            'total_respuestas': total_respuestas,
        }
        if pregunta.tipo == Pregunta.TIPO_SELECCION_UNICA:
            filas = unica_map.get(pregunta.pk, [])
            filas.sort(key=lambda r: (-r['count'], r['texto']))
            for r in filas:
                r['pct'] = _pct(r['count'], total_respuestas)
            item['opciones'] = filas
        elif pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE:
            filas = multiple_map.get(pregunta.pk, [])
            filas.sort(key=lambda r: (-r['count'], r['texto']))
            for r in filas:
                r['pct'] = _pct(r['count'], total_respuestas)
            item['opciones'] = filas
        elif pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE_CURSOS:
            filas = cursos_map.get(pregunta.pk, [])
            filas.sort(key=lambda r: (-r['count'], r['texto']))
            for r in filas:
                r['pct'] = _pct(r['count'], total_respuestas)
            item['opciones'] = filas
        elif pregunta.tipo == Pregunta.TIPO_MATRIZ_SELECCION:
            filas = list(matriz_map.get(pregunta.pk, {}).values())
            filas.sort(key=lambda f: f['fila_id'])
            item['matriz_filas'] = filas
        elif pregunta.tipo in (Pregunta.TIPO_TEXTO_LARGO, Pregunta.TIPO_TEXTO_CORTO):
            respuestas = texto_map.get(pregunta.pk, [])
            item['respuestas'] = respuestas[:50]
            item['respuestas_total'] = len(respuestas)
        elif pregunta.tipo == Pregunta.TIPO_ENTERO:
            valores = entero_map.get(pregunta.pk, [])
            item['valores'] = valores[:50]
            item['valores_total'] = len(valores)
        elif pregunta.tipo == Pregunta.TIPO_DECIMAL:
            valores = decimal_map.get(pregunta.pk, [])
            item['valores'] = valores[:50]
            item['valores_total'] = len(valores)
        items.append(item)

    return items


def export_rows_por_respuesta(
    encuesta: Encuesta,
    respuestas_qs: Optional[QuerySet[RespuestaEncuesta]] = None,
) -> List[dict]:
    """Devuelve filas para Excel: una fila por RespuestaEncuesta, columnas por pregunta."""
    preguntas = list(encuesta.preguntas.all().order_by('orden', 'pk'))
    respuestas = list(_respuestas_base(encuesta, respuestas_qs=respuestas_qs).order_by('pk'))

    # Mapas rápidos
    rp_unica = (
        RespuestaPregunta.objects.filter(respuesta_encuesta__in=respuestas)
        .select_related('opcion')
        .values('respuesta_encuesta_id', 'pregunta_id', 'opcion__texto', 'valor_texto', 'valor_entero', 'valor_decimal')
    )
    unica_map: Dict[tuple, str] = {}
    for row in rp_unica:
        key = (int(row['respuesta_encuesta_id']), int(row['pregunta_id']))
        if row['opcion__texto']:
            unica_map[key] = row['opcion__texto']
        elif row['valor_texto']:
            unica_map[key] = row['valor_texto']
        elif row['valor_entero'] is not None:
            unica_map[key] = str(row['valor_entero'])
        elif row['valor_decimal'] is not None:
            unica_map[key] = str(row['valor_decimal'])
        else:
            unica_map[key] = ''

    rp_multiple = (
        RespuestaPreguntaOpcion.objects.filter(
            respuesta_pregunta__respuesta_encuesta__in=respuestas
        )
        .values(
            'respuesta_pregunta__respuesta_encuesta_id',
            'respuesta_pregunta__pregunta_id',
            'opcion__texto',
        )
    )
    multiple_map: Dict[tuple, List[str]] = {}
    for row in rp_multiple:
        key = (
            int(row['respuesta_pregunta__respuesta_encuesta_id']),
            int(row['respuesta_pregunta__pregunta_id']),
        )
        multiple_map.setdefault(key, []).append(row['opcion__texto'])

    rp_cursos = RespuestaPreguntaCurso.objects.filter(
        respuesta_pregunta__respuesta_encuesta__in=respuestas
    ).values(
        'respuesta_pregunta__respuesta_encuesta_id',
        'respuesta_pregunta__pregunta_id',
        'etiqueta',
    )
    cursos_map: Dict[tuple, List[str]] = {}
    for row in rp_cursos:
        key = (
            int(row['respuesta_pregunta__respuesta_encuesta_id']),
            int(row['respuesta_pregunta__pregunta_id']),
        )
        cursos_map.setdefault(key, []).append(row['etiqueta'])

    rm_qs = (
        RespuestaMatriz.objects.filter(respuesta_encuesta__in=respuestas)
        .select_related('fila', 'opcion')
        .values(
            'respuesta_encuesta_id',
            'fila__pregunta_id',
            'fila__texto',
            'opcion__texto',
        )
    )
    matriz_map: Dict[tuple, List[str]] = {}
    for row in rm_qs:
        key = (int(row['respuesta_encuesta_id']), int(row['fila__pregunta_id']))
        matriz_map.setdefault(key, []).append(
            f"{row['fila__texto']}={row['opcion__texto']}"
        )

    filas: List[dict] = []
    for re in respuestas:
        eg = re.egresado
        fecha_resp, hora_resp = partes_fecha_hora_respuesta(re.completada_en)
        base = {
            'respuesta_id': re.pk,
            'completada_en': re.completada_en,
            'fecha_respuesta': fecha_resp,
            'hora_respuesta': hora_resp,
            'dni': (eg.dni if eg else '') or (re.valor_validador or ''),
            'codigo': (eg.codigo if eg else '') or '',
            'apellido_paterno': (eg.apellido_paterno if eg else '') or '',
            'apellido_materno': (eg.apellido_materno if eg else '') or '',
            'nombres': (eg.nombres if eg else '') or '',
            'escuela': (eg.escuela if eg else '') or '',
            'validador': re.valor_validador or '',
        }
        for p in preguntas:
            key = (re.pk, p.pk)
            if p.tipo == Pregunta.TIPO_SELECCION_MULTIPLE:
                base[f'p_{p.pk}'] = '; '.join(sorted(multiple_map.get(key, [])))
            elif p.tipo == Pregunta.TIPO_SELECCION_MULTIPLE_CURSOS:
                base[f'p_{p.pk}'] = '; '.join(sorted(cursos_map.get(key, [])))
            elif p.tipo == Pregunta.TIPO_MATRIZ_SELECCION:
                base[f'p_{p.pk}'] = '; '.join(sorted(matriz_map.get(key, [])))
            else:
                base[f'p_{p.pk}'] = unica_map.get(key, '')
        filas.append(base)
    return filas


def excel_headers_preguntas(encuesta: Encuesta) -> List[dict]:
    return [
        {'pregunta': p, 'key': f'p_{p.pk}', 'label': f'#{p.orden} - {p.titulo}'}
        for p in encuesta.preguntas.all().order_by('orden', 'pk')
    ]

