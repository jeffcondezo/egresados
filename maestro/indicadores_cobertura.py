"""Indicadores de cobertura: registro local vs SQL Server y encuestas obligatorias."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from django.utils import timezone
from openpyxl import Workbook

from .constancia_egresado import encuestas_obligatorias_pendientes_para_egresado
from .egresado_sqlserver import SQLServerLookupError, _coerce_str, _mapear_nivel_desde_sql
from .models import (
    ConfiguracionLoginEgresado,
    Egresado,
    EgresadoTrayectoria,
    ProgramaAcademico,
)
from .sqlserver import (
    ID_GRADO_BACHILLER,
    ID_GRADO_DOCTORADO,
    ID_GRADO_MAESTRIA,
    ID_GRADO_TITULO,
    TBL_ALUMNOS_UNHEVAL,
    TBL_ESCUELA,
    TBL_FACULTAD,
    TBL_GRADO,
    TBL_PERSONA,
    TBL_SITUA_ALUM,
    fetch_all,
    normalizar_id_grado,
    sql_object,
)
from .utils import normalize_dni

_PERSONA = sql_object(TBL_PERSONA)
_ALUMNOS = sql_object(TBL_ALUMNOS_UNHEVAL)
_ESCUELA = sql_object(TBL_ESCUELA)
_FACULTAD = sql_object(TBL_FACULTAD)
_SITUA = sql_object(TBL_SITUA_ALUM)
_GRADO = sql_object(TBL_GRADO)

NIVEL_PREGRADO = 'pregrado'
NIVEL_POSGRADO = 'posgrado'
NIVEL_SEGUNDA = 'segunda_especialidad'

NIVEL_CHOICES = [
    (NIVEL_PREGRADO, 'Pregrado'),
    (NIVEL_POSGRADO, 'Posgrado'),
    (NIVEL_SEGUNDA, 'Segunda especialidad'),
]

# Id_Niv_Acad en Escuela: 1=pregrado, 3=maestría/doctorado, 5=segundas.
_NIVEL_A_ID_NIV: Dict[str, Tuple[str, ...]] = {
    NIVEL_PREGRADO: ('1',),
    NIVEL_POSGRADO: ('3',),
    NIVEL_SEGUNDA: ('5',),
}

# Paso 1: solo alumnos (+ escuela/facultad/situación). Sin Persona ni DISTINCT.
# CAST en Id_Sit_Alum / Anio_Egre / Id_Niv_Acad: en producción Id_Sit_Alum
# viene como '02','03',...; sin CAST, ODBC compara como texto y '03' <> '3'.
LISTAR_ALUMNOS_COBERTURA_SQL = f"""
SELECT
    a.Codigo,
    a.Id_Gen,
    a.Cod_Fac,
    a.Cod_EAP,
    a.Anio_Egre,
    a.Sem_Egre,
    e.Id_Niv_Acad,
    e.Desc_EAP,
    f.Desc_Facu,
    a.Id_Alumno,
    sa.Desc_Sit_Alum,
    a.Duracion,
    a.Prom_Fin,
    a.Cred_Fin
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
ORDER BY a.Anio_Egre DESC, a.Codigo
"""

# Paso 2: personas por códigos (lotes). Evita JOIN con OR + CAST.
LISTAR_PERSONAS_POR_CODIGOS_SQL = f"""
SELECT
    p.Codigo,
    p.DNI,
    p.Paterno,
    p.Materno,
    p.Nombres,
    p.Telefono,
    p.E_Mail,
    p.EMail_UNHV,
    p.Fech_Nac
FROM {_PERSONA} p
WHERE CAST(p.Codigo AS VARCHAR(30)) IN ({{codigos_ph}})
"""

# Paso 3: grados/títulos por códigos (lotes). Fech_Exp = fecha de expedición.
LISTAR_GRADOS_POR_CODIGOS_SQL = f"""
SELECT
    g.Codigo,
    g.Id_Grado,
    g.Fech_Exp,
    g.EscuelaCorreccion,
    g.EspecialidadCorreccion,
    g.DenominacionCorreccion,
    e.Desc_EAP
FROM {_GRADO} g
LEFT JOIN {_ESCUELA} e
    ON CAST(g.Cod_Fac AS INT) = CAST(e.Cod_Fac AS INT)
   AND CAST(g.Cod_EAP AS INT) = CAST(e.Cod_EAP AS INT)
   AND CAST(g.Id_Gen AS INT) = CAST(e.Id_Gen AS INT)
