"""Búsqueda y alta de egresados desde SQL Server."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence

from django.db import IntegrityError

from .models import ConfiguracionLoginEgresado, Egresado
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
BUSCAR_ALUMNO_SQL = f"""
SELECT TOP 1
    p.DNI,
    p.Codigo,
    p.Paterno,
    p.Materno,
    p.Nombres,
    p.Fech_Nac,
    p.E_Mail,
    p.EMail_UNHV,
    p.Telefono,
    p.Id_Sexo,
    a.Codigo AS Codigo_Alumno,
    a.Id_Alumno,
    a.Id_Sit_Alum,
    sa.Desc_Sit_Alum,
    a.Anio_Ingre,
    a.Anio_Egre,
    a.Duracion,
    a.Email_UNHV AS Email_Alumno,
    e.Desc_EAP,
    f.Desc_Facu
FROM {_PERSONA} p
INNER JOIN {_ALUMNOS} a ON (
    CAST(p.Codigo AS VARCHAR(30)) = CAST(a.Id_Alumno AS VARCHAR(30))
    OR CAST(p.Codigo AS VARCHAR(30)) = CAST(a.Codigo AS VARCHAR(30))
)
LEFT JOIN {_SITUA_ALUM} sa
    ON CAST(a.Id_Sit_Alum AS VARCHAR(10)) = CAST(sa.Id_Sit_Alum AS VARCHAR(10))
LEFT JOIN {_ESCUELA} e ON a.Cod_Fac = e.Cod_Fac AND a.Cod_EAP = e.Cod_EAP
LEFT JOIN {_FACULTAD} f ON a.Cod_Fac = f.Cod_Fac
WHERE CAST(p.DNI AS VARCHAR(20)) = ?
  AND CAST(a.Id_Sit_Alum AS VARCHAR(10)) IN ({{placeholders}})
ORDER BY a.Anio_Egre DESC
"""

LISTAR_SITUACIONES_SQL = f"""
SELECT CAST(Id_Sit_Alum AS VARCHAR(10)), Desc_Sit_Alum
FROM {_SITUA_ALUM}
ORDER BY CAST(Id_Sit_Alum AS INT)
"""

BUSCAR_ALUMNO_SYNC_SQL = f"""
SELECT TOP 1
    p.DNI,
    p.Codigo,
    p.Paterno,
    p.Materno,
    p.Nombres,
    p.Fech_Nac,
    p.E_Mail,
    p.EMail_UNHV,
    p.Telefono,
    p.Id_Sexo,
    a.Codigo AS Codigo_Alumno,
    a.Id_Alumno,
    a.Id_Sit_Alum,
    sa.Desc_Sit_Alum,
    a.Anio_Ingre,
    a.Anio_Egre,
    a.Duracion,
    a.Email_UNHV AS Email_Alumno,
    e.Desc_EAP,
    f.Desc_Facu
FROM {_PERSONA} p
INNER JOIN {_ALUMNOS} a ON (
    CAST(p.Codigo AS VARCHAR(30)) = CAST(a.Id_Alumno AS VARCHAR(30))
    OR CAST(p.Codigo AS VARCHAR(30)) = CAST(a.Codigo AS VARCHAR(30))
)
LEFT JOIN {_SITUA_ALUM} sa
    ON CAST(a.Id_Sit_Alum AS VARCHAR(10)) = CAST(sa.Id_Sit_Alum AS VARCHAR(10))
LEFT JOIN {_ESCUELA} e ON a.Cod_Fac = e.Cod_Fac AND a.Cod_EAP = e.Cod_EAP
LEFT JOIN {_FACULTAD} f ON a.Cod_Fac = f.Cod_Fac
WHERE LTRIM(RTRIM(CAST(p.DNI AS VARCHAR(20)))) = ?
ORDER BY a.Anio_Egre DESC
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
    f.Desc_Facu
FROM {_ALUMNOS} a
LEFT JOIN {_SITUA_ALUM} sa
    ON CAST(a.Id_Sit_Alum AS VARCHAR(10)) = CAST(sa.Id_Sit_Alum AS VARCHAR(10))
LEFT JOIN {_ESCUELA} e ON a.Cod_Fac = e.Cod_Fac AND a.Cod_EAP = e.Cod_EAP
LEFT JOIN {_FACULTAD} f ON a.Cod_Fac = f.Cod_Fac
WHERE LTRIM(RTRIM(CAST(a.Codigo AS VARCHAR(30)))) = ?
   OR LTRIM(RTRIM(CAST(a.Id_Alumno AS VARCHAR(30)))) = ?
