"""Acceso y consulta de publicaciones de bolsa laboral."""

from __future__ import annotations

from typing import List

from django.db.models import QuerySet

from .constancia_egresado import encuestas_obligatorias_pendientes_para_egresado
from .models import Egresado, PublicacionBolsaLaboral


def egresado_al_dia_encuestas(egresado: Egresado) -> bool:
    return len(encuestas_obligatorias_pendientes_para_egresado(egresado)) == 0


def puede_ver_bolsa_laboral(egresado: Egresado) -> bool:
    return egresado_al_dia_encuestas(egresado)


def publicaciones_visibles() -> QuerySet[PublicacionBolsaLaboral]:
    return PublicacionBolsaLaboral.objects.filter(
        estado=PublicacionBolsaLaboral.ESTADO_PUBLICADA,
    ).order_by('-actualizado_en')