WHERE CAST(g.Codigo AS VARCHAR(30)) IN ({{codigos_ph}})
"""

_PERSONA_LOTE = 400
_GRADO_LOTE = 400


@dataclass(frozen=True)
class FiltrosIndicadores:
    nivel: str = ''
    facultad: str = ''
    cod_fac: str = ''
    cod_eap: str = ''
    anio_desde: Optional[int] = None
    anio_hasta: Optional[int] = None


@dataclass(frozen=True)
class FilaIndicador:
    codigo: str
    apellido_paterno: str
    apellido_materno: str
    nombres: str
    facultad: str
    programa: str
    anio_egreso: Optional[int]
    sem_egreso: str
    condicion: str
    tiempo_estudio: str
    nota_promedio: str
    creditos: str
    telefono: str
    email: str
    fecha_nacimiento: str
    fecha_bachiller: str
    fecha_titulo: str
    maestria: str
    mencion_maestria: str
    fecha_maestria: str
    doctorado: str
    mencion_doctorado: str
    fecha_doctorado: str
    registrado: bool
    egresado_id: Optional[int]
    encuestas_pendientes: int
    encuestas_ok: bool
    fecha_registro: str = ''


@dataclass
class ResultadoIndicadores:
    cargado: bool = False
    total_sql: int = 0
    registrados: int = 0
    no_registrados: int = 0
    pct_avance: float = 0.0
    encuestas_ok: int = 0
    encuestas_pendientes: int = 0
    filas: List[FilaIndicador] = field(default_factory=list)
    sql_disponible: bool = True
    error: str = ''
    filtros: FiltrosIndicadores = field(default_factory=FiltrosIndicadores)


def _pct(parte: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round((parte * 100.0) / total, 2)


def _clave_trayectoria(codigo: str, id_gen: str, cod_fac: str, cod_eap: str) -> Tuple[str, str, str, str]:
    return (
        (codigo or '').strip().lower(),
        (id_gen or '').strip().lower(),
        (cod_fac or '').strip().lower(),
        (cod_eap or '').strip().lower(),
    )


def _clasificar_nivel(id_niv: str, escuela: str, facultad: str) -> Tuple[str, str]:
    """Devuelve (clave_filtro, etiqueta_interna pregrado/posgrado)."""
    nivel, tipo_pg, _prog = _mapear_nivel_desde_sql(id_niv, escuela, facultad)
    if tipo_pg == ProgramaAcademico.TIPO_SEGUNDAS_ESPECIALIDADES or _coerce_str(id_niv) == '5':
        return NIVEL_SEGUNDA, Egresado.NIVEL_ACADEMICO_POSGRADO
    if nivel == Egresado.NIVEL_ACADEMICO_POSGRADO:
        return NIVEL_POSGRADO, Egresado.NIVEL_ACADEMICO_POSGRADO
    return NIVEL_PREGRADO, Egresado.NIVEL_ACADEMICO_PREGRADO


def _fmt_num(value: Any) -> str:
    if value is None or str(value).strip().upper() in ('', 'NULL'):
        return '—'
    try:
        num = float(value)
        if num == int(num):
            return str(int(num))
        return f'{num:.2f}'
    except (TypeError, ValueError):
        return str(value).strip() or '—'


def _sem_egreso_romano(value: Any) -> str:
    """Sem_Egre 1/01 → I, 2/02 → II; vacío si no aplica."""
    if value is None:
        return ''
    texto = str(value).strip()
    if not texto or texto.upper() == 'NULL':
        return ''
    # Tomar dígitos iniciales (p. ej. '01', '1', '2.0')
    digitos = ''
    for ch in texto:
        if ch.isdigit():
            digitos += ch
        elif digitos:
            break
    if not digitos:
        return ''
    try:
        n = int(digitos)
    except ValueError:
        return ''
    if n == 1:
        return 'I'
    if n == 2:
        return 'II'
    return ''


def _fmt_fecha_sql(value: Any) -> str:
    """Fecha SQL → ISO; ignora centinelas 1900-01-01."""
    if value is None:
        return ''
    if isinstance(value, datetime):
        if value.year <= 1900:
            return ''
        return value.date().isoformat()
    if isinstance(value, date):
        if value.year <= 1900:
            return ''
        return value.isoformat()
    texto = _coerce_str(value)
    return texto


def _fmt_datetime_local(value: Any) -> str:
    """DateTime aware/naive → 'YYYY-MM-DD HH:MM:SS' en zona local."""
    if value is None:
        return ''
    if isinstance(value, datetime):
        dt = timezone.localtime(value) if timezone.is_aware(value) else value
        return dt.strftime('%Y-%m-%d %H:%M:%S')
    return _coerce_str(value)


def _fecha_sql_orden(value: Any) -> date:
    """Clave de orden para elegir la Fech_Exp más reciente."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.min


def _programa_grado(
    escuela_corr: str,
    denominacion: str,
    desc_eap: str,
) -> str:
    return escuela_corr or denominacion or desc_eap or ''


