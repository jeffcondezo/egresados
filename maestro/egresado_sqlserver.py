"""Búsqueda y alta de egresados desde SQL Server."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence

from django.db import IntegrityError

from .models import (
    ConfiguracionLoginEgresado,
    Egresado,
    EgresadoTrayectoria,
    ProgramaAcademico,
)
from .sqlserver import (
    TBL_ALUMNOS_UNHEVAL,
    TBL_ESCUELA,
    TBL_FACULTAD,
    TBL_PERSONA,
    TBL_SITUA_ALUM,
    fetch_all,
    fetch_one,
    get_sqlserver_connection,
    sql_object,
)
from .utils import normalize_dni

# Nombres calificados por esquema (dbo.Persona, etc.). Se resuelven una vez al
# importar el módulo a partir del catálogo central de maestro/sqlserver.py.
_PERSONA = sql_object(TBL_PERSONA)
_ALUMNOS = sql_object(TBL_ALUMNOS_UNHEVAL)
_SITUA_ALUM = sql_object(TBL_SITUA_ALUM)
_ESCUELA = sql_object(TBL_ESCUELA)
_FACULTAD = sql_object(TBL_FACULTAD)


class SQLServerLookupError(Exception):
    """Error de conexión o consulta a SQL Server."""


@dataclass(frozen=True)
class ResultadoResolucionEgresado:
    egresado: Optional[Egresado]
    creado: bool = False
    error: str = ''
    sql_disponible: bool = True


# Contiene {placeholders} que se resuelve en runtime con .format(). Las llaves
# de ese marcador van dobladas ({{placeholders}}) para sobrevivir al f-string.
BUSCAR_PERSONAS_POR_DNI_SQL = f"""
SELECT
    p.DNI,
    p.Codigo,
    p.Paterno,
    p.Materno,
    p.Nombres,
    p.Fech_Nac,
    p.E_Mail,
    p.EMail_UNHV,
    p.Telefono,
    p.Id_Sexo
FROM {_PERSONA} p
WHERE CAST(p.DNI AS VARCHAR(20)) = ?
ORDER BY p.Codigo
"""

BUSCAR_ALUMNOS_POR_CODIGOS_SQL = f"""
SELECT
    a.Codigo AS Codigo_Alumno,
    a.Id_Alumno,
    a.Id_Sit_Alum,
    sa.Desc_Sit_Alum,
    a.Anio_Ingre,
    a.Anio_Egre,
    a.Duracion,
    a.Email_UNHV AS Email_Alumno,
    e.Desc_EAP,
    f.Desc_Facu,
    e.Id_Niv_Acad,
    a.Id_Gen,
    a.Cod_Fac,
    a.Cod_EAP
FROM {_ALUMNOS} a
LEFT JOIN {_SITUA_ALUM} sa
    ON CAST(a.Id_Sit_Alum AS INT) = CAST(sa.Id_Sit_Alum AS INT)
LEFT JOIN {_ESCUELA} e ON a.Cod_Fac = e.Cod_Fac AND a.Cod_EAP = e.Cod_EAP AND a.Id_Gen = e.Id_Gen
LEFT JOIN {_FACULTAD} f ON a.Cod_Fac = f.Cod_Fac
WHERE (
    CAST(a.Codigo AS VARCHAR(30)) IN ({{claves_ph}})
    OR CAST(a.Id_Alumno AS VARCHAR(30)) IN ({{claves_ph}})
)
  AND CAST(a.Id_Sit_Alum AS INT) IN ({{situaciones_ph}})
ORDER BY a.Anio_Egre DESC, a.Codigo
"""

# Compatibilidad: la búsqueda real ya no hace JOIN Persona⋈Alumno.
# Se mantiene el marcador de situaciones como INT (tests / referencias).
BUSCAR_ALUMNO_SQL = f"""
-- Legacy (no usar en runtime): preferir buscar_personas_y_trayectorias_por_dni
SELECT TOP 1 p.DNI
FROM {_PERSONA} p
WHERE CAST(p.DNI AS VARCHAR(20)) = ?
  AND CAST(a.Id_Sit_Alum AS INT) IN ({{placeholders}})
"""

LISTAR_SITUACIONES_SQL = f"""
SELECT CAST(Id_Sit_Alum AS VARCHAR(10)), Desc_Sit_Alum
FROM {_SITUA_ALUM}
ORDER BY CAST(Id_Sit_Alum AS INT)
"""

BUSCAR_PERSONAS_POR_CODIGOS_SQL = f"""
SELECT
    p.DNI,
    p.Codigo,
    p.Paterno,
    p.Materno,
    p.Nombres,
    p.Fech_Nac,
    p.E_Mail,
    p.EMail_UNHV,
    p.Telefono,
    p.Id_Sexo
