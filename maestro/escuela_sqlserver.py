"""Sincronización de programas académicos desde dbo.Escuela (SQL Server)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from django.utils import timezone

from .egresado_sqlserver import SQLServerLookupError
from .models import Gestor, ProgramaAcademico, SincronizacionEscuelas
from .sqlserver import TBL_ESCUELA, TBL_FACULTAD, fetch_all, sql_object

LISTAR_ESCUELAS_SQL = f"""
SELECT
    e.Cod_Fac,
    e.Cod_EAP,
    e.Desc_EAP,
    e.Id_Niv_Acad,
    f.Desc_Facu
FROM {sql_object(TBL_ESCUELA)} e
LEFT JOIN {sql_object(TBL_FACULTAD)} f ON e.Cod_Fac = f.Cod_Fac
WHERE e.Id_Sede = '1'
  AND e.flg_Activo = '1'
  AND CAST(e.Id_Niv_Acad AS VARCHAR(5)) IN ('1', '3', '5')
ORDER BY e.Id_Niv_Acad, e.Desc_EAP
"""

COLUMNAS_ESCUELA_SQL = ['Cod_Fac', 'Cod_EAP', 'Desc_EAP', 'Id_Niv_Acad', 'Desc_Facu']


@dataclass(frozen=True)
class ResultadoSincronizacionEscuelas:
    creados: int = 0
    actualizados: int = 0
    desactivados: int = 0
    total: int = 0


def _coerce_str(value: Any) -> str:
    if value is None or str(value).strip().upper() == 'NULL':
        return ''
    return str(value).strip()


def _row_to_dict(columns: Sequence[str], row: Sequence[Any]) -> Dict[str, Any]:
    return {col: row[idx] for idx, col in enumerate(columns)}


def mapear_fila_escuela_sql(datos: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Mapea una fila de dbo.Escuela a campos de ProgramaAcademico."""
    cod_fac = _coerce_str(datos.get('Cod_Fac'))
    cod_eap = _coerce_str(datos.get('Cod_EAP'))
    nombre = _coerce_str(datos.get('Desc_EAP'))
    id_niv_acad = _coerce_str(datos.get('Id_Niv_Acad'))

    if not cod_fac or not cod_eap or not nombre:
        return None

    if id_niv_acad == '1':
        nivel = ProgramaAcademico.NIVEL_PREGRADO
        tipo_posgrado = ''
    elif id_niv_acad == '3':
        nivel = ProgramaAcademico.NIVEL_POSGRADO
        if 'DOCTORADO' in nombre.upper():
            tipo_posgrado = ProgramaAcademico.TIPO_DOCTORADO
        else:
            tipo_posgrado = ProgramaAcademico.TIPO_MAESTRIA
    elif id_niv_acad == '5':
        nivel = ProgramaAcademico.NIVEL_POSGRADO
        tipo_posgrado = ProgramaAcademico.TIPO_SEGUNDAS_ESPECIALIDADES
    else:
        return None

    return {
        'nivel': nivel,
        'tipo_posgrado': tipo_posgrado,
        'cod_fac': cod_fac,
        'cod_eap': cod_eap,
        'nombre': nombre,
        'facultad': _coerce_str(datos.get('Desc_Facu')),
        'id_niv_acad': id_niv_acad,
        'activo': True,
    }


def listar_escuelas_sql() -> List[Dict[str, Any]]:
    try:
        rows = fetch_all(LISTAR_ESCUELAS_SQL)
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc

    resultado: List[Dict[str, Any]] = []
    for row in rows:
        datos = _row_to_dict(COLUMNAS_ESCUELA_SQL, row)
        mapeado = mapear_fila_escuela_sql(datos)
        if mapeado:
            resultado.append(mapeado)
    return resultado


def sincronizar_programas_academicos(
    *,
    gestor: Optional[Gestor] = None,
) -> ResultadoSincronizacionEscuelas:
    filas = listar_escuelas_sql()
    claves_sql: set[Tuple[str, str]] = set()
    creados = 0
    actualizados = 0

    for orden, fila in enumerate(filas):
        clave = (fila['cod_fac'], fila['cod_eap'])
        claves_sql.add(clave)
        defaults = {**fila, 'orden': orden}

        try:
            programa = ProgramaAcademico.objects.get(
                cod_fac=fila['cod_fac'],
                cod_eap=fila['cod_eap'],
            )
            cambios = any(
                getattr(programa, campo) != valor
                for campo, valor in defaults.items()
            )
            if cambios:
                for campo, valor in defaults.items():
                    setattr(programa, campo, valor)
                programa.save()
                actualizados += 1
        except ProgramaAcademico.DoesNotExist:
            ProgramaAcademico.objects.create(**defaults)
            creados += 1

    desactivados = 0
    for programa in ProgramaAcademico.objects.filter(activo=True):
        if (programa.cod_fac, programa.cod_eap) not in claves_sql:
            programa.activo = False
            programa.save(update_fields=['activo', 'actualizado_en'])
            desactivados += 1

    total = ProgramaAcademico.objects.filter(activo=True).count()
    estado = SincronizacionEscuelas.get_solo()
    estado.actualizado_en = timezone.now()
    estado.actualizado_por = gestor
    estado.total_programas = total
    estado.save()

    return ResultadoSincronizacionEscuelas(
        creados=creados,
        actualizados=actualizados,
        desactivados=desactivados,
        total=total,
    )