def _grados_vacios() -> Dict[str, str]:
    return {
        'fecha_bachiller': '',
        'fecha_titulo': '',
        'maestria': '',
        'mencion_maestria': '',
        'fecha_maestria': '',
        'doctorado': '',
        'mencion_doctorado': '',
        'fecha_doctorado': '',
    }


def catalogo_facultades_programas() -> Dict[str, Any]:
    """Catálogo local para filtros cascada: nivel → facultades → programas."""
    programas = list(
        ProgramaAcademico.objects.filter(activo=True).order_by('facultad', 'orden', 'nombre')
    )
    por_nivel: Dict[str, Dict[str, List[dict]]] = {
        NIVEL_PREGRADO: {},
        NIVEL_POSGRADO: {},
        NIVEL_SEGUNDA: {},
    }
    for p in programas:
        if p.tipo_posgrado == ProgramaAcademico.TIPO_SEGUNDAS_ESPECIALIDADES:
            clave_nivel = NIVEL_SEGUNDA
        elif p.nivel == ProgramaAcademico.NIVEL_POSGRADO:
            clave_nivel = NIVEL_POSGRADO
        else:
            clave_nivel = NIVEL_PREGRADO
        fac = (p.facultad or '').strip() or 'Sin facultad'
        por_nivel[clave_nivel].setdefault(fac, []).append(
            {
                'cod_fac': p.cod_fac,
                'cod_eap': p.cod_eap,
                'nombre': p.nombre,
                'value': f'{p.cod_fac}|{p.cod_eap}',
            }
        )
    return por_nivel


def anios_disponibles_filtro() -> List[int]:
    config = ConfiguracionLoginEgresado.get_solo()
    minimo = int(config.anio_egreso_desde or config.ANIO_EGRESO_DESDE_DEFAULT)
    from datetime import date

    maximo = max(date.today().year + 1, minimo)
    return list(range(maximo, minimo - 1, -1))


def parsear_filtros_request(data) -> FiltrosIndicadores:
    nivel = (data.get('nivel') or '').strip()
    if nivel not in {NIVEL_PREGRADO, NIVEL_POSGRADO, NIVEL_SEGUNDA}:
        nivel = ''
    facultad = (data.get('facultad') or '').strip()
    programa = (data.get('programa') or '').strip()
    cod_fac = ''
    cod_eap = ''
    if '|' in programa:
        partes = programa.split('|', 1)
        cod_fac = partes[0].strip()
        cod_eap = partes[1].strip()

    def _anio(raw: Any) -> Optional[int]:
        texto = str(raw or '').strip()
        if not texto.isdigit():
            return None
        return int(texto)

    return FiltrosIndicadores(
        nivel=nivel,
        facultad=facultad,
        cod_fac=cod_fac,
        cod_eap=cod_eap,
        anio_desde=_anio(data.get('desde')),
        anio_hasta=_anio(data.get('hasta')),
    )


def filtros_listos_para_cargar(filtros: FiltrosIndicadores) -> bool:
    if not filtros.nivel:
        return False
    if filtros.anio_desde is None or filtros.anio_hasta is None:
        return False
    if filtros.anio_desde > filtros.anio_hasta:
        return False
    return True


def _codigo_sql_padded(value: Any) -> str:
    """
    Normaliza Cod_Fac / Cod_EAP al formato de producción (2 dígitos con cero).
    Ej.: '9' -> '09', 2 -> '02', '11' -> '11'.
    """
    texto = _coerce_str(value)
    if texto.isdigit():
        return texto.zfill(2)
    return texto


def _cod_fac_por_nombre_facultad(facultad: str) -> List[str]:
    """Resuelve Cod_Fac locales para filtrar por código (índice) en vez de Desc_Facu."""
    nombre = (facultad or '').strip()
    if not nombre:
        return []
    codigos = (
        ProgramaAcademico.objects.filter(activo=True, facultad=nombre)
        .exclude(cod_fac='')
        .values_list('cod_fac', flat=True)
        .distinct()
    )
    vistos: Set[str] = set()
    ordenados: List[str] = []
    for raw in codigos:
        c = _codigo_sql_padded(raw)
        if c and c not in vistos:
            vistos.add(c)
            ordenados.append(c)
    return ordenados