ORDER BY a.Anio_Egre DESC
"""

COLUMNAS_ALUMNO_SQL = [
    'DNI', 'Codigo', 'Paterno', 'Materno', 'Nombres', 'Fech_Nac',
    'E_Mail', 'EMail_UNHV', 'Telefono', 'Id_Sexo', 'Codigo_Alumno', 'Id_Alumno',
    'Id_Sit_Alum', 'Desc_Sit_Alum', 'Anio_Ingre', 'Anio_Egre', 'Duracion',
    'Email_Alumno', 'Desc_EAP', 'Desc_Facu',
]

# Contiene {limite} y {where_sql} que se resuelven en runtime con .format().
# Esas llaves van dobladas para sobrevivir al f-string de los nombres de tabla.
CONSULTA_ALUMNOS_GESTOR_SQL = f"""
SELECT TOP {{limite}}
    p.DNI,
    p.Paterno,
    p.Materno,
    p.Nombres,
    a.Codigo,
    a.Id_Alumno,
    a.Id_Sit_Alum,
    sa.Desc_Sit_Alum,
    a.Anio_Egre,
    e.Desc_EAP,
    f.Desc_Facu
FROM {_PERSONA} p
INNER JOIN {_ALUMNOS} a ON (
    CAST(p.Codigo AS VARCHAR(30)) = CAST(a.Id_Alumno AS VARCHAR(30))
    OR CAST(p.Codigo AS VARCHAR(30)) = CAST(a.Codigo AS VARCHAR(30))
)
LEFT JOIN {_SITUA_ALUM} sa
    ON CAST(a.Id_Sit_Alum AS VARCHAR(10)) = CAST(sa.Id_Sit_Alum AS VARCHAR(10))
