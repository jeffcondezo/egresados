from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional

from django.db.models import QuerySet
from django.utils.dateparse import parse_date

from .models import (
    Encuesta,
    ProgramaAcademico,
    RespuestaEncuesta,
    RespuestaMatriz,
    RespuestaPregunta,
    RespuestaPreguntaOpcion,
)


@dataclass(frozen=True)
class ReporteFiltros:
    facultad: str = ''
    programa: str = ''  # valor UI: "cod_fac|cod_eap" o nombre legado
    escuela: str = ''  # nombre de programa/escuela resuelto (filtro egresado.escuela)
    anio_desde: Optional[int] = None
    anio_hasta: Optional[int] = None
    # Compatibilidad: fechas de completado (si llegan como YYYY-MM-DD)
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


def _parse_anio_o_fecha(raw: Any) -> tuple[Optional[int], Optional[datetime], Optional[datetime]]:
    """
    Acepta año (2021) o fecha (2021-03-15).
    Devuelve (anio, fecha_inicio_dia, fecha_fin_dia) según el caso.
    """
    texto = str(raw or '').strip()
    if not texto:
        return None, None, None
    if texto.isdigit() and len(texto) == 4:
        anio = int(texto)
        return anio, None, None
    d = parse_date(texto)
    if d:
        return (
            None,
            datetime(d.year, d.month, d.day, 0, 0, 0),
            datetime(d.year, d.month, d.day, 23, 59, 59),
        )
    return None, None, None


def resolver_escuela_desde_programa(programa: str) -> str:
    """Resuelve el nombre de escuela/programa desde el value del select o un nombre plano."""
    valor = (programa or '').strip()
    if not valor:
        return ''
    if '|' in valor:
        cod_fac, cod_eap = valor.split('|', 1)
        prog = (
            ProgramaAcademico.objects.filter(
                activo=True,
                cod_fac=cod_fac.strip(),
                cod_eap=cod_eap.strip(),
            )
            .order_by('pk')
            .first()
        )
        if prog:
            return (prog.nombre or '').strip()
        return ''
    return valor


def normalizar_params(params: Any) -> ReporteFiltros:
    facultad = (params.get('facultad') or '').strip()
    programa = (params.get('programa') or '').strip()
    escuela_raw = (params.get('escuela') or '').strip()

    escuela = resolver_escuela_desde_programa(programa) if programa else ''
    if not escuela and escuela_raw:
        # Legado: filtro directo por escuela/programa
        escuela = escuela_raw
        if not programa:
            programa = escuela_raw

    anio_desde = None
    anio_hasta = None
    fecha_desde = None
    fecha_hasta = None

    a_desde, f_desde_ini, _f_desde_fin = _parse_anio_o_fecha(params.get('desde'))
    a_hasta, _f_hasta_ini, f_hasta_fin = _parse_anio_o_fecha(params.get('hasta'))
    if a_desde is not None:
        anio_desde = a_desde
    elif f_desde_ini is not None:
        fecha_desde = f_desde_ini
    if a_hasta is not None:
        anio_hasta = a_hasta
    elif f_hasta_fin is not None:
        fecha_hasta = f_hasta_fin

    pregunta_id = _parse_int(params.get('pregunta'))
    tipo = (params.get('tipo') or '').strip()
    opcion_id = _parse_int(params.get('opcion'))
    contiene = (params.get('contiene') or '').strip()
    fila_id = _parse_int(params.get('fila'))
    matriz_opcion_id = _parse_int(params.get('matriz_opcion'))

    return ReporteFiltros(
        facultad=facultad,
        programa=programa,
        escuela=escuela,
        anio_desde=anio_desde,
        anio_hasta=anio_hasta,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        pregunta_id=pregunta_id,
        tipo=tipo,
        opcion_id=opcion_id,
        contiene=contiene,
        fila_id=fila_id,
        matriz_opcion_id=matriz_opcion_id,
    )


def aplicar_filtros_egresado_qs(qs: QuerySet, filtros: ReporteFiltros) -> QuerySet:
    """Filtros por perfil del egresado (facultad, programa/escuela, año de egreso)."""
    if filtros.facultad:
        qs = qs.filter(facultad=filtros.facultad)
    if filtros.escuela:
        qs = qs.filter(escuela=filtros.escuela)
    if filtros.anio_desde is not None:
        qs = qs.filter(anio_egreso__gte=filtros.anio_desde)
    if filtros.anio_hasta is not None:
        qs = qs.filter(anio_egreso__lte=filtros.anio_hasta)
    return qs