def _buscar_personas_por_codigos(codigos: Sequence[str]) -> Dict[str, Dict[str, str]]:
    """Mapa codigo_norm -> datos de Persona (identidad + contacto)."""
    unicos: List[str] = []
    vistos: Set[str] = set()
    for c in codigos:
        clave = _coerce_str(c)
        if clave and clave not in vistos:
            vistos.add(clave)
            unicos.append(clave)
    if not unicos:
        return {}

    por_codigo: Dict[str, Dict[str, str]] = {}
    for i in range(0, len(unicos), _PERSONA_LOTE):
        lote = unicos[i : i + _PERSONA_LOTE]
        ph = ', '.join('?' for _ in lote)
        query = LISTAR_PERSONAS_POR_CODIGOS_SQL.format(codigos_ph=ph)
        try:
            rows = fetch_all(query, list(lote))
        except Exception as exc:
            raise SQLServerLookupError(str(exc)) from exc
        for row in rows:
            codigo = _coerce_str(row[0])
            if not codigo:
                continue
            email = _coerce_str(row[6]) or _coerce_str(row[7])
            por_codigo[codigo.lower()] = {
                'dni': normalize_dni(_coerce_str(row[1])),
                'apellido_paterno': _coerce_str(row[2]),
                'apellido_materno': _coerce_str(row[3]),
                'nombres': _coerce_str(row[4]),
                'telefono': _coerce_str(row[5]),
                'email': email,
                'fecha_nacimiento': _fmt_fecha_sql(row[8]),
            }
    return por_codigo


def _buscar_grados_por_codigos(codigos: Sequence[str]) -> Dict[str, Dict[str, str]]:
    """
    Mapa codigo_norm -> fechas/programas de grado (Fech_Exp).
    Un código puede tener varios Id_Grado; se toma el de Fech_Exp más reciente.
    """
    unicos: List[str] = []
    vistos: Set[str] = set()
    for c in codigos:
        clave = _coerce_str(c)
        if clave and clave not in vistos:
            vistos.add(clave)
            unicos.append(clave)
    if not unicos:
        return {}

    # codigo -> id_grado -> (fecha_orden, payload)
    mejores: Dict[str, Dict[str, Tuple[date, Dict[str, str]]]] = {}
    for i in range(0, len(unicos), _GRADO_LOTE):
        lote = unicos[i : i + _GRADO_LOTE]
        ph = ', '.join('?' for _ in lote)
        query = LISTAR_GRADOS_POR_CODIGOS_SQL.format(codigos_ph=ph)
        try:
            rows = fetch_all(query, list(lote))
        except Exception as exc:
            raise SQLServerLookupError(str(exc)) from exc
        for row in rows:
            codigo = _coerce_str(row[0])
            id_grado = normalizar_id_grado(row[1])
            if not codigo or id_grado not in (
                ID_GRADO_BACHILLER,
                ID_GRADO_TITULO,
                ID_GRADO_MAESTRIA,
                ID_GRADO_DOCTORADO,
            ):
                continue
            fecha_txt = _fmt_fecha_sql(row[2])
            programa = _programa_grado(
                _coerce_str(row[3]),
                _coerce_str(row[5]),
                _coerce_str(row[6]),
            )
            mencion = _coerce_str(row[4])
            clave = codigo.lower()
            por_grado = mejores.setdefault(clave, {})
            orden = _fecha_sql_orden(row[2])
            actual = por_grado.get(id_grado)
            if actual is None or orden >= actual[0]:
                por_grado[id_grado] = (
                    orden,
                    {
                        'fecha': fecha_txt,
                        'programa': programa,
                        'mencion': mencion,
                    },
                )

    resultado: Dict[str, Dict[str, str]] = {}
    for clave, por_grado in mejores.items():
        out = _grados_vacios()
        bach = por_grado.get(ID_GRADO_BACHILLER)
        if bach:
            out['fecha_bachiller'] = bach[1]['fecha']
        tit = por_grado.get(ID_GRADO_TITULO)
        if tit:
            out['fecha_titulo'] = tit[1]['fecha']
        mae = por_grado.get(ID_GRADO_MAESTRIA)
        if mae:
            out['maestria'] = mae[1]['programa']
            out['mencion_maestria'] = mae[1]['mencion']
            out['fecha_maestria'] = mae[1]['fecha']
        doc = por_grado.get(ID_GRADO_DOCTORADO)
        if doc:
            out['doctorado'] = doc[1]['programa']
            out['mencion_doctorado'] = doc[1]['mencion']
            out['fecha_doctorado'] = doc[1]['fecha']
        resultado[clave] = out
    return resultado


