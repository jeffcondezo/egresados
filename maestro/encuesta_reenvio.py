"""Obligaciones de reenvío obligatorio de encuestas."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Optional, Set

from django.db import transaction
from django.utils import timezone

from .encuesta_asistencia import egresados_elegibles
from .models import (
    Egresado,
    Encuesta,
    Gestor,
    ObligacionReenvioEncuesta,
    RespuestaEncuesta,
)
from .utils import normalizar_escuela


@dataclass(frozen=True)
class CriteriosReenvioEncuesta:
    escuela: str = ''
    carreras_pregrado: tuple[str, ...] = ()
    tipo_posgrado: str = ''
    programas_posgrado: tuple[str, ...] = ()


def obligaciones_activas_qs(encuesta: Optional[Encuesta] = None):
    qs = ObligacionReenvioEncuesta.objects.filter(
        activa=True,
        cumplida_en__isnull=True,
    )
    if encuesta is not None:
        qs = qs.filter(encuesta=encuesta)
    return qs


def ids_reenvio_pendiente_para_egresado(egresado: Egresado) -> Set[int]:
    return set(
        obligaciones_activas_qs()
        .filter(egresado=egresado)
        .values_list('encuesta_id', flat=True)
    )


def tiene_reenvio_pendiente(encuesta: Encuesta, egresado: Egresado) -> bool:
    return obligaciones_activas_qs(encuesta).filter(egresado=egresado).exists()


def encuesta_es_pendiente_para_egresado(encuesta: Encuesta, egresado: Egresado) -> bool:
    if not encuesta.visible_para_egresado(egresado):
        return False
    if tiene_reenvio_pendiente(encuesta, egresado):
        return True
    return not RespuestaEncuesta.objects.filter(
        encuesta=encuesta,
        egresado=egresado,
    ).exists()


def _cumple_criterios_reenvio(egresado: Egresado, criterios: CriteriosReenvioEncuesta) -> bool:
    perfiles = egresado.perfiles_academicos()

    def perfil_cumple(perfil: dict) -> bool:
        if criterios.escuela:
            if normalizar_escuela(perfil.get('escuela') or '') != normalizar_escuela(criterios.escuela):
                return False

        if criterios.carreras_pregrado:
            if perfil.get('nivel_academico') != Egresado.NIVEL_ACADEMICO_PREGRADO:
                return False
            escuela_egresado = normalizar_escuela(perfil.get('escuela') or '')
            carreras_norm = {normalizar_escuela(c) for c in criterios.carreras_pregrado}
            if not escuela_egresado or escuela_egresado not in carreras_norm:
                return False

        if criterios.tipo_posgrado or criterios.programas_posgrado:
            if perfil.get('nivel_academico') != Egresado.NIVEL_ACADEMICO_POSGRADO:
                return False
            if criterios.tipo_posgrado and perfil.get('tipo_posgrado') != criterios.tipo_posgrado:
                return False
            if (
                criterios.programas_posgrado
                and perfil.get('programa_posgrado') not in criterios.programas_posgrado
            ):
                return False

        return True

    return any(perfil_cumple(perfil) for perfil in perfiles)


def egresados_para_reenvio_por_criterios(
    encuesta: Encuesta,
    criterios: CriteriosReenvioEncuesta,
) -> List[Egresado]:
    respondieron_ids = set(
        RespuestaEncuesta.objects.filter(encuesta=encuesta).values_list('egresado_id', flat=True)
    )
    candidatos = [
        egresado
        for egresado in egresados_elegibles(encuesta)
        if egresado.pk in respondieron_ids and _cumple_criterios_reenvio(egresado, criterios)
    ]
    return candidatos


def crear_obligaciones_reenvio(
    encuesta: Encuesta,
    egresados: Iterable[Egresado],
    *,
    origen: str,
    gestor: Optional[Gestor] = None,
) -> int:
    creadas = 0
    with transaction.atomic():
        for egresado in egresados:
            if not RespuestaEncuesta.objects.filter(encuesta=encuesta, egresado=egresado).exists():
                continue
            obligacion = ObligacionReenvioEncuesta.objects.filter(
                encuesta=encuesta,
                egresado=egresado,
                activa=True,
                cumplida_en__isnull=True,
            ).first()
            if obligacion:
                update_fields = []
                if obligacion.origen != origen:
                    obligacion.origen = origen
                    update_fields.append('origen')
                if obligacion.solicitado_por_id != (gestor.pk if gestor else None):
                    obligacion.solicitado_por = gestor
                    update_fields.append('solicitado_por')
                if update_fields:
                    obligacion.save(update_fields=update_fields)
                continue
            ObligacionReenvioEncuesta.objects.create(
                encuesta=encuesta,
                egresado=egresado,
                origen=origen,
                solicitado_por=gestor,
            )
            creadas += 1
    return creadas


def cancelar_obligacion(obligacion_pk: int) -> bool:
    updated = ObligacionReenvioEncuesta.objects.filter(
        pk=obligacion_pk,
        activa=True,
        cumplida_en__isnull=True,
    ).update(activa=False)
    return updated > 0


def marcar_obligacion_cumplida(encuesta: Encuesta, egresado: Egresado) -> None:
    ObligacionReenvioEncuesta.objects.filter(
        encuesta=encuesta,
        egresado=egresado,
        activa=True,
        cumplida_en__isnull=True,
    ).update(cumplida_en=timezone.now(), activa=False)


def obligaciones_activas_para_encuesta(encuesta: Encuesta):
    return (
        obligaciones_activas_qs(encuesta)
        .select_related('egresado', 'solicitado_por')
        .order_by('-solicitada_en', 'egresado__apellido_paterno', 'egresado__dni')
    )
