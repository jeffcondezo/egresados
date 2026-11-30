"""Cálculo de indicadores institucionales (encuesta + SQL grado/egreso)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence, Set

from django.db.models import QuerySet

from .egresado_sqlserver import SQLServerLookupError, _coerce_str
from .models import (
    ConfiguracionLoginEgresado,
    Encuesta,
    IndicadorInstitucional,
    Pregunta,
    RespuestaEncuesta,
    RespuestaMatriz,
    RespuestaPregunta,
    RespuestaPreguntaOpcion,
)
from .reportes_filtros import ReporteFiltros, aplicar_filtros_respuestas
from .sqlserver import (
    ID_GRADO_TITULO,
    TBL_ALUMNOS_UNHEVAL,
    TBL_ESCUELA,
    TBL_FACULTAD,
    TBL_GRADO,
    TBL_SITUA_ALUM,
    fetch_all,
    normalizar_id_grado,
    sql_object,
)

_ALUMNOS = sql_object(TBL_ALUMNOS_UNHEVAL)
_ESCUELA = sql_object(TBL_ESCUELA)
_FACULTAD = sql_object(TBL_FACULTAD)
_SITUA = sql_object(TBL_SITUA_ALUM)
_GRADO = sql_object(TBL_GRADO)
_GRADO_LOTE = 400

LISTAR_ALUMNOS_PARA_INDICADOR_SQL = f"""
SELECT
    a.Codigo,
    a.Anio_Egre
FROM {_ALUMNOS} a
INNER JOIN {_ESCUELA} e
    ON a.Cod_Fac = e.Cod_Fac AND a.Cod_EAP = e.Cod_EAP AND a.Id_Gen = e.Id_Gen
LEFT JOIN {_FACULTAD} f ON a.Cod_Fac = f.Cod_Fac
LEFT JOIN {_SITUA} sa
    ON CAST(a.Id_Sit_Alum AS INT) = CAST(sa.Id_Sit_Alum AS INT)