def listar_alumnos_sql_cobertura(
    *,
    anio_desde: int,
    anio_hasta: int,
    situaciones: Sequence[str],
    nivel: str = '',
    facultad: str = '',
    cod_fac: str = '',
    cod_eap: str = '',
) -> List[Dict[str, Any]]:
    """
    Cobertura en 2 pasos (producción-friendly):
      1) alumnos filtrados + Escuela/Facultad/Situa (sin Persona, sin DISTINCT)
      2) Persona en lotes por Codigo / Id_Alumno
    """
    if not situaciones:
        return []
    situaciones_int: List[int] = []
    vistos_sit: Set[int] = set()
    for raw in situaciones:
        try:
            valor = int(raw)
        except (TypeError, ValueError):
            continue
        if valor not in vistos_sit:
            vistos_sit.add(valor)
            situaciones_int.append(valor)
    if not situaciones_int:
        return []

    situaciones_ph = ', '.join('?' for _ in situaciones_int)
    extras: List[str] = []
    params: List[Any] = list(situaciones_int)
    params.extend([int(anio_desde), int(anio_hasta)])

    ids_niv = _NIVEL_A_ID_NIV.get(nivel or '', ())
    if ids_niv:
        extras.append(
            f"AND CAST(e.Id_Niv_Acad AS INT) IN ({', '.join('?' for _ in ids_niv)})"
        )
        params.extend([int(x) for x in ids_niv])

    if cod_fac and cod_eap:
        # En producción Cod_Fac/Cod_EAP suelen ir con cero a la izquierda ('09').
        # El catálogo puede traer '9'; se normaliza a 2 dígitos y se acepta
        # también el valor sin padding por si la columna es numérica.
        fac_pad = _codigo_sql_padded(cod_fac)
        eap_pad = _codigo_sql_padded(cod_eap)
        fac_raw = _coerce_str(cod_fac)
        eap_raw = _coerce_str(cod_eap)
        extras.append(
            'AND ('
            'LTRIM(RTRIM(CAST(a.Cod_Fac AS VARCHAR(10)))) = ?'
            ' OR LTRIM(RTRIM(CAST(a.Cod_Fac AS VARCHAR(10)))) = ?'
            ' OR CAST(a.Cod_Fac AS INT) = ?'
            ')'
        )
        extras.append(
            'AND ('
            'LTRIM(RTRIM(CAST(a.Cod_EAP AS VARCHAR(10)))) = ?'
            ' OR LTRIM(RTRIM(CAST(a.Cod_EAP AS VARCHAR(10)))) = ?'
            ' OR CAST(a.Cod_EAP AS INT) = ?'
            ')'
        )
        try:
            fac_int = int(fac_raw)
        except (TypeError, ValueError):
            fac_int = -1
        try:
            eap_int = int(eap_raw)
        except (TypeError, ValueError):
            eap_int = -1
        params.extend([fac_pad, fac_raw, fac_int, eap_pad, eap_raw, eap_int])
    elif facultad:
        codigos_fac = _cod_fac_por_nombre_facultad(facultad)
        if codigos_fac:
            # Cada código: padded, crudo y numérico.
            partes: List[str] = []
            for c in codigos_fac:
                partes.append('LTRIM(RTRIM(CAST(a.Cod_Fac AS VARCHAR(10)))) = ?')
                params.append(c)
                crudo = c.lstrip('0') or '0'
                if crudo != c:
                    partes.append('LTRIM(RTRIM(CAST(a.Cod_Fac AS VARCHAR(10)))) = ?')
                    params.append(crudo)
                try:
                    partes.append('CAST(a.Cod_Fac AS INT) = ?')
                    params.append(int(c))
                except (TypeError, ValueError):
                    pass
            extras.append('AND (' + ' OR '.join(partes) + ')')
        else:
            # Fallback si el catálogo local no tiene códigos para ese nombre.
            extras.append('AND LTRIM(RTRIM(CAST(f.Desc_Facu AS VARCHAR(180)))) = ?')
            params.append(facultad)

    query = LISTAR_ALUMNOS_COBERTURA_SQL.format(
        situaciones_ph=situaciones_ph,
        filtros_extra='\n  '.join(extras),
    )
    try:
        rows = fetch_all(query, params)
    except Exception as exc:
        raise SQLServerLookupError(str(exc)) from exc

    borradores: List[Dict[str, Any]] = []
    vistos: Set[Tuple[str, str, str, str]] = set()
    claves_persona: List[str] = []
    for row in rows:
        codigo = _coerce_str(row[0])
        id_gen = _coerce_str(row[1])
        cod_fac_row = _coerce_str(row[2])
        cod_eap_row = _coerce_str(row[3])
        clave = _clave_trayectoria(codigo, id_gen, cod_fac_row, cod_eap_row)
        if not codigo or clave in vistos:
            continue
        vistos.add(clave)
        id_alumno = _coerce_str(row[9])
        escuela = _coerce_str(row[7])
        facultad_row = _coerce_str(row[8])
        id_niv = _coerce_str(row[6])
        nivel_filtro, _nivel_interno = _clasificar_nivel(id_niv, escuela, facultad_row)
        anio_raw = row[4]
        try:
            anio_egreso = int(anio_raw) if anio_raw is not None else None
        except (TypeError, ValueError):
            anio_egreso = None
        borradores.append(
            {
                'codigo': codigo,
                'id_gen': id_gen,
                'cod_fac': cod_fac_row,
                'cod_eap': cod_eap_row,
                'id_alumno': id_alumno,
                'anio_egreso': anio_egreso,
                'sem_egreso': _sem_egreso_romano(row[5]),
                'id_niv_acad': id_niv,
                'escuela': escuela,
                'facultad': facultad_row,
                'condicion': _coerce_str(row[10]) or '—',
                'tiempo_estudio': _coerce_str(row[11]) or '—',
                'nota_promedio': _fmt_num(row[12]),
                'creditos': _fmt_num(row[13]),
                'nivel_filtro': nivel_filtro,
            }
        )
        claves_persona.append(codigo)
        if id_alumno and id_alumno.lower() != codigo.lower():
            claves_persona.append(id_alumno)

    personas = _buscar_personas_por_codigos(claves_persona)
    grados = _buscar_grados_por_codigos(claves_persona)

    resultado: List[Dict[str, Any]] = []
    for item in borradores:
        codigo_l = (item['codigo'] or '').lower()
        id_alumno_l = (item.get('id_alumno') or '').lower()
        persona = personas.get(codigo_l) or personas.get(id_alumno_l)
        if persona:
            item['dni'] = persona.get('dni') or ''
            item['apellido_paterno'] = persona.get('apellido_paterno') or ''
            item['apellido_materno'] = persona.get('apellido_materno') or ''
            item['nombres'] = persona.get('nombres') or ''
            item['telefono'] = persona.get('telefono') or ''
            item['email'] = persona.get('email') or ''
            item['fecha_nacimiento'] = persona.get('fecha_nacimiento') or ''
        else:
            item['dni'] = ''
            item['apellido_paterno'] = ''
            item['apellido_materno'] = ''
            item['nombres'] = ''
            item['telefono'] = ''
            item['email'] = ''
            item['fecha_nacimiento'] = ''
        grado = grados.get(codigo_l) or grados.get(id_alumno_l) or _grados_vacios()
        item.update(grado)
        resultado.append(item)
    return resultado


