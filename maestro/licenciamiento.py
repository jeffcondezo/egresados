"""Reporte Excel de licenciamiento (padrón de egresados estilo TUNI/SIU)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence

from openpyxl import Workbook

from .egresado_sqlserver import SQLServerLookupError, _coerce_str
from .models import ConfiguracionLoginEgresado
from .reportes_filtros import ReporteFiltros
from .sqlserver import (
    TBL_ALUMNOS_UNHEVAL,
    TBL_ESCUELA,
    TBL_FACULTAD,
    TBL_PERSONA,
    TBL_SITUA_ALUM,
    fetch_all,
    sql_object,
)

_ALUMNOS = sql_object(TBL_ALUMNOS_UNHEVAL)
_PERSONA = sql_object(TBL_PERSONA)
_ESCUELA = sql_object(TBL_ESCUELA)
_FACULTAD = sql_object(TBL_FACULTAD)
_SITUA = sql_object(TBL_SITUA_ALUM)

HEADERS = [
    'APELLIDO PATERNO',
    'APELLIDO MATERNO',
    'NOMBRES',
    'SEXO',
    'TIPO DE DOCUMENTO',
    'N° DE DOCUMENTO DE IDENTIDAD',
    'DENOMINACIÓN DEL PROGRAMA DE EGRESO',
    'NIVEL DEL PROGRAMA DE EGRESO',
    'MODALIDAD DE ESTUDIOS',
    'CÓDIGO DEL LOCAL DE ESTUDIOS',
    'PERIODO DE EGRESO',
    'FECHA EGRESO',
    'PERIODO DE PRIMERA MATRICULA',
    'FECHA DE PRIMERA MATRICULA',
    'TOTAL DE CREDITOS APROBADOS',
    'NOTA PROMEDIO DEL EGRESADO',
    'COMENTARIOS',
]

# Campos sin fuente fiable en SQL → se dejan vacíos en el Excel.
CAMPOS_SIN_FUENTE = (
    'MODALIDAD DE ESTUDIOS',  # no hay campo de modalidad de estudios en alumnos/escuela
)

LISTAR_LICENCIAMIENTO_SQL = f"""
SELECT
    p.Paterno,
    p.Materno,
    p.Nombres,
    p.Id_Sexo,
    p.Id_Tip_Doc,
    p.DNI,
    e.Desc_EAP,
    e.Id_Niv_Acad,
    e.siu_local,
    a.Anio_Egre,
    a.Sem_Egre,
    a.Fech_Egre,
    a.Anio_Mat1,
    a.Sem_Mat1,
    a.Fech_Mat1,
    a.Cred_Fin,
    a.Cred,
    a.Prom_Fin,
    a.Codigo
FROM {_ALUMNOS} a
INNER JOIN {_PERSONA} p
    ON CAST(a.Codigo AS VARCHAR(30)) = CAST(p.Codigo AS VARCHAR(30))
LEFT JOIN {_ESCUELA} e
    ON a.Cod_Fac = e.Cod_Fac AND a.Cod_EAP = e.Cod_EAP AND a.Id_Gen = e.Id_Gen
LEFT JOIN {_FACULTAD} f ON a.Cod_Fac = f.Cod_Fac
LEFT JOIN {_SITUA} sa
    ON CAST(a.Id_Sit_Alum AS INT) = CAST(sa.Id_Sit_Alum AS INT)