def aplicar_filtros_respuestas(
    encuesta: Encuesta,
    filtros: ReporteFiltros,
) -> QuerySet[RespuestaEncuesta]:
    qs = RespuestaEncuesta.objects.filter(encuesta=encuesta).select_related('egresado')

    if filtros.facultad:
        qs = qs.filter(egresado__facultad=filtros.facultad)
    if filtros.escuela:
        qs = qs.filter(egresado__escuela=filtros.escuela)
    if filtros.anio_desde is not None:
        qs = qs.filter(egresado__anio_egreso__gte=filtros.anio_desde)
    if filtros.anio_hasta is not None:
        qs = qs.filter(egresado__anio_egreso__lte=filtros.anio_hasta)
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


def _catalogo_desde_pares_facultad_escuela(
    pares: List[tuple[str, str]],
) -> Dict[str, List[dict]]:
    """Arma facultad → programas a partir de (facultad, escuela) reales."""
    catalogo: Dict[str, List[dict]] = {}
    vistos: Dict[str, set] = {}
    for fac_raw, esc_raw in pares:
        facultad = (fac_raw or '').strip() or 'Sin facultad'
        escuela = (esc_raw or '').strip()
        if not escuela:
            continue
        usados = vistos.setdefault(facultad, set())
        if escuela in usados:
            continue
        usados.add(escuela)
        catalogo.setdefault(facultad, []).append(
            {
                'nombre': escuela,
                # value = nombre de escuela: el filtro usa egresado.escuela
                'value': escuela,
                'cod_fac': '',
                'cod_eap': '',
            }
        )
    for programas in catalogo.values():
        programas.sort(key=lambda p: p['nombre'].lower())
    return dict(sorted(catalogo.items(), key=lambda item: item[0].lower()))


def catalogo_desde_respuestas(encuesta: Encuesta) -> Dict[str, List[dict]]:
    """Solo facultades/programas con al menos una encuesta rellenada."""
    pares = list(
        RespuestaEncuesta.objects.filter(encuesta=encuesta)
        .values_list('egresado__facultad', 'egresado__escuela')
        .distinct()
    )
    return _catalogo_desde_pares_facultad_escuela(pares)


def catalogo_desde_elegibles(encuesta: Encuesta) -> Dict[str, List[dict]]:
    """Facultades/programas de egresados elegibles (útil en pendientes)."""
    from .encuesta_asistencia import egresados_elegibles

    pares = [
        (egresado.facultad or '', egresado.escuela or '')
        for egresado in egresados_elegibles(encuesta)
    ]
    return _catalogo_desde_pares_facultad_escuela(pares)


def anios_desde_respuestas(encuesta: Encuesta) -> List[int]:
    valores = (
        RespuestaEncuesta.objects.filter(encuesta=encuesta)
        .exclude(egresado__anio_egreso__isnull=True)
        .values_list('egresado__anio_egreso', flat=True)
        .distinct()
    )
    anios = sorted({int(a) for a in valores if a is not None}, reverse=True)
    return anios


def anios_desde_elegibles(encuesta: Encuesta) -> List[int]:
    from .encuesta_asistencia import egresados_elegibles

    anios = sorted(
        {
            int(egresado.anio_egreso)
            for egresado in egresados_elegibles(encuesta)
            if egresado.anio_egreso
        },
        reverse=True,
    )
    return anios


def metadata_preguntas(
    encuesta: Encuesta,
    *,
    origen_catalogo: str = 'respuestas',
) -> Dict[str, Any]:
    """
    Metadata para UI de filtros.
    origen_catalogo:
      - 'respuestas': solo quienes ya rellenaron (reporte por pregunta / completados)
      - 'elegibles': audiencia elegible (pendientes)
    """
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
    if origen_catalogo == 'elegibles':
        catalogo = catalogo_desde_elegibles(encuesta)
        anios = anios_desde_elegibles(encuesta)
    else:
        catalogo = catalogo_desde_respuestas(encuesta)
        anios = anios_desde_respuestas(encuesta)
    return {
        'preguntas': items,
        'escuelas': escuelas,
        'catalogo': catalogo,
        'anios': anios,
    }