def _indices_locales() -> Tuple[
    Set[str],
    Set[Tuple[str, str, str, str]],
    Dict[str, int],
    Dict[str, int],
    Dict[Tuple[str, str, str, str], int],
]:
    dnis: Set[str] = set()
    claves: Set[Tuple[str, str, str, str]] = set()
    codigo_a_id: Dict[str, int] = {}
    dni_a_id: Dict[str, int] = {}
    clave_a_id: Dict[Tuple[str, str, str, str], int] = {}

    for egresado in Egresado.objects.all().only('id', 'dni', 'codigo'):
        dni = normalize_dni(egresado.dni)
        if dni:
            dnis.add(dni)
            dni_a_id[dni] = egresado.pk
        codigo_plano = (egresado.codigo or '').strip().lower()
        if codigo_plano:
            codigo_a_id.setdefault(codigo_plano, egresado.pk)

    for t in EgresadoTrayectoria.objects.all().only(
        'egresado_id', 'codigo', 'id_gen', 'cod_fac', 'cod_eap'
    ):
        codigo = (t.codigo or '').strip().lower()
        if codigo:
            codigo_a_id.setdefault(codigo, t.egresado_id)
        clave = _clave_trayectoria(t.codigo or '', t.id_gen or '', t.cod_fac or '', t.cod_eap or '')
        if clave[0]:
            claves.add(clave)
            clave_a_id.setdefault(clave, t.egresado_id)

    return dnis, claves, codigo_a_id, dni_a_id, clave_a_id


def _egresado_id_para_alumno(
    alumno: Dict[str, Any],
    *,
    dnis: Set[str],
    claves: Set[Tuple[str, str, str, str]],
    codigo_a_id: Dict[str, int],
    dni_a_id: Dict[str, int],
    clave_a_id: Dict[Tuple[str, str, str, str], int],
) -> Optional[int]:
    dni = alumno.get('dni') or ''
    if dni and dni in dnis:
        return dni_a_id.get(dni)
    clave = _clave_trayectoria(
        alumno.get('codigo') or '',
        alumno.get('id_gen') or '',
        alumno.get('cod_fac') or '',
        alumno.get('cod_eap') or '',
    )
    if clave in claves and clave[1] and clave[2] and clave[3]:
        return clave_a_id.get(clave)
    codigo = (alumno.get('codigo') or '').strip().lower()
    if codigo and codigo in codigo_a_id:
        return codigo_a_id.get(codigo)
    return None