LEFT JOIN {_ESCUELA} e ON a.Cod_Fac = e.Cod_Fac AND a.Cod_EAP = e.Cod_EAP
LEFT JOIN {_FACULTAD} f ON a.Cod_Fac = f.Cod_Fac
WHERE {{where_sql}}
ORDER BY a.Anio_Egre DESC, p.Paterno, p.DNI
"""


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


def buscar_alumno_para_sincronizacion(
    *,
    dni: str = '',
    codigo: str = '',
) -> Optional[Dict[str, Any]]:
    for variante in _variantes_dni_busqueda(dni):
        try:
            row = fetch_one(BUSCAR_ALUMNO_SYNC_SQL, [variante])
        except Exception as exc:
            raise SQLServerLookupError(str(exc)) from exc
        if row:
            return _fila_alumno_sql(row)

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


def buscar_alumnos_para_gestor(
    *,
    dni: str = '',
    codigo: str = '',
    situaciones_permitidas: Sequence[str],
    limite: int = 100,
) -> List[AlumnoConsultaGestor]:
    nd = normalize_dni(dni)
    codigo_busqueda = (codigo or '').strip()
    if not nd and not codigo_busqueda:
        return []

    condiciones = [
        "p.DNI IS NOT NULL",
        "LTRIM(RTRIM(CAST(p.DNI AS VARCHAR(20)))) <> ''",
        "LTRIM(RTRIM(CAST(p.DNI AS VARCHAR(20)))) <> '0'",
    ]
    params: List[Any] = []

    if nd:
        condiciones.append('CAST(p.DNI AS VARCHAR(20)) = ?')
        params.append(nd)
    if codigo_busqueda:
        condiciones.append(
            '(CAST(a.Codigo AS VARCHAR(30)) LIKE ? OR CAST(a.Id_Alumno AS VARCHAR(30)) LIKE ?)'
        )
        like_codigo = f'%{codigo_busqueda}%'
        params.extend([like_codigo, like_codigo])

    query = CONSULTA_ALUMNOS_GESTOR_SQL.format(
        limite=int(limite),
        where_sql=' AND '.join(condiciones),
    )

    try:
        rows = fetch_all(query, params)
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc

    permitidas = {str(s) for s in situaciones_permitidas}
    columnas = [
        'DNI', 'Paterno', 'Materno', 'Nombres', 'Codigo', 'Id_Alumno',
        'Id_Sit_Alum', 'Desc_Sit_Alum', 'Anio_Egre', 'Desc_EAP', 'Desc_Facu',
    ]
    alumnos: List[AlumnoConsultaGestor] = []
    dnis_vistos: set[str] = set()

    for row in rows:
        datos = _row_to_dict(columnas, row)
        dni_norm = normalize_dni(str(datos.get('DNI') or ''))
        if not dni_norm or dni_norm in dnis_vistos:
            continue
        dnis_vistos.add(dni_norm)
        id_sit = _coerce_str(datos.get('Id_Sit_Alum'))
        codigo_alumno = _coerce_str(datos.get('Codigo')) or _coerce_str(datos.get('Id_Alumno'))
        alumnos.append(
            AlumnoConsultaGestor(
                dni=dni_norm,
                apellido_paterno=_coerce_str(datos.get('Paterno')),
                apellido_materno=_coerce_str(datos.get('Materno')),
                nombres=_coerce_str(datos.get('Nombres')),
                codigo=codigo_alumno,
                id_sit_alum=id_sit,
                desc_sit_alum=_coerce_str(datos.get('Desc_Sit_Alum')) or id_sit or '-',
                facultad=_coerce_str(datos.get('Desc_Facu')),
                escuela=_coerce_str(datos.get('Desc_EAP')),
                anio_egreso=_coerce_int(datos.get('Anio_Egre')),
                puede_ingresar=id_sit in permitidas,
                registrado_local=False,
                tiene_password=False,
            )
        )

    if alumnos:
        locales = {
            e.dni: e
            for e in Egresado.objects.filter(dni__in=[a.dni for a in alumnos])
        }
        alumnos = [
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
            )
            for alumno in alumnos
        ]

    return alumnos


def listar_situaciones_alumno() -> List[tuple[str, str]]:
    try:
        rows = fetch_all(LISTAR_SITUACIONES_SQL)
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc
    return [(str(row[0]), str(row[1] or row[0])) for row in rows]


def buscar_alumno_por_dni(dni: str, situaciones: Sequence[str]) -> Optional[Dict[str, Any]]:
    nd = normalize_dni(dni)
    if not nd or not situaciones:
        return None

    placeholders = ', '.join('?' for _ in situaciones)
    query = BUSCAR_ALUMNO_SQL.format(placeholders=placeholders)
    params = [nd, *list(situaciones)]

    try:
        row = fetch_one(query, params)
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc

    if not row:
        return None

    columns = COLUMNAS_ALUMNO_SQL
    return _row_to_dict(columns, row)


def crear_egresado_desde_sql(datos: Dict[str, Any]) -> Egresado:
    paterno = _coerce_str(datos.get('Paterno'))
    if not paterno:
        raise ValueError('El registro en SQL Server no tiene apellido paterno.')

    dni = normalize_dni(str(datos.get('DNI') or ''))
    if not dni:
        raise ValueError('El registro en SQL Server no tiene DNI válido.')

    correo = _coerce_str(datos.get('Email_Alumno')) or _coerce_str(datos.get('EMail_UNHV'))
    if not correo:
        correo = _coerce_str(datos.get('E_Mail'))

    egresado = Egresado(
        dni=dni,
        apellido_paterno=paterno,
        apellido_materno=_coerce_str(datos.get('Materno')),
        nombres=_coerce_str(datos.get('Nombres')),
        fecha_nacimiento=_coerce_date(datos.get('Fech_Nac')),
        correo=correo,
        celular=_coerce_str(datos.get('Telefono')),
        sexo=_sexo_desde_id_sql(datos.get('Id_Sexo')),
        codigo=_coerce_str(datos.get('Codigo_Alumno')),
        id_sit_alum=_coerce_str(datos.get('Id_Sit_Alum')),
        situacion_academica=_situacion_academica_desde_sql(
            datos.get('Id_Sit_Alum'),
            datos.get('Desc_Sit_Alum'),
        ),
        tiempo_estudio=_duracion_desde_sql(datos.get('Duracion')),
        anio_ingreso=_coerce_int(datos.get('Anio_Ingre')),
        anio_egreso=_coerce_int(datos.get('Anio_Egre')),
        facultad=_coerce_str(datos.get('Desc_Facu')),
        escuela=_coerce_str(datos.get('Desc_EAP')),
        nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
    )
    egresado.save()
    return egresado


def resolver_o_crear_egresado_por_dni(dni: str) -> ResultadoResolucionEgresado:
    nd = normalize_dni(dni)
    if not nd:
        return ResultadoResolucionEgresado(None, error='DNI inválido.')

    existente = Egresado.objects.filter(dni=nd).first()
    if existente:
        return ResultadoResolucionEgresado(existente, creado=False)

    config = ConfiguracionLoginEgresado.get_solo()
    situaciones = config.situaciones_como_texto()
    if not situaciones:
        return ResultadoResolucionEgresado(
            None,
            error='No hay situaciones de alumno configuradas para el login.',
        )

    try:
        datos = buscar_alumno_por_dni(nd, situaciones)
    except SQLServerLookupError:
        return ResultadoResolucionEgresado(
            None,
            sql_disponible=False,
            error='No se pudo validar en este momento. Intente más tarde.',
        )

    if not datos:
        return ResultadoResolucionEgresado(
            None,
            error='No hay un egresado registrado con ese DNI.',
        )

    try:
        egresado = crear_egresado_desde_sql(datos)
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