FROM {_PERSONA} p
WHERE CAST(p.Codigo AS VARCHAR(30)) IN ({{claves_ph}})
ORDER BY p.Codigo
"""

BUSCAR_ALUMNOS_POR_CLAVES_SQL = f"""
SELECT TOP {{limite}}
    a.Codigo AS Codigo_Alumno,
    a.Id_Alumno,
    a.Id_Sit_Alum,
    sa.Desc_Sit_Alum,
    a.Anio_Ingre,
    a.Anio_Egre,
    a.Duracion,
    a.Email_UNHV AS Email_Alumno,
    e.Desc_EAP,
    f.Desc_Facu,
    e.Id_Niv_Acad,
    a.Id_Gen,
    a.Cod_Fac,
    a.Cod_EAP
FROM {_ALUMNOS} a
LEFT JOIN {_SITUA_ALUM} sa
    ON CAST(a.Id_Sit_Alum AS INT) = CAST(sa.Id_Sit_Alum AS INT)
LEFT JOIN {_ESCUELA} e ON a.Cod_Fac = e.Cod_Fac AND a.Cod_EAP = e.Cod_EAP AND a.Id_Gen = e.Id_Gen
LEFT JOIN {_FACULTAD} f ON a.Cod_Fac = f.Cod_Fac
WHERE (
    CAST(a.Codigo AS VARCHAR(30)) IN ({{claves_ph}})
    OR CAST(a.Id_Alumno AS VARCHAR(30)) IN ({{claves_ph}})
)
ORDER BY a.Anio_Egre DESC, a.Codigo
"""

BUSCAR_ALUMNOS_POR_CODIGO_LIKE_SQL = f"""
SELECT TOP {{limite}}
    a.Codigo AS Codigo_Alumno,
    a.Id_Alumno,
    a.Id_Sit_Alum,
    sa.Desc_Sit_Alum,
    a.Anio_Ingre,
    a.Anio_Egre,
    a.Duracion,
    a.Email_UNHV AS Email_Alumno,
    e.Desc_EAP,
    f.Desc_Facu,
    e.Id_Niv_Acad,
    a.Id_Gen,
    a.Cod_Fac,
    a.Cod_EAP
FROM {_ALUMNOS} a
LEFT JOIN {_SITUA_ALUM} sa
    ON CAST(a.Id_Sit_Alum AS INT) = CAST(sa.Id_Sit_Alum AS INT)
LEFT JOIN {_ESCUELA} e ON a.Cod_Fac = e.Cod_Fac AND a.Cod_EAP = e.Cod_EAP AND a.Id_Gen = e.Id_Gen
LEFT JOIN {_FACULTAD} f ON a.Cod_Fac = f.Cod_Fac
WHERE CAST(a.Codigo AS VARCHAR(30)) LIKE ?
   OR CAST(a.Id_Alumno AS VARCHAR(30)) LIKE ?
ORDER BY a.Anio_Egre DESC, a.Codigo
"""

BUSCAR_ALUMNO_POR_CODIGO_SYNC_SQL = f"""
SELECT TOP 1
    a.Codigo AS Codigo_Alumno,
    a.Id_Alumno,
    a.Id_Sit_Alum,
    sa.Desc_Sit_Alum,
    a.Anio_Ingre,
    a.Anio_Egre,
    a.Duracion,
    e.Desc_EAP,
    f.Desc_Facu,
    a.Id_Gen,
    a.Cod_Fac,
    a.Cod_EAP
FROM {_ALUMNOS} a
LEFT JOIN {_SITUA_ALUM} sa
    ON CAST(a.Id_Sit_Alum AS VARCHAR(10)) = CAST(sa.Id_Sit_Alum AS VARCHAR(10))
LEFT JOIN {_ESCUELA} e ON a.Cod_Fac = e.Cod_Fac AND a.Cod_EAP = e.Cod_EAP AND a.Id_Gen = e.Id_Gen
LEFT JOIN {_FACULTAD} f ON a.Cod_Fac = f.Cod_Fac
WHERE LTRIM(RTRIM(CAST(a.Codigo AS VARCHAR(30)))) = ?
   OR LTRIM(RTRIM(CAST(a.Id_Alumno AS VARCHAR(30)))) = ?