def consultar_indicadores(filtros: FiltrosIndicadores) -> ResultadoIndicadores:
    resultado = ResultadoIndicadores(filtros=filtros)
    if not filtros_listos_para_cargar(filtros):
        return resultado

    config = ConfiguracionLoginEgresado.get_solo()
    situaciones = config.situaciones_como_texto()
    try:
        alumnos = listar_alumnos_sql_cobertura(
            anio_desde=int(filtros.anio_desde),
            anio_hasta=int(filtros.anio_hasta),
            situaciones=situaciones,
            nivel=filtros.nivel,
            facultad=filtros.facultad,
            cod_fac=filtros.cod_fac,
            cod_eap=filtros.cod_eap,
        )
    except SQLServerLookupError as exc:
        resultado.sql_disponible = False
        resultado.error = str(exc) or 'No se pudo consultar SQL Server.'
        resultado.cargado = True
        return resultado

    alumnos = [a for a in alumnos if a.get('nivel_filtro') == filtros.nivel]
    dnis, claves, codigo_a_id, dni_a_id, clave_a_id = _indices_locales()

    egresado_ids: Set[int] = set()
    filas: List[FilaIndicador] = []
    registrados = 0

    for alumno in alumnos:
        egresado_id = _egresado_id_para_alumno(
            alumno,
            dnis=dnis,
            claves=claves,
            codigo_a_id=codigo_a_id,
            dni_a_id=dni_a_id,
            clave_a_id=clave_a_id,
        )
        registrado = bool(egresado_id)
        if registrado:
            registrados += 1
            egresado_ids.add(egresado_id)  # type: ignore[arg-type]

        pendientes = 0
        ok = False
        fecha_registro = ''
        if egresado_id:
            egresado = Egresado.objects.filter(pk=egresado_id).first()
            if egresado:
                pendientes_list = encuestas_obligatorias_pendientes_para_egresado(egresado)
                pendientes = len(pendientes_list)
                ok = pendientes == 0
                fecha_registro = _fmt_datetime_local(egresado.registrado_en)

        filas.append(
            FilaIndicador(
                codigo=alumno.get('codigo') or '',
                apellido_paterno=alumno.get('apellido_paterno') or '',
                apellido_materno=alumno.get('apellido_materno') or '',
                nombres=alumno.get('nombres') or '',
                facultad=alumno.get('facultad') or '',
                programa=alumno.get('escuela') or '',
                anio_egreso=alumno.get('anio_egreso'),
                sem_egreso=alumno.get('sem_egreso') or '',
                condicion=alumno.get('condicion') or '—',
                tiempo_estudio=alumno.get('tiempo_estudio') or '—',
                nota_promedio=alumno.get('nota_promedio') or '—',
                creditos=alumno.get('creditos') or '—',
                telefono=alumno.get('telefono') or '',
                email=alumno.get('email') or '',
                fecha_nacimiento=alumno.get('fecha_nacimiento') or '',
                fecha_bachiller=alumno.get('fecha_bachiller') or '',
                fecha_titulo=alumno.get('fecha_titulo') or '',
                maestria=alumno.get('maestria') or '',
                mencion_maestria=alumno.get('mencion_maestria') or '',
                fecha_maestria=alumno.get('fecha_maestria') or '',
                doctorado=alumno.get('doctorado') or '',
                mencion_doctorado=alumno.get('mencion_doctorado') or '',
                fecha_doctorado=alumno.get('fecha_doctorado') or '',
                registrado=registrado,
                egresado_id=egresado_id,
                encuestas_pendientes=pendientes,
                encuestas_ok=ok,
                fecha_registro=fecha_registro,
            )
        )

    encuestas_ok = sum(1 for f in filas if f.registrado and f.encuestas_ok)
    encuestas_pend = sum(1 for f in filas if f.registrado and not f.encuestas_ok)
    total = len(filas)

    resultado.cargado = True
    resultado.total_sql = total
    resultado.registrados = registrados
    resultado.no_registrados = max(0, total - registrados)
    resultado.pct_avance = _pct(registrados, total)
    resultado.encuestas_ok = encuestas_ok
    resultado.encuestas_pendientes = encuestas_pend
    resultado.filas = filas
    return resultado


def workbook_indicadores(resultado: ResultadoIndicadores) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = 'Indicadores'
    ws.append(
        [
            'Código',
            'Ap. paterno',
            'Ap. materno',
            'Nombres',
            'Facultad',
            'Programa',
            'Año egreso',
            'Semestre egreso',
            'Condición',
            'Tiempo de estudios',
            'Nota promedio',
            'Créditos',
            'Teléfono/Celular',
            'E-mail',
            'Fecha de nacimiento',
            'Fecha bachiller',
            'Fecha de título',
            'Maestría',
            'Mención maestría',
            'Fecha grado maestría',
            'Doctorado',
            'Mención doctorado',
            'Fecha grado doctorado',
            'Registrado',
            'Encuestas obligatorias',
            'Fecha y hora de registro',
        ]
    )
    for fila in resultado.filas:
        if fila.registrado:
            estado_enc = 'Al día' if fila.encuestas_ok else f'Pendientes: {fila.encuestas_pendientes}'
        else:
            estado_enc = '—'
        ws.append(
            [
                fila.codigo,
                fila.apellido_paterno,
                fila.apellido_materno,
                fila.nombres,
                fila.facultad,
                fila.programa,
                fila.anio_egreso or '',
                fila.sem_egreso or '',
                fila.condicion,
                fila.tiempo_estudio,
                fila.nota_promedio,
                fila.creditos,
                fila.telefono,
                fila.email,
                fila.fecha_nacimiento,
                fila.fecha_bachiller,
                fila.fecha_titulo,
                fila.maestria,
                fila.mencion_maestria,
                fila.fecha_maestria,
                fila.doctorado,
                fila.mencion_doctorado,
                fila.fecha_doctorado,
                'Sí' if fila.registrado else 'No',
                estado_enc,
                fila.fecha_registro,
            ]
        )
    return wb


