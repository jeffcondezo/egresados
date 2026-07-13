"""Política de edición y auditoría de respuestas de encuesta."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .models import (
    Encuesta,
    Egresado,
    EventoAuditoriaEncuesta,
    Pregunta,
    RespuestaEncuesta,
)


def puede_editar_respuesta(encuesta: Encuesta, egresado: Egresado) -> bool:
    if encuesta.estado != Encuesta.ESTADO_PUBLICADA:
        return False
    if not encuesta.permite_edicion_egresado:
        return False
    return RespuestaEncuesta.objects.filter(encuesta=encuesta, egresado=egresado).exists()


def _texto_legible_desde_saved(saved: dict, pregunta: Optional[Pregunta]) -> str:
    if not saved:
        return '—'
    tipo = saved.get('tipo')
    if tipo == 'unica':
        return saved.get('texto') or '—'
    if tipo in ('texto', 'entero', 'decimal'):
        valor = saved.get('valor')
        return str(valor) if valor is not None and valor != '' else '—'
    if tipo == 'multiple':
        textos = saved.get('textos') or []
        return ', '.join(textos) if textos else '—'
    if tipo == 'cursos_multiple':
        textos = saved.get('textos') or []
        return ', '.join(textos) if textos else '—'
    if tipo == 'matriz':
        celdas = saved.get('celdas') or {}
        if not pregunta:
            return '—'
        filas = {fila.pk: fila.texto for fila in pregunta.filas_matriz.all()}
        partes = []
        for fila_id, celda in sorted(celdas.items(), key=lambda item: int(item[0])):
            etiqueta_fila = filas.get(int(fila_id), f'Fila {fila_id}')
            partes.append(f'{etiqueta_fila}: {celda.get("texto", "—")}')
        return '; '.join(partes) if partes else '—'
    return '—'


def serializar_respuestas_legibles(respuesta_encuesta: RespuestaEncuesta) -> Dict[str, dict]:
    from .encuesta_respuestas import mapa_respuestas_guardadas

    mapa = mapa_respuestas_guardadas(respuesta_encuesta)
    preguntas = {
        pregunta.pk: pregunta
        for pregunta in respuesta_encuesta.encuesta.preguntas.prefetch_related(
            'filas_matriz',
        )
    }
    resultado: Dict[str, dict] = {}
    for pregunta_id, saved in mapa.items():
        pregunta = preguntas.get(pregunta_id)
        titulo = pregunta.titulo if pregunta else f'Pregunta {pregunta_id}'
        resultado[str(pregunta_id)] = {
            'pregunta_id': pregunta_id,
            'titulo': titulo,
            'valor': _texto_legible_desde_saved(saved, pregunta),
        }
    return resultado


def calcular_cambios(
    antes: Dict[str, dict],
    despues: Dict[str, dict],
) -> List[dict]:
    cambios: List[dict] = []
    ids = sorted({*antes.keys(), *despues.keys()}, key=lambda value: int(value))
    for pregunta_id in ids:
        item_antes = antes.get(pregunta_id, {})
        item_despues = despues.get(pregunta_id, {})
        valor_antes = item_antes.get('valor', '—')
        valor_despues = item_despues.get('valor', '—')
        if valor_antes == valor_despues:
            continue
        cambios.append(
            {
                'pregunta_id': int(pregunta_id),
                'titulo': item_despues.get('titulo') or item_antes.get('titulo') or f'Pregunta {pregunta_id}',
                'antes': valor_antes,
                'despues': valor_despues,
            }
        )
    return cambios


def registrar_evento_auditoria(
    *,
    tipo: str,
    respuesta_encuesta: RespuestaEncuesta,
    snapshot_antes: Optional[Dict[str, Any]] = None,
    snapshot_despues: Optional[Dict[str, Any]] = None,
    cambios: Optional[List[dict]] = None,
) -> EventoAuditoriaEncuesta:
    return EventoAuditoriaEncuesta.objects.create(
        tipo=tipo,
        respuesta_encuesta=respuesta_encuesta,
        encuesta=respuesta_encuesta.encuesta,
        egresado=respuesta_encuesta.egresado,
        snapshot_antes=snapshot_antes or {},
        snapshot_despues=snapshot_despues or {},
        cambios=cambios or [],
    )