ORDER BY a.Anio_Egre DESC
"""

COLUMNAS_PERSONA_SQL = [
    'DNI', 'Codigo', 'Paterno', 'Materno', 'Nombres', 'Fech_Nac',
    'E_Mail', 'EMail_UNHV', 'Telefono', 'Id_Sexo',
]

COLUMNAS_TRAYECTORIA_SQL = [
    'Codigo_Alumno', 'Id_Alumno', 'Id_Sit_Alum', 'Desc_Sit_Alum',
    'Anio_Ingre', 'Anio_Egre', 'Duracion', 'Email_Alumno',
    'Desc_EAP', 'Desc_Facu', 'Id_Niv_Acad',
    'Id_Gen', 'Cod_Fac', 'Cod_EAP',
]

COLUMNAS_ALUMNO_SQL = [
    'DNI', 'Codigo', 'Paterno', 'Materno', 'Nombres', 'Fech_Nac',
    'E_Mail', 'EMail_UNHV', 'Telefono', 'Id_Sexo', 'Codigo_Alumno', 'Id_Alumno',
    'Id_Sit_Alum', 'Desc_Sit_Alum', 'Anio_Ingre', 'Anio_Egre', 'Duracion',
    'Email_Alumno', 'Desc_EAP', 'Desc_Facu',
]


@dataclass(frozen=True)
class AlumnoConsultaGestor:
    dni: str
    apellido_paterno: str
    apellido_materno: str
    nombres: str
    codigo: str
    id_sit_alum: str
    desc_sit_alum: str
    facultad: str
    escuela: str
    anio_egreso: Optional[int]
    puede_ingresar: bool
    registrado_local: bool
    tiene_password: bool
    egresado_id: Optional[int] = None

    @property
    def nombre_completo(self) -> str:
        partes = [self.apellido_paterno, self.apellido_materno, self.nombres]
        return ' '.join(parte for parte in partes if parte).strip() or self.dni

    @property
    def estado_sistema(self) -> str:
        if not self.registrado_local:
            return 'No registrado'
        if self.tiene_password:
            return 'Activo'
        return 'Pendiente activación'


def _situacion_academica_desde_sql(id_sit: Any, desc_sit: Any) -> str:
    desc = _coerce_str(desc_sit)
    if desc:
        return desc
    return _coerce_str(id_sit)


def _duracion_desde_sql(value: Any) -> str:
    return _coerce_str(value)


def _sexo_desde_id_sql(id_sexo: Any) -> str:
    """Mapea dbo.Persona.Id_Sexo: 1=Masculino, 2=Femenino."""
    valor = _coerce_int(id_sexo)
    if valor == 1:
        return Egresado.SEXO_CHOICES[0][0]  # 'M'
    if valor == 2:
        return Egresado.SEXO_CHOICES[1][0]  # 'F'
    return ''


def _variantes_dni_busqueda(dni: str) -> List[str]:
    nd = normalize_dni(dni)
    if not nd:
        return []

    variantes = [nd]
    if len(nd) < 8:
        variantes.append(nd.zfill(8))
    sin_ceros = nd.lstrip('0')
    if sin_ceros and sin_ceros != nd:
        variantes.append(sin_ceros)

    vistos: set[str] = set()
    resultado: List[str] = []
    for item in variantes:
        if item and item not in vistos:
            vistos.add(item)
            resultado.append(item)
    return resultado


def _fila_alumno_sql(row: Sequence[Any]) -> Dict[str, Any]:
    return _row_to_dict(COLUMNAS_ALUMNO_SQL, row)


def _claves_unicas(valores: Sequence[Any]) -> List[str]:
    resultado: List[str] = []
    vistos: set[str] = set()
    for valor in valores:
        texto = _coerce_str(valor)
        if texto and texto not in vistos:
            vistos.add(texto)
            resultado.append(texto)
    return resultado


def _persona_coincide_alumno(persona: Dict[str, Any], alumno: Dict[str, Any]) -> bool:
    codigo_persona = _coerce_str(persona.get('Codigo'))
    if not codigo_persona:
        return False
    return codigo_persona in {
        _coerce_str(alumno.get('Codigo_Alumno')),
        _coerce_str(alumno.get('Id_Alumno')),
    }


def _combinar_persona_alumno(
    persona: Dict[str, Any],
    alumno: Dict[str, Any],
) -> Dict[str, Any]:
    datos = dict(persona)
    datos.update(alumno)
    return datos


def _fetch_personas_por_codigos(claves: Sequence[str]) -> List[Dict[str, Any]]:
    if not claves:
        return []
    claves_ph = ', '.join('?' for _ in claves)
    query = BUSCAR_PERSONAS_POR_CODIGOS_SQL.format(claves_ph=claves_ph)
    try:
        rows = fetch_all(query, list(claves))
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc
    return [_row_to_dict(COLUMNAS_PERSONA_SQL, row) for row in rows]


def _fetch_alumnos_por_claves(
    claves: Sequence[str],
    *,
    limite: int = 100,
) -> List[Dict[str, Any]]:
    if not claves:
        return []
    claves_ph = ', '.join('?' for _ in claves)
    query = BUSCAR_ALUMNOS_POR_CLAVES_SQL.format(
        limite=int(limite),
        claves_ph=claves_ph,
    )
    params: List[Any] = [*claves, *claves]
    try:
        rows = fetch_all(query, params)
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc
    return [_row_to_dict(COLUMNAS_TRAYECTORIA_SQL, row) for row in rows]


def _fetch_alumnos_por_codigo_like(
    codigo: str,
    *,
    limite: int = 100,
) -> List[Dict[str, Any]]:
    like_codigo = f'%{(codigo or "").strip()}%'
    if like_codigo == '%%':
        return []
    query = BUSCAR_ALUMNOS_POR_CODIGO_LIKE_SQL.format(limite=int(limite))
    try:
        rows = fetch_all(query, [like_codigo, like_codigo])
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc
    return [_row_to_dict(COLUMNAS_TRAYECTORIA_SQL, row) for row in rows]


def buscar_alumno_para_sincronizacion(
    *,
    dni: str = '',
    codigo: str = '',
) -> Optional[Dict[str, Any]]:
    for variante in _variantes_dni_busqueda(dni):
        try:
            personas_rows = fetch_all(BUSCAR_PERSONAS_POR_DNI_SQL, [variante])
        except Exception as exc:
            raise SQLServerLookupError(str(exc)) from exc
        if not personas_rows:
            continue
        personas = [_row_to_dict(COLUMNAS_PERSONA_SQL, row) for row in personas_rows]
        claves = _claves_unicas(
            [variante, *[_coerce_str(p.get('Codigo')) for p in personas]]
        )
        alumnos = _fetch_alumnos_por_claves(claves, limite=20)
        if not alumnos:
            # Solo datos de persona si aún no hay vínculo alumno.
            persona = personas[0]
            return {
                **persona,
                'Codigo_Alumno': _coerce_str(persona.get('Codigo')),
                'Id_Alumno': '',
                'Id_Sit_Alum': '',
                'Desc_Sit_Alum': '',
                'Anio_Ingre': None,
                'Anio_Egre': None,
                'Duracion': '',
                'Email_Alumno': '',
                'Desc_EAP': '',
                'Desc_Facu': '',
                'Id_Niv_Acad': '',
                'Id_Gen': '',
                'Cod_Fac': '',
                'Cod_EAP': '',
            }
        for alumno in alumnos:
            for persona in personas:
                if _persona_coincide_alumno(persona, alumno):
                    return _combinar_persona_alumno(persona, alumno)
        return _combinar_persona_alumno(personas[0], alumnos[0])

    codigo_busqueda = (codigo or '').strip()
    if codigo_busqueda:
        try:
            row = fetch_one(
                BUSCAR_ALUMNO_POR_CODIGO_SYNC_SQL,
                [codigo_busqueda, codigo_busqueda],
            )
        except Exception as exc:
            raise SQLServerLookupError(str(exc)) from exc
        if row:
            columnas = [
                'Codigo_Alumno', 'Id_Alumno', 'Id_Sit_Alum', 'Desc_Sit_Alum',
                'Anio_Ingre', 'Anio_Egre', 'Duracion', 'Desc_EAP', 'Desc_Facu',
                'Id_Gen', 'Cod_Fac', 'Cod_EAP',
            ]
            return _row_to_dict(columnas, row)

    return None


def actualizar_datos_academicos_egresado(
    egresado: Egresado,
    datos: Dict[str, Any],
    *,
    actualizar_identidad: bool = False,
) -> List[str]:
    cambios: Dict[str, Any] = {
        'codigo': _coerce_str(datos.get('Codigo_Alumno')),
        'id_sit_alum': _coerce_str(datos.get('Id_Sit_Alum')),
        'situacion_academica': _situacion_academica_desde_sql(
            datos.get('Id_Sit_Alum'),
            datos.get('Desc_Sit_Alum'),
        ),
        'tiempo_estudio': _duracion_desde_sql(datos.get('Duracion')),
        'anio_ingreso': _coerce_int(datos.get('Anio_Ingre')),
        'anio_egreso': _coerce_int(datos.get('Anio_Egre')),
        'facultad': _coerce_str(datos.get('Desc_Facu')),
        'escuela': _coerce_str(datos.get('Desc_EAP')),
    }
    sexo = _sexo_desde_id_sql(datos.get('Id_Sexo'))
    if sexo:
        cambios['sexo'] = sexo

    if actualizar_identidad:
        paterno = _coerce_str(datos.get('Paterno'))
        if paterno:
            cambios['apellido_paterno'] = paterno
        materno = _coerce_str(datos.get('Materno'))
        if materno:
            cambios['apellido_materno'] = materno
        nombres = _coerce_str(datos.get('Nombres'))
        if nombres:
            cambios['nombres'] = nombres

    actualizados: List[str] = []
    for campo, valor in cambios.items():
        if valor in (None, ''):
            continue
        if getattr(egresado, campo) != valor:
            setattr(egresado, campo, valor)
            actualizados.append(campo)

    if actualizados:
        egresado.save(update_fields=actualizados)

    return actualizados


def _row_to_dict(columns: Sequence[str], row: Sequence[Any]) -> Dict[str, Any]:
    return {col: row[idx] for idx, col in enumerate(columns)}


def _coerce_int(value: Any) -> Optional[int]:
    if value is None or str(value).strip().upper() == 'NULL':
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _coerce_date(value: Any) -> Optional[date]:
    if value is None or str(value).strip().upper() == 'NULL':
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _coerce_str(value: Any) -> str:
    if value is None or str(value).strip().upper() == 'NULL':
        return ''
    return str(value).strip()


def _norm_id_sit_alum(value: Any) -> str:
    """Normaliza Id_Sit_Alum para comparar '02' y '2' como equivalentes."""
    texto = _coerce_str(value)
    if not texto:
        return ''
    try:
        return str(int(texto))
    except (TypeError, ValueError):
        return texto


def buscar_alumnos_para_gestor(
    *,
    dni: str = '',
    codigo: str = '',
    situaciones_permitidas: Sequence[str],
    limite: int = 100,
) -> List[AlumnoConsultaGestor]:
    """
    Consulta Persona y alumnos_unheval por separado (sin INNER JOIN entre ambas).
    Luego enlaza en Python por Codigo / Id_Alumno.
    """
    nd = normalize_dni(dni)
    codigo_busqueda = (codigo or '').strip()
    if not nd and not codigo_busqueda:
        return []

    personas: List[Dict[str, Any]] = []
    alumnos: List[Dict[str, Any]] = []

    if nd:
        try:
            personas_rows = fetch_all(BUSCAR_PERSONAS_POR_DNI_SQL, [nd])
        except Exception as exc:
            raise SQLServerLookupError(str(exc)) from exc
        personas = [_row_to_dict(COLUMNAS_PERSONA_SQL, row) for row in personas_rows]
        claves = _claves_unicas(
            [nd, *[_coerce_str(p.get('Codigo')) for p in personas]]
        )
        alumnos = _fetch_alumnos_por_claves(claves, limite=limite)
        if codigo_busqueda:
            codigo_norm = codigo_busqueda.lower()
            alumnos = [
                a for a in alumnos
                if codigo_norm in _coerce_str(a.get('Codigo_Alumno')).lower()
                or codigo_norm in _coerce_str(a.get('Id_Alumno')).lower()
            ]
    else:
        alumnos = _fetch_alumnos_por_codigo_like(codigo_busqueda, limite=limite)
        claves = _claves_unicas(
            [
                *[ _coerce_str(a.get('Codigo_Alumno')) for a in alumnos ],
                *[ _coerce_str(a.get('Id_Alumno')) for a in alumnos ],
            ]
        )
        personas = _fetch_personas_por_codigos(claves)

    permitidas = {_norm_id_sit_alum(s) for s in situaciones_permitidas}
    resultado: List[AlumnoConsultaGestor] = []
    dnis_vistos: set[str] = set()

    def _append_resultado(persona: Dict[str, Any], alumno: Optional[Dict[str, Any]]) -> None:
        dni_norm = normalize_dni(str(persona.get('DNI') or ''))
        if not dni_norm or dni_norm in dnis_vistos:
            return
        dnis_vistos.add(dni_norm)
        id_sit = _coerce_str((alumno or {}).get('Id_Sit_Alum'))
        codigo_alumno = (
            _coerce_str((alumno or {}).get('Codigo_Alumno'))
            or _coerce_str((alumno or {}).get('Id_Alumno'))
            or _coerce_str(persona.get('Codigo'))
        )
        resultado.append(
            AlumnoConsultaGestor(
                dni=dni_norm,
                apellido_paterno=_coerce_str(persona.get('Paterno')),
                apellido_materno=_coerce_str(persona.get('Materno')),
                nombres=_coerce_str(persona.get('Nombres')),
                codigo=codigo_alumno,
                id_sit_alum=id_sit,
                desc_sit_alum=_coerce_str((alumno or {}).get('Desc_Sit_Alum')) or id_sit or '-',
                facultad=_coerce_str((alumno or {}).get('Desc_Facu')),
                escuela=_coerce_str((alumno or {}).get('Desc_EAP')),
                anio_egreso=_coerce_int((alumno or {}).get('Anio_Egre')),
                puede_ingresar=_norm_id_sit_alum(id_sit) in permitidas if id_sit else False,
                registrado_local=False,
                tiene_password=False,
                egresado_id=None,
            )
        )

    if alumnos:
        for alumno in alumnos:
            persona_match = next(
                (p for p in personas if _persona_coincide_alumno(p, alumno)),
                None,
            )
            if persona_match is None and nd and personas:
                persona_match = personas[0]
            if persona_match is None:
                continue
            _append_resultado(persona_match, alumno)
    elif personas and nd:
        for persona in personas:
            _append_resultado(persona, None)

    if resultado:
        locales = {
            e.dni: e
            for e in Egresado.objects.filter(dni__in=[a.dni for a in resultado])
        }
        resultado = [
            AlumnoConsultaGestor(
                dni=alumno.dni,
                apellido_paterno=alumno.apellido_paterno,
                apellido_materno=alumno.apellido_materno,
                nombres=alumno.nombres,
                codigo=alumno.codigo,
                id_sit_alum=alumno.id_sit_alum,
                desc_sit_alum=alumno.desc_sit_alum,
                facultad=alumno.facultad,
                escuela=alumno.escuela,
                anio_egreso=alumno.anio_egreso,
                puede_ingresar=alumno.puede_ingresar,
                registrado_local=alumno.dni in locales,
                tiene_password=bool(locales[alumno.dni].password) if alumno.dni in locales else False,
                egresado_id=locales[alumno.dni].pk if alumno.dni in locales else None,
            )
            for alumno in resultado
        ]

    return resultado[:limite]


def listar_situaciones_alumno() -> List[tuple[str, str]]:
    try:
        rows = fetch_all(LISTAR_SITUACIONES_SQL)
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc
    return [(str(row[0]), str(row[1] or row[0])) for row in rows]


def _mapear_nivel_desde_sql(
    id_niv_acad: Any,
    nombre_programa: str,
    facultad: str = '',
) -> tuple[str, str, str]:
    """
    Devuelve (nivel_academico, tipo_posgrado, programa_posgrado).

    Id_Niv_Acad en Escuela: 1=pregrado, 3=maestría/doctorado, 5=segundas especialidades.
    Si el código dice pregrado pero el nombre/facultad indican posgrado (p. ej. «MAESTRÍA…»),
    prevalece el texto: en SQL a veces el Id_Niv_Acad no viene bien alineado.
    """
    nombre = _coerce_str(nombre_programa)
    facultad_txt = _coerce_str(facultad)
    texto = f'{nombre} {facultad_txt}'.upper()
    id_niv = _norm_id_sit_alum(id_niv_acad)

    def _desde_texto() -> Optional[tuple[str, str, str]]:
        if not any(x in texto for x in ('MAESTR', 'DOCTOR', 'POSGRADO', 'SEGUNDA')):
            return None
        if 'DOCTORADO' in texto or ('DOCTOR' in texto and 'MAESTR' not in texto):
            tipo_pg = ProgramaAcademico.TIPO_DOCTORADO
        elif 'SEGUNDA' in texto and 'ESPECIAL' in texto:
            tipo_pg = ProgramaAcademico.TIPO_SEGUNDAS_ESPECIALIDADES
        elif 'MAESTR' in texto:
            tipo_pg = ProgramaAcademico.TIPO_MAESTRIA
        else:
            tipo_pg = ProgramaAcademico.TIPO_MAESTRIA
        return Egresado.NIVEL_ACADEMICO_POSGRADO, tipo_pg, nombre

    inferido = _desde_texto()
    if inferido:
        return inferido

    if id_niv == '1':
        return Egresado.NIVEL_ACADEMICO_PREGRADO, '', ''
    if id_niv == '3':
        return Egresado.NIVEL_ACADEMICO_POSGRADO, ProgramaAcademico.TIPO_MAESTRIA, nombre
    if id_niv == '5':
        return (
            Egresado.NIVEL_ACADEMICO_POSGRADO,
            ProgramaAcademico.TIPO_SEGUNDAS_ESPECIALIDADES,
            nombre,
        )
    return Egresado.NIVEL_ACADEMICO_PREGRADO, '', ''


def _dedupe_trayectorias(filas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    vistas: set[tuple[str, str, str, str, str, str]] = set()
    resultado: List[Dict[str, Any]] = []
    for fila in filas:
        clave = (
            _coerce_str(fila.get('Codigo_Alumno')),
            _coerce_str(fila.get('Id_Alumno')),
            _coerce_str(fila.get('Desc_EAP')),
            _coerce_str(fila.get('Id_Gen')),
            _coerce_str(fila.get('Cod_Fac')),
            _coerce_str(fila.get('Cod_EAP')),
        )
        if clave in vistas:
            continue
        vistas.add(clave)
        resultado.append(fila)
    return resultado


def buscar_personas_y_trayectorias_por_dni(
    dni: str,
    situaciones: Sequence[str],
) -> tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    1) Todas las filas de Persona por DNI (puede haber duplicados).
    2) Con sus Codigo + el DNI, busca en alumnos_unheval por Codigo o Id_Alumno
       (a veces registraron el DNI en esos campos en lugar del código).
    """
    nd = normalize_dni(dni)
    if not nd or not situaciones:
        return None, []

    try:
        personas_rows = fetch_all(BUSCAR_PERSONAS_POR_DNI_SQL, [nd])
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc

    if not personas_rows:
        return None, []

    personas = [_row_to_dict(COLUMNAS_PERSONA_SQL, row) for row in personas_rows]
    persona = personas[0]
    for candidata in personas:
        if _coerce_str(candidata.get('Paterno')):
            persona = candidata
            break

    # Claves de búsqueda en alumnos: códigos de Persona + el DNI mismo.
    claves: List[str] = []
    vistos: set[str] = set()
    for valor in [nd, *[ _coerce_str(p.get('Codigo')) for p in personas ]]:
        if valor and valor not in vistos:
            vistos.add(valor)
            claves.append(valor)

    if not claves:
        return persona, []

    situaciones_ints: List[Any] = []
    for situacion in situaciones:
        valor = _coerce_int(situacion)
        situaciones_ints.append(valor if valor is not None else situacion)

    claves_ph = ', '.join('?' for _ in claves)
    situaciones_ph = ', '.join('?' for _ in situaciones_ints)
    query = BUSCAR_ALUMNOS_POR_CODIGOS_SQL.format(
        claves_ph=claves_ph,
        situaciones_ph=situaciones_ph,
    )
    # Codigo IN (...) OR Id_Alumno IN (...) → mismas claves dos veces
    params: List[Any] = [*claves, *claves, *situaciones_ints]

    try:
        alumnos_rows = fetch_all(query, params)
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc

    trayectorias = _dedupe_trayectorias(
        [_row_to_dict(COLUMNAS_TRAYECTORIA_SQL, row) for row in alumnos_rows]
    )
    return persona, trayectorias