WHERE CAST(a.Id_Sit_Alum AS INT) IN ({{situaciones_ph}})
  AND a.Anio_Egre IS NOT NULL
  AND CAST(a.Anio_Egre AS INT) >= ?
  AND CAST(a.Anio_Egre AS INT) <= ?
{{filtros_extra}}
"""


@dataclass(frozen=True)
class DesgloseFuente:
    encuesta_id: int
    encuesta_titulo: str
    pregunta_id: int
    pregunta_titulo: str
    numerador: int
    denominador: int
    valor: Optional[float]


@dataclass(frozen=True)
class ResultadoIndicador:
    indicador_id: int
    codigo: str
    nombre: str
    tipo: str
    valor: Optional[float]
    numerador: int
    denominador: int
    unidad: str
    error: str = ''
    desglose: List[DesgloseFuente] = field(default_factory=list)
    detalle_opciones: Dict[str, int] = field(default_factory=dict)


def _pct(parte: int, total: int) -> Optional[float]:
    if total <= 0:
        return None
    return round((parte * 100.0) / float(total), 2)


def _es_no_aplica(texto: str) -> bool:
    t = (texto or '').strip().lower()
    return t in {'no aplica', 'n/a', 'na', 'no aplicable'}


def _anios_default(filtros: ReporteFiltros) -> tuple[int, int]:
    config = ConfiguracionLoginEgresado.get_solo()
    desde = filtros.anio_desde or int(config.anio_egreso_desde or 2015)
    hasta = filtros.anio_hasta or max(date.today().year + 1, desde)
    if hasta < desde:
        hasta = desde
    return desde, hasta


def _respuestas_filtradas(
    encuesta_id: int,
    filtros: ReporteFiltros,
) -> QuerySet[RespuestaEncuesta]:
    encuesta = Encuesta.objects.filter(pk=encuesta_id).first()
    if not encuesta:
        return RespuestaEncuesta.objects.none()
    return aplicar_filtros_respuestas(encuesta, filtros)


def calcular_porcentaje_encuesta(
    indicador: IndicadorInstitucional,
    filtros: ReporteFiltros,
) -> ResultadoIndicador:
    positivas_ids = set(indicador.opciones_positivas.values_list('pk', flat=True))
    fuentes = list(
        indicador.fuentes.select_related('encuesta', 'pregunta').prefetch_related(
            'filas_matriz'
        )
    )
    if not fuentes:
        return ResultadoIndicador(
            indicador_id=indicador.pk,
            codigo=indicador.codigo or '',
            nombre=indicador.nombre,
            tipo=indicador.tipo,
            valor=None,
            numerador=0,
            denominador=0,
            unidad='%',
            error='El indicador no tiene fuentes de encuesta.',
        )
    if not positivas_ids:
        return ResultadoIndicador(
            indicador_id=indicador.pk,
            codigo=indicador.codigo or '',
            nombre=indicador.nombre,
            tipo=indicador.tipo,
            valor=None,
            numerador=0,
            denominador=0,
            unidad='%',
            error='Configure al menos una opción positiva.',
        )

    num_total = 0
    den_total = 0
    desglose: List[DesgloseFuente] = []
    detalle_opciones: Dict[str, int] = {}

    for fuente in fuentes:
        pregunta = fuente.pregunta
        resp_ids = list(
            _respuestas_filtradas(fuente.encuesta_id, filtros).values_list('pk', flat=True)
        )
        numerador = 0
        denominador = 0

        if pregunta.tipo == Pregunta.TIPO_MATRIZ_SELECCION:
            filas_ids = list(fuente.filas_matriz.values_list('pk', flat=True))
            qs = RespuestaMatriz.objects.filter(
                respuesta_encuesta_id__in=resp_ids,
                fila__pregunta_id=pregunta.pk,
            ).select_related('opcion')
            if filas_ids:
                qs = qs.filter(fila_id__in=filas_ids)
            for row in qs:
                texto = row.opcion.texto if row.opcion_id else ''
                if indicador.excluir_no_aplica and _es_no_aplica(texto):
                    continue
                denominador += 1
                detalle_opciones[texto] = detalle_opciones.get(texto, 0) + 1
                if row.opcion_id in positivas_ids:
                    numerador += 1
        elif pregunta.tipo == Pregunta.TIPO_SELECCION_UNICA:
            qs = RespuestaPregunta.objects.filter(
                respuesta_encuesta_id__in=resp_ids,
                pregunta_id=pregunta.pk,
                opcion_id__isnull=False,
            ).select_related('opcion')
            for row in qs:
                texto = row.opcion.texto
                if indicador.excluir_no_aplica and _es_no_aplica(texto):
                    continue
                denominador += 1
                detalle_opciones[texto] = detalle_opciones.get(texto, 0) + 1
                if row.opcion_id in positivas_ids:
                    numerador += 1
        elif pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE:
            rp_ids = list(
                RespuestaPregunta.objects.filter(
                    respuesta_encuesta_id__in=resp_ids,
                    pregunta_id=pregunta.pk,
                ).values_list('pk', flat=True)
            )
            denominador = len(rp_ids)
            if rp_ids:
                positivos_por_rp = set(
                    RespuestaPreguntaOpcion.objects.filter(
                        respuesta_pregunta_id__in=rp_ids,
                        opcion_id__in=positivas_ids,
                    ).values_list('respuesta_pregunta_id', flat=True)
                )
                numerador = len(positivos_por_rp)
                for row in RespuestaPreguntaOpcion.objects.filter(
                    respuesta_pregunta_id__in=rp_ids
                ).select_related('opcion'):
                    texto = row.opcion.texto
                    detalle_opciones[texto] = detalle_opciones.get(texto, 0) + 1
        else:
            desglose.append(
                DesgloseFuente(
                    encuesta_id=fuente.encuesta_id,
                    encuesta_titulo=fuente.encuesta.titulo,
                    pregunta_id=pregunta.pk,
                    pregunta_titulo=pregunta.titulo,
                    numerador=0,
                    denominador=0,
                    valor=None,
                )
            )
            continue

        num_total += numerador
        den_total += denominador
        desglose.append(
            DesgloseFuente(
                encuesta_id=fuente.encuesta_id,
                encuesta_titulo=fuente.encuesta.titulo,
                pregunta_id=pregunta.pk,
                pregunta_titulo=pregunta.titulo,
                numerador=numerador,
                denominador=denominador,
                valor=_pct(numerador, denominador),
            )
        )

    return ResultadoIndicador(
        indicador_id=indicador.pk,
        codigo=indicador.codigo or '',
        nombre=indicador.nombre,
        tipo=indicador.tipo,
        valor=_pct(num_total, den_total),
        numerador=num_total,
        denominador=den_total,
        unidad='%',
        desglose=desglose,
        detalle_opciones=detalle_opciones,
    )


def _fecha_a_anio(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return None if value.year <= 1900 else value.year
    if isinstance(value, date):
        return None if value.year <= 1900 else value.year
    texto = _coerce_str(value)
    if not texto:
        return None
    try:
        return int(float(texto[:4]))
    except (TypeError, ValueError):
        return None


def _listar_alumnos_anio_egreso(
    *,
    anio_desde: int,
    anio_hasta: int,
    filtros: ReporteFiltros,
) -> List[Dict[str, Any]]:
    config = ConfiguracionLoginEgresado.get_solo()
    situaciones_int: List[int] = []
    for raw in config.situaciones_como_texto():
        try:
            situaciones_int.append(int(raw))
        except (TypeError, ValueError):
            continue
    if not situaciones_int:
        return []

    extras: List[str] = []
    params: List[Any] = list(situaciones_int)
    params.extend([anio_desde, anio_hasta])
    if filtros.escuela:
        extras.append('AND LTRIM(RTRIM(CAST(e.Desc_EAP AS VARCHAR(180)))) = ?')
        params.append(filtros.escuela)
    elif filtros.facultad:
        extras.append('AND LTRIM(RTRIM(CAST(f.Desc_Facu AS VARCHAR(180)))) = ?')
        params.append(filtros.facultad)

    query = LISTAR_ALUMNOS_PARA_INDICADOR_SQL.format(
        situaciones_ph=', '.join('?' for _ in situaciones_int),
        filtros_extra='\n  '.join(extras),
    )
    try:
        rows = fetch_all(query, params)
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc

    resultado: List[Dict[str, Any]] = []
    vistos: Set[str] = set()
    for row in rows:
        codigo = _coerce_str(row[0])
        if not codigo or codigo.lower() in vistos:
            continue
        vistos.add(codigo.lower())
        try:
            anio = int(row[1])
        except (TypeError, ValueError):
            continue
        resultado.append({'codigo': codigo, 'anio_egreso': anio})
    return resultado


def _fechas_titulo_por_codigo(codigos: Sequence[str]) -> Dict[str, int]:
    unicos: List[str] = []
    vistos: Set[str] = set()
    for c in codigos:
        clave = _coerce_str(c)
        if clave and clave not in vistos:
            vistos.add(clave)
            unicos.append(clave)
    if not unicos:
        return {}

    query_base = f"""
