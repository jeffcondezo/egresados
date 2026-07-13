"""Catálogo de escuelas de pregrado UNHEVAL (MySQL con fallback estático)."""

from typing import Dict, List, Optional, Tuple

from django.db import DatabaseError

EscuelaCatalogo = Tuple[str, str]

ESCUELAS_CATALOGO: List[EscuelaCatalogo] = [
    ('P01', 'CIENCIAS ADMINISTRATIVAS'),
    ('P02', 'TURISMO Y HOTELERÍA'),
    ('P03', 'INGENIERÍA AGRONÓMICA'),
    ('P04', 'INGENIERÍA AGROINDUSTRIAL'),
    ('P05', 'CIENCIAS CONTABLES Y FINANCIERAS'),
    ('P06', 'EDUCACIÓN FÍSICA'),
    ('P07', 'EDUCACIÓN INICIAL'),
    ('P08', 'EDUCACIÓN PRIMARIA'),
    ('P09', 'BIOLOGIA, QUIMICA Y CIENCIAS DEL AMBIENTE'),
    ('P10', 'CIENCIAS HISTÓRICO SOCIALES Y GEOGRÁFICAS'),
    ('P11', 'FILOSOFÍA, PSICOLOGÍA Y CIENCIAS SOCIALES'),
    ('P12', 'LENGUA Y LITERATURA'),
    ('P13', 'MATEMÁTICA Y FÍSICA'),
    ('P14', 'ECONOMÍA'),
    ('P15', 'CIENCIAS DE LA COMUNICACIÓN SOCIAL'),
    ('P16', 'SOCIOLOGÍA'),
    ('P17', 'DERECHO Y CIENCIAS POLÍTICAS'),
    ('P18', 'ENFERMERÍA'),
    ('P19', 'ARQUITECTURA'),
    ('P20', 'INGENIERÍA CIVIL'),
    ('P21', 'INGENIERÍA DE SISTEMAS'),
    ('P22', 'INGENIERÍA INDUSTRIAL'),
    ('P23', 'MEDICINA HUMANA'),
    ('P24', 'ODONTOLOGÍA'),
    ('P25', 'MEDICINA VETERINARIA'),
    ('P26', 'OBSTETRICIA'),
    ('P27', 'PSICOLOGÍA'),
]

_NOMBRES_ESTATICOS = {nombre for _, nombre in ESCUELAS_CATALOGO}
_CODIGO_A_NOMBRE: Dict[str, str] = dict(ESCUELAS_CATALOGO)

GRUPO_ICACIT = 'icacit'
GRUPO_CONEAU = 'coneau'

CARRERAS_ICACIT: List[str] = [
    'INGENIERÍA AGROINDUSTRIAL',
    'INGENIERÍA AGRONÓMICA',
    'INGENIERÍA INDUSTRIAL',
    'INGENIERÍA CIVIL',
    'ARQUITECTURA',
]

_ICACIT_SET = set(CARRERAS_ICACIT)
CARRERAS_CONEAU: List[str] = [
    nombre for _, nombre in ESCUELAS_CATALOGO if nombre not in _ICACIT_SET
]


def _programas_pregrado_bd():
    from .models import ProgramaAcademico

    return ProgramaAcademico.objects.filter(
        nivel=ProgramaAcademico.NIVEL_PREGRADO,
        activo=True,
    ).order_by('orden', 'nombre')


def _usa_catalogo_bd() -> bool:
    from .models import ProgramaAcademico

    try:
        return ProgramaAcademico.objects.filter(
            nivel=ProgramaAcademico.NIVEL_PREGRADO,
            activo=True,
        ).exists()
    except DatabaseError:
        return False


def listar_nombres_escuelas() -> List[str]:
    if _usa_catalogo_bd():
        return list(_programas_pregrado_bd().values_list('nombre', flat=True))
    return [nombre for _, nombre in ESCUELAS_CATALOGO]


def _nombres_validos() -> set[str]:
    return set(listar_nombres_escuelas())


def choices_carreras_pregrado() -> List[Tuple[str, str]]:
    if _usa_catalogo_bd():
        return [(p.nombre, p.nombre) for p in _programas_pregrado_bd()]
    return [(nombre, f'{codigo} — {nombre}') for codigo, nombre in ESCUELAS_CATALOGO]


def choices_escuelas_formulario() -> List[Tuple[str, str]]:
    return [
        ('', '— Seleccione una escuela —'),
        *choices_carreras_pregrado(),
    ]


def escuela_es_valida(value: str) -> bool:
    return (value or '').strip() in _nombres_validos()


def resolver_nombre_escuela(value: str) -> Optional[str]:
    """Devuelve el nombre canónico si el valor es código o nombre del catálogo."""
    texto = (value or '').strip()
    if not texto:
        return None
    if texto in _nombres_validos():
        return texto
    if not _usa_catalogo_bd():
        codigo = texto.upper()
        return _CODIGO_A_NOMBRE.get(codigo)
    return None


def _carreras_coneau() -> List[str]:
    nombres = listar_nombres_escuelas()
    return [nombre for nombre in nombres if nombre not in _ICACIT_SET]


def obtener_grupos_pregrado() -> List[Tuple[str, str, List[str]]]:
    return [
        (GRUPO_ICACIT, 'ICACIT', [c for c in CARRERAS_ICACIT if c in _nombres_validos()]),
        (GRUPO_CONEAU, 'CONEAU', _carreras_coneau()),
    ]


def carreras_por_grupo_pregrado(grupo: str) -> List[str]:
    for clave, _, carreras in obtener_grupos_pregrado():
        if clave == grupo:
            return list(carreras)
    return []


def grupos_pregrado_para_ui() -> List[Tuple[str, str, int]]:
    return [
        (clave, etiqueta, len(carreras))
        for clave, etiqueta, carreras in obtener_grupos_pregrado()
    ]
