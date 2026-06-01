"""Catálogo oficial de escuelas profesionales UNHEVAL."""

from typing import Dict, List, Optional, Tuple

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

_NOMBRES_VALIDOS = {nombre for _, nombre in ESCUELAS_CATALOGO}
_CODIGO_A_NOMBRE: Dict[str, str] = dict(ESCUELAS_CATALOGO)


def choices_escuelas_formulario() -> List[Tuple[str, str]]:
    return [
        ('', '— Seleccione una escuela —'),
        *[(nombre, f'{codigo} — {nombre}') for codigo, nombre in ESCUELAS_CATALOGO],
    ]


def listar_nombres_escuelas() -> List[str]:
    return [nombre for _, nombre in ESCUELAS_CATALOGO]


def escuela_es_valida(value: str) -> bool:
    return (value or '').strip() in _NOMBRES_VALIDOS


def resolver_nombre_escuela(value: str) -> Optional[str]:
    """Devuelve el nombre canónico si el valor es código o nombre del catálogo."""
    texto = (value or '').strip()
    if not texto:
        return None
    if texto in _NOMBRES_VALIDOS:
        return texto
    codigo = texto.upper()
    return _CODIGO_A_NOMBRE.get(codigo)