SELECT g.Codigo, g.Id_Grado, g.Fech_Exp
FROM {_GRADO} g
WHERE CAST(g.Codigo AS VARCHAR(30)) IN ({{codigos_ph}})
"""
    mejores: Dict[str, int] = {}
    for i in range(0, len(unicos), _GRADO_LOTE):
        lote = unicos[i : i + _GRADO_LOTE]
        ph = ', '.join('?' for _ in lote)
        try:
            rows = fetch_all(query_base.format(codigos_ph=ph), list(lote))
        except Exception as exc:
            raise SQLServerLookupError(str(exc)) from exc
        for row in rows:
            if normalizar_id_grado(row[1]) != ID_GRADO_TITULO:
                continue
            anio = _fecha_a_anio(row[2])
            if anio is None:
                continue
            clave = _coerce_str(row[0]).lower()
            prev = mejores.get(clave)
            if prev is None or anio >= prev:
                mejores[clave] = anio
    return mejores


def calcular_sql_indicador(
    indicador: IndicadorInstitucional,
    filtros: ReporteFiltros,
) -> ResultadoIndicador:
    unidad = (
        'años'
        if indicador.tipo == IndicadorInstitucional.TIPO_TIEMPO_EGRESO_TITULO
        else '%'
    )
    anio_desde, anio_hasta = _anios_default(filtros)
    try:
        alumnos = _listar_alumnos_anio_egreso(
            anio_desde=anio_desde,
            anio_hasta=anio_hasta,
            filtros=filtros,
        )
        titulos = _fechas_titulo_por_codigo([a['codigo'] for a in alumnos])
    except SQLServerLookupError as exc:
        return ResultadoIndicador(
            indicador_id=indicador.pk,
            codigo=indicador.codigo or '',
            nombre=indicador.nombre,
            tipo=indicador.tipo,
            valor=None,
            numerador=0,
            denominador=0,
            unidad=unidad,
            error=str(exc) or 'No se pudo consultar SQL Server.',
        )

    if indicador.tipo == IndicadorInstitucional.TIPO_TIEMPO_EGRESO_TITULO:
        tiempos: List[float] = []
        for alumno in alumnos:
            anio_tit = titulos.get((alumno['codigo'] or '').lower())
            if anio_tit is None:
                continue
            tiempos.append(float(anio_tit - int(alumno['anio_egreso'])))
        valor = round(sum(tiempos) / len(tiempos), 2) if tiempos else None
        return ResultadoIndicador(
            indicador_id=indicador.pk,
            codigo=indicador.codigo or '',
            nombre=indicador.nombre,
            tipo=indicador.tipo,
            valor=valor,
            numerador=len(tiempos),
            denominador=len(tiempos),
            unidad='años',
        )

    con_titulo = 0
    en_plazo = 0
    for alumno in alumnos:
        anio_tit = titulos.get((alumno['codigo'] or '').lower())
        if anio_tit is None:
            continue
        con_titulo += 1
        if anio_tit <= int(alumno['anio_egreso']) + 2:
            en_plazo += 1
    return ResultadoIndicador(
        indicador_id=indicador.pk,
        codigo=indicador.codigo or '',
        nombre=indicador.nombre,
        tipo=indicador.tipo,
        valor=_pct(en_plazo, con_titulo),
        numerador=en_plazo,
        denominador=con_titulo,
        unidad='%',
    )


def calcular_indicador(
    indicador: IndicadorInstitucional,
    filtros: Optional[ReporteFiltros] = None,
) -> ResultadoIndicador:
    filtros = filtros or ReporteFiltros()
    if indicador.tipo == IndicadorInstitucional.TIPO_PORCENTAJE_ENCUESTA:
        return calcular_porcentaje_encuesta(indicador, filtros)
    if indicador.es_sql:
        return calcular_sql_indicador(indicador, filtros)
    return ResultadoIndicador(
        indicador_id=indicador.pk,
        codigo=indicador.codigo or '',
        nombre=indicador.nombre,
        tipo=indicador.tipo,
        valor=None,
        numerador=0,
        denominador=0,
        unidad='',
        error=f'Tipo de indicador no soportado: {indicador.tipo}',
    )


def explicacion_indicador(
    indicador: IndicadorInstitucional,
    resultado: ResultadoIndicador,
) -> Dict[str, Any]:
    """Texto, clasificación de opciones y datos de gráficos para la UI de detalle."""
    if indicador.tipo == IndicadorInstitucional.TIPO_PORCENTAJE_ENCUESTA:
        return _explicacion_encuesta(indicador, resultado)
    if indicador.tipo == IndicadorInstitucional.TIPO_TIEMPO_EGRESO_TITULO:
        return {
            'modo': 'sql_tiempo',
            'titulo': 'Qué estamos midiendo',
            'formula': (
                'Promedio de años = suma(año del título − año de egreso) '
                '/ cantidad de egresados con título registrado'
            ),
            'pasos': [
                'Se toman egresados del SQL Server en el rango de años filtrado.',
                'Se busca la fecha de expedición del grado título (Id_Grado = 02).',
                'Solo entran quienes tienen título; el resto no suma al promedio.',
                'El valor es el promedio de (año título − año egreso).',
            ],
            'kpi_valor_label': 'Tiempo promedio',
            'kpi_num_label': 'Con título (muestra)',
            'kpi_den_label': 'Con título (muestra)',
            'kpi_num_hint': 'Egresados con Fech_Exp de título',
            'kpi_den_hint': 'Misma base del promedio',
            'opciones': [],
            'positivas': [],
            'no_positivas': [],
            'excluidas': [],
            'chart_barras': {'labels': [], 'valores': [], 'colores': []},
            'chart_dona': {
                'labels': ['Con título en muestra'],
                'valores': [resultado.numerador],
                'colores': ['#2563eb'],
            },
        }
    if indicador.tipo == IndicadorInstitucional.TIPO_PCT_TITULO_2_ANIOS:
        return {
            'modo': 'sql_pct',
            'titulo': 'Qué estamos midiendo',
            'formula': (
                '% = egresados titulados en ≤ 2 años / egresados con título × 100'
            ),
            'pasos': [
                'Se toman egresados del SQL Server en el rango de años filtrado.',
                'Se busca Fech_Exp del grado título.',
                'Numerador: título con año ≤ año de egreso + 2.',
                'Denominador: todos los que tienen título (no los sin título).',
            ],
            'kpi_valor_label': 'Titulados a tiempo',
            'kpi_num_label': 'En ≤ 2 años',
            'kpi_den_label': 'Con título',
            'kpi_num_hint': 'Fech_Exp dentro de egreso + 2 años',
            'kpi_den_hint': 'Egresados con título registrado',
            'opciones': [],
            'positivas': [],
            'no_positivas': [],
            'excluidas': [],
            'chart_barras': {'labels': [], 'valores': [], 'colores': []},
            'chart_dona': {
                'labels': ['En ≤ 2 años', 'Tardíos (> 2 años)'],
                'valores': [
                    resultado.numerador,
                    max(0, resultado.denominador - resultado.numerador),
                ],
                'colores': ['#16a34a', '#f59e0b'],
            },
        }
    return {
        'modo': 'desconocido',
        'titulo': 'Indicador',
        'formula': '',
        'pasos': [],
        'kpi_valor_label': 'Valor',
        'kpi_num_label': 'Numerador',
        'kpi_den_label': 'Denominador',
        'kpi_num_hint': '',
        'kpi_den_hint': '',
        'opciones': [],
        'positivas': [],
        'no_positivas': [],
        'excluidas': [],
        'chart_barras': {'labels': [], 'valores': [], 'colores': []},
        'chart_dona': {'labels': [], 'valores': [], 'colores': []},
    }


def _explicacion_encuesta(
    indicador: IndicadorInstitucional,
    resultado: ResultadoIndicador,
) -> Dict[str, Any]:
    positivas_qs = list(indicador.opciones_positivas.order_by('orden', 'pk'))
    positivas_ids = {o.pk for o in positivas_qs}
    positivas_textos = [o.texto for o in positivas_qs]

    # Todas las opciones de las preguntas fuente (para etiquetar aunque cuenten 0)
    opciones_fuente: Dict[str, int] = {}
    for fuente in indicador.fuentes.select_related('pregunta').prefetch_related(
        'pregunta__opciones'
    ):
        for op in fuente.pregunta.opciones.all().order_by('orden', 'pk'):
            opciones_fuente.setdefault(op.texto, 0)
            if op.pk in positivas_ids and op.texto not in positivas_textos:
                positivas_textos.append(op.texto)

    conteos = dict(resultado.detalle_opciones or {})
    for texto in list(opciones_fuente.keys()) + positivas_textos:
        conteos.setdefault(texto, 0)
    for texto, count in (resultado.detalle_opciones or {}).items():
        conteos[texto] = count

    positivas_set = {_norm_opt(t) for t in positivas_textos}
    filas: List[Dict[str, Any]] = []
    excluidas_n = 0
    no_pos_n = 0
    for texto, count in sorted(conteos.items(), key=lambda x: (-x[1], x[0].lower())):
        if indicador.excluir_no_aplica and _es_no_aplica(texto):
            cat = 'excluida'
            excluidas_n += count
        elif _norm_opt(texto) in positivas_set:
            cat = 'positiva'
        else:
            cat = 'no_positiva'
            no_pos_n += count
        filas.append(
            {
                'texto': texto,
                'count': count,
                'categoria': cat,
                'pct_sobre_validas': _pct(count, resultado.denominador)
                if cat != 'excluida'
                else None,
            }
        )

    color_por_cat = {
        'positiva': '#16a34a',
        'no_positiva': '#dc2626',
        'excluida': '#94a3b8',
    }
    chart_barras = {
        'labels': [f['texto'] for f in filas],
        'valores': [f['count'] for f in filas],
        'colores': [color_por_cat[f['categoria']] for f in filas],
    }
    chart_dona = {
        'labels': ['Favorables (positivas)', 'No favorables', 'Excluidas (p. ej. No aplica)'],
        'valores': [resultado.numerador, no_pos_n, excluidas_n],
        'colores': ['#16a34a', '#dc2626', '#94a3b8'],
    }

    formula = (
        '% = respuestas en opciones positivas / respuestas válidas × 100'
    )
    pasos = [
        'Se reúnen las respuestas de la(s) pregunta(s) fuente (si hay varias, se suman).',
        'Cada respuesta (o celda de matriz) cuenta como una unidad.',
        (
            'Se excluyen del denominador las marcadas como «No aplica».'
            if indicador.excluir_no_aplica
            else 'Se incluyen todas las opciones en el denominador (también «No aplica»).'
        ),
        'El numerador solo suma las opciones que usted marcó como positivas.',
        'El resto de opciones válidas son no favorables (restan al porcentaje).',
    ]
    return {
        'modo': 'encuesta',
        'titulo': 'Qué estamos midiendo',
        'formula': formula,
        'pasos': pasos,
        'kpi_valor_label': 'Porcentaje favorable',
        'kpi_num_label': 'Favorables',
        'kpi_den_label': 'Válidas',
        'kpi_num_hint': 'Respuestas en opciones positivas',
        'kpi_den_hint': 'Respuestas válidas (sin excluidas)'
        if indicador.excluir_no_aplica
        else 'Todas las respuestas contadas',
        'opciones': filas,
        'positivas': positivas_textos,
        'no_positivas': [f['texto'] for f in filas if f['categoria'] == 'no_positiva'],
        'excluidas': [f['texto'] for f in filas if f['categoria'] == 'excluida'],
        'chart_barras': chart_barras,
        'chart_dona': chart_dona,
        'excluidas_count': excluidas_n,
        'no_positivas_count': no_pos_n,
    }


def _norm_opt(texto: str) -> str:
    return (texto or '').strip().lower()
