"""Catálogo de programas de posgrado UNHEVAL (MySQL con fallback estático)."""

from typing import Dict, List, Optional, Tuple

from django.db import DatabaseError

ProgramaCatalogo = Tuple[str, str]

TIPO_MAESTRIA = 'maestria'
TIPO_DOCTORADO = 'doctorado'
TIPO_SEGUNDAS_ESPECIALIDADES = 'segundas_especialidades'

TIPO_POSGRADO_CHOICES = [
    (TIPO_MAESTRIA, 'Maestría'),
    (TIPO_DOCTORADO, 'Doctorado'),
    (TIPO_SEGUNDAS_ESPECIALIDADES, 'Segundas especialidades'),
]

PROGRAMAS_POSGRADO: Dict[str, List[ProgramaCatalogo]] = {
    TIPO_MAESTRIA: [
        ('M01', 'MAESTRÍA EN ADMINISTRACIÓN'),
        ('M02', 'MAESTRÍA EN EDUCACIÓN'),
        ('M03', 'MAESTRÍA EN INGENIERÍA DE SISTEMAS'),
        ('M04', 'MAESTRÍA EN SALUD PÚBLICA'),
        ('M05', 'MAESTRÍA EN GESTIÓN AMBIENTAL'),
    ],
    TIPO_DOCTORADO: [
        ('D01', 'DOCTORADO EN CIENCIAS DE LA EDUCACIÓN'),
        ('D02', 'DOCTORADO EN INGENIERÍA'),
        ('D03', 'DOCTORADO EN CIENCIAS DE LA SALUD'),
        ('D04', 'DOCTORADO EN CIENCIAS SOCIALES'),
    ],
    TIPO_SEGUNDAS_ESPECIALIDADES: [
        ('SE01', 'SEGUNDA ESPECIALIDAD EN MEDICINA INTERNA'),
        ('SE02', 'SEGUNDA ESPECIALIDAD EN CIRUGÍA GENERAL'),
        ('SE03', 'SEGUNDA ESPECIALIDAD EN PEDIATRÍA'),
        ('SE04', 'SEGUNDA ESPECIALIDAD EN GINECOLOGÍA Y OBSTETRICIA'),
    ],
}

_NOMBRES_ESTATICOS_POR_TIPO: Dict[str, set] = {
    tipo: {nombre for _, nombre in programas}
    for tipo, programas in PROGRAMAS_POSGRADO.items()
}
_CODIGO_A_NOMBRE_POR_TIPO: Dict[str, Dict[str, str]] = {
    tipo: dict(programas) for tipo, programas in PROGRAMAS_POSGRADO.items()
}


def _programas_posgrado_bd(tipo: str):
    from .models import ProgramaAcademico

    return ProgramaAcademico.objects.filter(
        nivel=ProgramaAcademico.NIVEL_POSGRADO,
        tipo_posgrado=tipo,
        activo=True,
    ).order_by('orden', 'nombre')


def _usa_catalogo_bd(tipo: str) -> bool:
    from .models import ProgramaAcademico

    try:
        return ProgramaAcademico.objects.filter(
            nivel=ProgramaAcademico.NIVEL_POSGRADO,
            tipo_posgrado=tipo,
            activo=True,
        ).exists()
    except DatabaseError:
        return False


def listar_nombres_programas(tipo: str) -> List[str]:
    if _usa_catalogo_bd(tipo):
        return list(_programas_posgrado_bd(tipo).values_list('nombre', flat=True))
    return [nombre for _, nombre in PROGRAMAS_POSGRADO.get(tipo, [])]


def _nombres_validos_por_tipo(tipo: str) -> set[str]:
    return set(listar_nombres_programas(tipo))


def choices_programas_por_tipo(tipo: str) -> List[Tuple[str, str]]:
    if _usa_catalogo_bd(tipo):
        return [(p.nombre, p.nombre) for p in _programas_posgrado_bd(tipo)]
    programas = PROGRAMAS_POSGRADO.get(tipo, [])
    return [(nombre, f'{codigo} — {nombre}') for codigo, nombre in programas]


def programa_es_valido(tipo: str, value: str) -> bool:
    return (value or '').strip() in _nombres_validos_por_tipo(tipo)


def resolver_nombre_programa(tipo: str, value: str) -> Optional[str]:
    """Devuelve el nombre canónico si el valor es código o nombre del catálogo."""
    texto = (value or '').strip()
    if not texto or tipo not in dict(TIPO_POSGRADO_CHOICES):
        return None
    if texto in _nombres_validos_por_tipo(tipo):
        return texto
    if not _usa_catalogo_bd(tipo):
        codigo = texto.upper()
        return _CODIGO_A_NOMBRE_POR_TIPO.get(tipo, {}).get(codigo)
    return None


def tipo_posgrado_es_valido(value: str) -> bool:
    return value in {t for t, _ in TIPO_POSGRADO_CHOICES}


def programas_posgrado_para_json() -> Dict[str, List[List[str]]]:
    """Formato para encuesta-audiencia.js: {tipo: [[value, label], ...]}."""
    return {
        tipo: choices_programas_por_tipo(tipo)
        for tipo, _ in TIPO_POSGRADO_CHOICES
    }