def buscar_alumno_por_dni(dni: str, situaciones: Sequence[str]) -> Optional[Dict[str, Any]]:
    """Compatibilidad: devuelve la primera trayectoria combinada con Persona."""
    persona, trayectorias = buscar_personas_y_trayectorias_por_dni(dni, situaciones)
    if not persona or not trayectorias:
        return None
    datos = dict(persona)
    datos.update(trayectorias[0])
    return datos


def _aplicar_trayectoria_a_egresado(egresado: Egresado, fila: Dict[str, Any]) -> None:
    escuela = _coerce_str(fila.get('Desc_EAP'))
    facultad = _coerce_str(fila.get('Desc_Facu'))
    nivel, tipo_pg, programa = _mapear_nivel_desde_sql(
        fila.get('Id_Niv_Acad'),
        escuela,
        facultad,
    )
    egresado.codigo = _coerce_str(fila.get('Codigo_Alumno')) or _coerce_str(fila.get('Id_Alumno'))
    egresado.id_sit_alum = _coerce_str(fila.get('Id_Sit_Alum'))
    egresado.situacion_academica = _situacion_academica_desde_sql(
        fila.get('Id_Sit_Alum'),
        fila.get('Desc_Sit_Alum'),
    )
    egresado.tiempo_estudio = _duracion_desde_sql(fila.get('Duracion'))
    egresado.anio_ingreso = _coerce_int(fila.get('Anio_Ingre'))
    egresado.anio_egreso = _coerce_int(fila.get('Anio_Egre'))
    egresado.facultad = facultad
    egresado.escuela = escuela
    egresado.nivel_academico = nivel
    egresado.tipo_posgrado = tipo_pg
    egresado.programa_posgrado = programa if nivel == Egresado.NIVEL_ACADEMICO_POSGRADO else ''


