"""Cursos llevados por un alumno, consultados desde SQL Server."""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Tuple

from .egresado_sqlserver import SQLServerLookupError
from .sqlserver import TBL_CURSO_ALUMNO, fetch_all, sql_object

NINGUNO_CLAVE = '__ninguno__'
NINGUNO_ETIQUETA = 'Ninguno'

LISTAR_CURSOS_SQL = f"""
SELECT DISTINCT
    Cod_Fac,
    Cod_EAP,
    Desc_Curso,
    Anio_Acad
FROM {sql_object(TBL_CURSO_ALUMNO)}
WHERE LTRIM(RTRIM(CAST(Codigo AS VARCHAR(30)))) = ?
ORDER BY Anio_Acad DESC, Desc_Curso
"""


def _coerce_str(value: Any) -> str:
    if value is None or str(value).strip().upper() == 'NULL':
        return ''
    return str(value).strip()


def _clave_curso(cod_fac: str, cod_eap: str, curso: str, anio: str) -> str:
    fuente = '|'.join((cod_fac, cod_eap, curso.upper(), anio))
    return hashlib.sha256(fuente.encode('utf-8')).hexdigest()


def opcion_ninguno() -> Dict[str, Any]:
    return {
        'clave': NINGUNO_CLAVE,
        'etiqueta': NINGUNO_ETIQUETA,
        'es_ninguno': True,
    }


def listar_cursos_por_codigo(codigo: str) -> List[Dict[str, Any]]:
    codigo_limpio = _coerce_str(codigo)
    if not codigo_limpio:
        return []

    try:
        rows = fetch_all(LISTAR_CURSOS_SQL, [codigo_limpio])
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc

    cursos: List[Dict[str, Any]] = []
    claves_vistas: set[str] = set()
    for row in rows:
        cod_fac = _coerce_str(row[0])
        cod_eap = _coerce_str(row[1])
        nombre = _coerce_str(row[2])
        anio = _coerce_str(row[3])
        if not nombre:
            continue
        clave = _clave_curso(cod_fac, cod_eap, nombre, anio)
        if clave in claves_vistas:
            continue
        claves_vistas.add(clave)
        etiqueta = f'{nombre} ({anio})' if anio else nombre
        cursos.append(
            {
                'clave': clave,
                'etiqueta': etiqueta,
                'es_ninguno': False,
            }
        )
    return cursos


def opciones_cursos_para_codigo(codigo: str) -> Tuple[List[Dict[str, Any]], bool]:
    """Devuelve cursos más Ninguno y si SQL Server estuvo disponible."""
    try:
        cursos = listar_cursos_por_codigo(codigo)
    except SQLServerLookupError:
        return [opcion_ninguno()], False
    return [*cursos, opcion_ninguno()], True
