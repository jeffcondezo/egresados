from typing import Any, Dict, Iterable, List, Set

from .models import Encuesta, Egresado, Pregunta, ReglaVisibilidadPregunta


def reglas_para_encuesta(encuesta: Encuesta) -> List[ReglaVisibilidadPregunta]:
    return list(
        ReglaVisibilidadPregunta.objects.filter(encuesta=encuesta)
        .select_related('pregunta_disparadora', 'opcion')
        .prefetch_related('preguntas_visibles')
    )


def preguntas_condicionales_ids(reglas: Iterable[ReglaVisibilidadPregunta]) -> Set[int]:
    """Preguntas que participan en alguna regla y empiezan ocultas por defecto."""
    condicionales: Set[int] = set()
    for regla in reglas:
        condicionales.update(regla.preguntas_visibles.values_list('pk', flat=True))
    return condicionales


def evaluar_preguntas_ocultas(
    reglas: Iterable[ReglaVisibilidadPregunta],
    post_data: Any,
) -> Set[int]:
    """
    Devuelve los IDs de preguntas que deben permanecer ocultas.

    Las preguntas incluidas en reglas están ocultas por defecto y solo se muestran
    cuando el egresado elige la opción disparadora correspondiente.
    """
    reglas_list = list(reglas)
    condicionales = preguntas_condicionales_ids(reglas_list)
    if not condicionales:
        return set()

    visibles: Set[int] = set()
    for regla in reglas_list:
        key = f'pregunta_{regla.pregunta_disparadora_id}'
        valor = (post_data.get(key) or '').strip()
        if not valor:
            continue
        try:
            opcion_id = int(valor)
        except (TypeError, ValueError):
            continue
        if opcion_id == regla.opcion_id:
            visibles.update(regla.preguntas_visibles.values_list('pk', flat=True))

    return condicionales - visibles


def filtrar_preguntas_aplicables(
    preguntas: Iterable[Pregunta],
    egresado: Egresado,
    ocultas_ids: Set[int],
) -> List[Pregunta]:
    return [
        p
        for p in preguntas
        if p.visible_para_egresado(egresado) and p.pk not in ocultas_ids
    ]


def reglas_a_json(reglas: Iterable[ReglaVisibilidadPregunta]) -> List[Dict[str, Any]]:
    resultado: List[Dict[str, Any]] = []
    for regla in reglas:
        resultado.append({
            'pregunta_disparadora_id': regla.pregunta_disparadora_id,
            'opcion_id': regla.opcion_id,
            'preguntas_visibles_ids': list(
                regla.preguntas_visibles.values_list('pk', flat=True)
            ),
        })
    return resultado
