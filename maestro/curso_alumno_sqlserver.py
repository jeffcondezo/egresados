"""Cursos llevados por un alumno, consultados desde SQL Server."""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .egresado_sqlserver import SQLServerLookupError
from .models import Egresado, EgresadoTrayectoria, Encuesta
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

LISTAR_CURSOS_POR_TRAYECTORIA_SQL = f"""
SELECT DISTINCT
    Cod_Fac,
    Cod_EAP,
    Desc_Curso,
    Anio_Acad
FROM {sql_object(TBL_CURSO_ALUMNO)}
WHERE LTRIM(RTRIM(CAST(Codigo AS VARCHAR(30)))) = ?
  AND LTRIM(RTRIM(CAST(Id_Gen AS VARCHAR(10)))) = ?
  AND LTRIM(RTRIM(CAST(Cod_Fac AS VARCHAR(10)))) = ?
  AND LTRIM(RTRIM(CAST(Cod_EAP AS VARCHAR(10)))) = ?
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


def _rows_a_cursos(rows: Sequence[Sequence[Any]]) -> List[Dict[str, Any]]:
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


def listar_cursos_por_codigo(codigo: str) -> List[Dict[str, Any]]:
    codigo_limpio = _coerce_str(codigo)
    if not codigo_limpio:
        return []

    try:
        rows = fetch_all(LISTAR_CURSOS_SQL, [codigo_limpio])
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc

    return _rows_a_cursos(rows)


def listar_cursos_por_filtro(
    *,
    codigo: str,
    id_gen: str = '',
    cod_fac: str = '',
    cod_eap: str = '',
) -> List[Dict[str, Any]]:
    """
    Lista cursos del alumno. Si hay Id_Gen + Cod_Fac + Cod_EAP, filtra por
    trayectoria completa; si falta alguno, cae al filtro solo por código.
    """
    codigo_limpio = _coerce_str(codigo)
    if not codigo_limpio:
        return []

    id_gen_limpio = _coerce_str(id_gen)
    cod_fac_limpio = _coerce_str(cod_fac)
    cod_eap_limpio = _coerce_str(cod_eap)
    usar_trayectoria = bool(id_gen_limpio and cod_fac_limpio and cod_eap_limpio)

    try:
        if usar_trayectoria:
            rows = fetch_all(
                LISTAR_CURSOS_POR_TRAYECTORIA_SQL,
                [codigo_limpio, id_gen_limpio, cod_fac_limpio, cod_eap_limpio],
            )
        else:
            rows = fetch_all(LISTAR_CURSOS_SQL, [codigo_limpio])
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc

    return _rows_a_cursos(rows)


def _perfil_desde_trayectoria(trayectoria: EgresadoTrayectoria) -> dict:
    return {
        'nivel_academico': trayectoria.nivel_academico,
        'escuela': trayectoria.escuela,
        'tipo_posgrado': trayectoria.tipo_posgrado,
        'programa_posgrado': trayectoria.programa_posgrado,
    }


def trayectorias_para_cursos_encuesta(
    egresado: Egresado,
    encuesta: Encuesta,
) -> List[EgresadoTrayectoria]:
    """
    Trayectorias del egresado alineadas al nivel de la encuesta
    (pregrado → pregrado, posgrado → posgrado). Si la audiencia acota
    carreras/programas, prioriza las que cumplen esa audiencia.
    """
    from .egresado_trayectorias import asegurar_trayectorias_desde_perfil_plano

    asegurar_trayectorias_desde_perfil_plano(egresado)

    nivel = encuesta.nivel
    if nivel == Encuesta.NIVEL_POSGRADO:
        candidatas = list(
            egresado.trayectorias.filter(
                nivel_academico=Egresado.NIVEL_ACADEMICO_POSGRADO
            )
        )
    else:
        candidatas = list(
            egresado.trayectorias.filter(
                nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO
            )
        )

    if not candidatas:
        candidatas = list(egresado.trayectorias.all())

    if not candidatas:
        return []

    matching = [
        t
        for t in candidatas
        if encuesta._cumple_audiencia_perfil(_perfil_desde_trayectoria(t))
    ]
    return matching or candidatas


def opciones_cursos_para_egresado(
    egresado: Egresado,
    encuesta: Optional[Encuesta] = None,
) -> Tuple[List[Dict[str, Any]], bool]:
    """
    Cursos del egresado según la(s) trayectoria(s) del nivel de la encuesta,
    más la opción «Ninguno».
    """
    try:
        if encuesta is not None:
            trayectorias = trayectorias_para_cursos_encuesta(egresado, encuesta)
            cursos: List[Dict[str, Any]] = []
            claves: set[str] = set()
            for trayectoria in trayectorias:
                codigo = _coerce_str(trayectoria.codigo) or _coerce_str(egresado.codigo)
                for curso in listar_cursos_por_filtro(
                    codigo=codigo,
                    id_gen=trayectoria.id_gen,
                    cod_fac=trayectoria.cod_fac,
                    cod_eap=trayectoria.cod_eap,
                ):
                    if curso['clave'] in claves:
                        continue
                    claves.add(curso['clave'])
                    cursos.append(curso)
            if not trayectorias:
                cursos = listar_cursos_por_filtro(codigo=egresado.codigo or '')
        else:
            cursos = listar_cursos_por_codigo(egresado.codigo or '')
    except SQLServerLookupError:
        return [opcion_ninguno()], False
    return [*cursos, opcion_ninguno()], True


def opciones_cursos_para_codigo(codigo: str) -> Tuple[List[Dict[str, Any]], bool]:
    """Compatibilidad: cursos solo por código + Ninguno."""
    try:
        cursos = listar_cursos_por_codigo(codigo)
    except SQLServerLookupError:
        return [opcion_ninguno()], False
    return [*cursos, opcion_ninguno()], True