WHERE CAST(a.Id_Sit_Alum AS INT) IN ({{situaciones_ph}})
  AND a.Anio_Egre IS NOT NULL
  AND CAST(a.Anio_Egre AS INT) >= ?
  AND CAST(a.Anio_Egre AS INT) <= ?
{{filtros_extra}}
ORDER BY e.Desc_EAP, p.Paterno, p.Materno, p.Nombres
"""


def _map_sexo(value: Any) -> str:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return ''
    if n == 1:
        return 'MASCULINO'
    if n == 2:
        return 'FEMENINO'
    return ''


def _map_tipo_doc(value: Any) -> str:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return ''
    # Catálogo local frecuente: 1 = DNI. Otros quedan vacíos si no hay leyenda.
    if n == 1:
        return 'DNI'
    return ''


def _map_nivel(value: Any) -> str:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return ''
    # Convención UNHEVAL frecuente: 1 = pregrado.
    if n == 1:
        return 'PREGRADO'
    if n in (2, 3):
        return 'POSGRADO'
    return ''


def _periodo(anio: Any, sem: Any) -> str:
    try:
        a = int(float(str(anio).strip()[:4]))
    except (TypeError, ValueError):
        return ''
    s_raw = str(sem or '').strip()
    s = ''
    try:
        si = int(float(s_raw[:1] if s_raw and s_raw[0].isdigit() else s_raw))
        if si == 1:
            s = 'I'
        elif si == 2:
            s = 'II'
    except (TypeError, ValueError):
        if s_raw.upper() in {'I', 'II'}:
            s = s_raw.upper()
    if not s:
        return str(a)
    return f'{a} - {s}'


def _fmt_fecha(value: Any) -> str:
    if value is None or value == '' or value == 0 or value == '0':
        return ''
    if isinstance(value, datetime):
        if value.year <= 1900:
            return ''
        return value.strftime('%d-%m-%Y')
    if isinstance(value, date):
        if value.year <= 1900:
            return ''
        return value.strftime('%d-%m-%Y')
    texto = _coerce_str(value)
    if not texto:
        return ''
    # Intentar ISO / SQL
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y'):
        try:
            return datetime.strptime(texto[:19], fmt).strftime('%d-%m-%Y')
        except ValueError:
            continue
    return ''


def _num_o_vacio(value: Any) -> Any:
    if value is None or value == '':
        return ''
    try:
        n = float(value)
    except (TypeError, ValueError):
        return ''
    if n == 0:
        return ''
    if n.is_integer():
        return int(n)
    return round(n, 2)


def _local_estudios(siu_local: Any) -> str:
    texto = _coerce_str(siu_local).upper()
    if texto.startswith('SL') and len(texto) <= 6:
        return texto
    return ''


def _anios_default(filtros: ReporteFiltros) -> tuple[int, int]:
    config = ConfiguracionLoginEgresado.get_solo()
    desde = filtros.anio_desde or int(config.anio_egreso_desde or 2015)
    hasta = filtros.anio_hasta or max(date.today().year + 1, desde)
    if hasta < desde:
        hasta = desde
    return desde, hasta


def consultar_filas_licenciamiento(filtros: Optional[ReporteFiltros] = None) -> List[Dict[str, Any]]:
    filtros = filtros or ReporteFiltros()
    config = ConfiguracionLoginEgresado.get_solo()
    situaciones: List[int] = []
    for raw in config.situaciones_como_texto():
        try:
            situaciones.append(int(raw))
        except (TypeError, ValueError):
            continue
    if not situaciones:
        raise SQLServerLookupError('No hay situaciones de egreso configuradas.')

    anio_desde, anio_hasta = _anios_default(filtros)
    extras: List[str] = []
    params: List[Any] = list(situaciones)
    params.extend([anio_desde, anio_hasta])
    if filtros.escuela:
        extras.append('AND LTRIM(RTRIM(CAST(e.Desc_EAP AS VARCHAR(180)))) = ?')
        params.append(filtros.escuela)
    elif filtros.facultad:
        extras.append('AND LTRIM(RTRIM(CAST(f.Desc_Facu AS VARCHAR(180)))) = ?')
        params.append(filtros.facultad)

    query = LISTAR_LICENCIAMIENTO_SQL.format(
        situaciones_ph=', '.join('?' for _ in situaciones),
        filtros_extra='\n  '.join(extras),
    )
    try:
        rows = fetch_all(query, params)
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc

    out: List[Dict[str, Any]] = []
    vistos: set[str] = set()
    for row in rows:
        codigo = _coerce_str(row[18]).lower()
        if codigo and codigo in vistos:
            continue
        if codigo:
            vistos.add(codigo)
        cred = _num_o_vacio(row[15])
        if cred == '':
            cred = _num_o_vacio(row[16])
        out.append(
            {
                'APELLIDO PATERNO': _coerce_str(row[0]).upper(),
                'APELLIDO MATERNO': _coerce_str(row[1]).upper(),
                'NOMBRES': _coerce_str(row[2]).upper(),
                'SEXO': _map_sexo(row[3]),
                'TIPO DE DOCUMENTO': _map_tipo_doc(row[4]),
                'N° DE DOCUMENTO DE IDENTIDAD': _coerce_str(row[5]),
                'DENOMINACIÓN DEL PROGRAMA DE EGRESO': _coerce_str(row[6]).upper(),
                'NIVEL DEL PROGRAMA DE EGRESO': _map_nivel(row[7]),
                'MODALIDAD DE ESTUDIOS': '',  # sin fuente fiable
                'CÓDIGO DEL LOCAL DE ESTUDIOS': _local_estudios(row[8]),
                'PERIODO DE EGRESO': _periodo(row[9], row[10]),
                'FECHA EGRESO': _fmt_fecha(row[11]),
                'PERIODO DE PRIMERA MATRICULA': _periodo(row[12], row[13]),
                'FECHA DE PRIMERA MATRICULA': _fmt_fecha(row[14]),
                'TOTAL DE CREDITOS APROBADOS': cred,
                'NOTA PROMEDIO DEL EGRESADO': _num_o_vacio(row[17]),
                'COMENTARIOS': '',
            }
        )
    return out


def filas_a_workbook(filas: Sequence[Dict[str, Any]]) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = 'Egresados'
    ws.append(list(HEADERS))
    for fila in filas:
        ws.append([fila.get(h, '') for h in HEADERS])
    return wb


def construir_excel_licenciamiento(filtros: Optional[ReporteFiltros] = None) -> Workbook:
    filas = consultar_filas_licenciamiento(filtros)
    return filas_a_workbook(filas)