def guardar_trayectorias_egresado(
    egresado: Egresado,
    filas: Sequence[Dict[str, Any]],
) -> None:
    egresado.trayectorias.all().delete()
    for fila in filas:
        escuela = _coerce_str(fila.get('Desc_EAP'))
        facultad = _coerce_str(fila.get('Desc_Facu'))
        nivel, tipo_pg, programa = _mapear_nivel_desde_sql(
            fila.get('Id_Niv_Acad'),
            escuela,
            facultad,
        )
        EgresadoTrayectoria.objects.create(
            egresado=egresado,
            codigo=_coerce_str(fila.get('Codigo_Alumno')),
            id_alumno=_coerce_str(fila.get('Id_Alumno')),
            id_sit_alum=_coerce_str(fila.get('Id_Sit_Alum')),
            situacion_academica=_situacion_academica_desde_sql(
                fila.get('Id_Sit_Alum'),
                fila.get('Desc_Sit_Alum'),
            ),
            anio_ingreso=_coerce_int(fila.get('Anio_Ingre')),
            anio_egreso=_coerce_int(fila.get('Anio_Egre')),
            tiempo_estudio=_duracion_desde_sql(fila.get('Duracion')),
            facultad=facultad,
            escuela=escuela,
            id_gen=_coerce_str(fila.get('Id_Gen')),
            cod_fac=_coerce_str(fila.get('Cod_Fac')),
            cod_eap=_coerce_str(fila.get('Cod_EAP')),
            id_niv_acad=_coerce_str(fila.get('Id_Niv_Acad')),
            nivel_academico=nivel,
            tipo_posgrado=tipo_pg,
            programa_posgrado=programa if nivel == Egresado.NIVEL_ACADEMICO_POSGRADO else '',
        )


