from typing import Any, Dict, Iterable, List, Set

from .models import Encuesta, Egresado, Pregunta, ReglaOcultacionPregunta


def reglas_para_encuesta(encuesta: Encuesta) -> List[ReglaOcultacionPregunta]:
    return list(
        ReglaOcultacionPregunta.objects.filter(encuesta=encuesta)
        .select_related('pregunta_disparadora', 'opcion')
        .prefetch_related('preguntas_ocultas')
    )


def evaluar_preguntas_ocultas(
    reglas: Iterable[ReglaOcultacionPregunta],
    post_data: Any,
) -> Set[int]:
    ocultas: Set[int] = set()
    for regla in reglas:
        key = f'pregunta_{regla.pregunta_disparadora_id}'
        valor = (post_data.get(key) or '').strip()
        if not valor:
            continue
        try:
            opcion_id = int(valor)
        except (TypeError, ValueError):
            continue
        if opcion_id == regla.opcion_id:
            ocultas.update(regla.preguntas_ocultas.values_list('pk', flat=True))
    return ocultas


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


def reglas_a_json(reglas: Iterable[ReglaOcultacionPregunta]) -> List[Dict[str, Any]]:
    resultado: List[Dict[str, Any]] = []
    for regla in reglas:
        resultado.append({
            'pregunta_disparadora_id': regla.pregunta_disparadora_id,
            'opcion_id': regla.opcion_id,
            'preguntas_ocultas_ids': list(
                regla.preguntas_ocultas.values_list('pk', flat=True)
            ),
        })
    return resultado