# Compatibilidad con tests antiguos (resumen pregrado/posgrado sin filtros de UI).
@dataclass(frozen=True)
class IndicadoresNivel:
    nivel: str
    etiqueta: str
    total_sql: int
    registrados: int
    no_registrados: int
    pct_registrados: float
    registrados_encuestas_ok: int
    registrados_encuestas_pendientes: int
    pct_encuestas_ok: float


@dataclass(frozen=True)
class ResumenIndicadoresCobertura:
    anio_egreso_desde: int
    situaciones: List[str]
    sql_disponible: bool
    pregrado: IndicadoresNivel
    posgrado: IndicadoresNivel
    error: str = ''


def calcular_indicadores_cobertura(
    *,
    anio_egreso_desde: Optional[int] = None,
    situaciones: Optional[Sequence[str]] = None,
) -> ResumenIndicadoresCobertura:
    """Resumen global (sin UI de filtros). Conservado para compatibilidad."""
    config = ConfiguracionLoginEgresado.get_solo()
    anio = int(anio_egreso_desde or config.anio_egreso_desde or config.ANIO_EGRESO_DESDE_DEFAULT)
    sits = list(situaciones) if situaciones is not None else config.situaciones_como_texto()
    from datetime import date

    anio_hasta = max(date.today().year + 1, anio)

    def _vacio(clave: str, etiqueta: str) -> IndicadoresNivel:
        return IndicadoresNivel(
            nivel=clave,
            etiqueta=etiqueta,
            total_sql=0,
            registrados=0,
            no_registrados=0,
            pct_registrados=0.0,
            registrados_encuestas_ok=0,
            registrados_encuestas_pendientes=0,
            pct_encuestas_ok=0.0,
        )

    try:
        alumnos = listar_alumnos_sql_cobertura(
            anio_desde=anio,
            anio_hasta=anio_hasta,
            situaciones=sits,
        )
    except SQLServerLookupError as exc:
        return ResumenIndicadoresCobertura(
            anio_egreso_desde=anio,
            situaciones=sits,
            sql_disponible=False,
            pregrado=_vacio(NIVEL_PREGRADO, 'Pregrado'),
            posgrado=_vacio(NIVEL_POSGRADO, 'Posgrado'),
            error=str(exc) or 'No se pudo consultar SQL Server.',
        )

    def _resumen_nivel(clave: str, etiqueta: str) -> IndicadoresNivel:
        subset = [a for a in alumnos if a.get('nivel_filtro') == clave]
        dnis, claves, codigo_a_id, dni_a_id, clave_a_id = _indices_locales()
        egresado_ids: Set[int] = set()
        registrados = 0
        for alumno in subset:
            egresado_id = _egresado_id_para_alumno(
                alumno,
                dnis=dnis,
                claves=claves,
                codigo_a_id=codigo_a_id,
                dni_a_id=dni_a_id,
                clave_a_id=clave_a_id,
            )
            if egresado_id:
                registrados += 1
                egresado_ids.add(egresado_id)
        encuestas_ok = 0
        if egresado_ids:
            for egresado in Egresado.objects.filter(pk__in=egresado_ids):
                if not encuestas_obligatorias_pendientes_para_egresado(egresado):
                    encuestas_ok += 1
        total = len(subset)
        return IndicadoresNivel(
            nivel=clave,
            etiqueta=etiqueta,
            total_sql=total,
            registrados=registrados,
            no_registrados=max(0, total - registrados),
            pct_registrados=_pct(registrados, total),
            registrados_encuestas_ok=encuestas_ok,
            registrados_encuestas_pendientes=max(0, len(egresado_ids) - encuestas_ok),
            pct_encuestas_ok=_pct(encuestas_ok, len(egresado_ids)),
        )

    return ResumenIndicadoresCobertura(
        anio_egreso_desde=anio,
        situaciones=sits,
        sql_disponible=True,
        pregrado=_resumen_nivel(NIVEL_PREGRADO, 'Pregrado'),
        posgrado=_resumen_nivel(NIVEL_POSGRADO, 'Posgrado'),
    )