def crear_egresado_desde_sql(
    persona: Dict[str, Any],
    trayectorias: Sequence[Dict[str, Any]],
) -> Egresado:
    if not trayectorias:
        raise ValueError('No hay registros de alumno compatibles para este DNI.')

    paterno = _coerce_str(persona.get('Paterno'))
    if not paterno:
        raise ValueError('El registro en SQL Server no tiene apellido paterno.')

    dni = normalize_dni(str(persona.get('DNI') or ''))
    if not dni:
        raise ValueError('El registro en SQL Server no tiene DNI válido.')

    correo = ''
    for fila in trayectorias:
        correo = _coerce_str(fila.get('Email_Alumno'))
        if correo:
            break
    if not correo:
        correo = _coerce_str(persona.get('EMail_UNHV')) or _coerce_str(persona.get('E_Mail'))

    egresado = Egresado(
        dni=dni,
        apellido_paterno=paterno,
        apellido_materno=_coerce_str(persona.get('Materno')),
        nombres=_coerce_str(persona.get('Nombres')),
        fecha_nacimiento=_coerce_date(persona.get('Fech_Nac')),
        correo=correo,
        celular=_coerce_str(persona.get('Telefono')),
        sexo=_sexo_desde_id_sql(persona.get('Id_Sexo')),
    )
    _aplicar_trayectoria_a_egresado(egresado, trayectorias[0])
    egresado.save()
    guardar_trayectorias_egresado(egresado, trayectorias)
    return egresado


def resolver_o_crear_egresado_por_dni(dni: str) -> ResultadoResolucionEgresado:
    nd = normalize_dni(dni)
    if not nd:
        return ResultadoResolucionEgresado(None, error='DNI inválido.')

    existente = Egresado.objects.filter(dni=nd).first()
    if existente:
        from .egresado_trayectorias import (
            asegurar_trayectorias_desde_perfil_plano,
            reparar_clasificacion_trayectorias,
        )

        if not existente.trayectorias.exists():
            config = ConfiguracionLoginEgresado.get_solo()
            situaciones = config.situaciones_como_texto()
            if situaciones:
                try:
                    _persona, trayectorias = buscar_personas_y_trayectorias_por_dni(
                        nd,
                        situaciones,
                    )
                    if trayectorias:
                        guardar_trayectorias_egresado(existente, trayectorias)
                        _aplicar_trayectoria_a_egresado(existente, trayectorias[0])
                        existente.save()
                except SQLServerLookupError:
                    pass
            if not existente.trayectorias.exists():
                asegurar_trayectorias_desde_perfil_plano(existente)
        else:
            reparar_clasificacion_trayectorias(existente)
        return ResultadoResolucionEgresado(existente, creado=False)

    config = ConfiguracionLoginEgresado.get_solo()
    situaciones = config.situaciones_como_texto()
    if not situaciones:
        return ResultadoResolucionEgresado(
            None,
            error='No hay situaciones de alumno configuradas para el login.',
        )

    try:
        persona, trayectorias = buscar_personas_y_trayectorias_por_dni(nd, situaciones)
    except SQLServerLookupError:
        return ResultadoResolucionEgresado(
            None,
            sql_disponible=False,
            error='No se pudo validar en este momento. Intente más tarde.',
        )

    if not persona or not trayectorias:
        return ResultadoResolucionEgresado(
            None,
            error='No hay un egresado registrado con ese DNI.',
        )

    try:
        egresado = crear_egresado_desde_sql(persona, trayectorias)
    except ValueError as exc:
        return ResultadoResolucionEgresado(None, error=str(exc))
    except IntegrityError:
        existente = Egresado.objects.filter(dni=nd).first()
        if existente:
            return ResultadoResolucionEgresado(existente, creado=False)
        return ResultadoResolucionEgresado(
            None,
            error='No se pudo registrar el egresado.',
        )

    return ResultadoResolucionEgresado(egresado, creado=True)
