"""Crea plantillas de indicadores institucionales buscando preguntas por título.

No hardcodea PKs de producción: resuelve por coincidencia de texto.
"""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q

from maestro.models import (
    IndicadorFuenteEncuesta,
    IndicadorInstitucional,
    OpcionPregunta,
    Pregunta,
    TableroIndicadorItem,
    TableroIndicadores,
)

# (codigo, nombre, palabras clave del título de pregunta, textos opción positiva)
PLANTILLAS_ENCUESTA: Sequence[Tuple[str, str, Sequence[str], Sequence[str]]] = (
    (
        'ID20',
        'Satisfacción con la formación recibida',
        ('satisfacción', 'formacion', 'formación', 'calidad de la formacion'),
        ('satisfecho', 'muy satisfecho', 'totalmente de acuerdo', 'de acuerdo', 'bueno', 'muy bueno', 'excelente'),
    ),
    (
        'ID21',
        'Satisfacción con docentes',
        ('docente', 'profesor', 'enseñanza', 'ensenanza'),
        ('satisfecho', 'muy satisfecho', 'totalmente de acuerdo', 'de acuerdo', 'bueno', 'muy bueno', 'excelente'),
    ),
    (
        'ID22',
        'Satisfacción con infraestructura',
        ('infraestructura', 'laboratorios', 'biblioteca', 'instalaciones'),
        ('satisfecho', 'muy satisfecho', 'totalmente de acuerdo', 'de acuerdo', 'bueno', 'muy bueno', 'excelente'),
    ),
    (
        'ID23',
        'Empleabilidad / inserción laboral',
        ('empleabilidad', 'empleo', 'trabajo', 'laboral', 'ocupación', 'ocupacion'),
        ('sí', 'si', 'empleado', 'trabajando', 'cuenta propia', 'independiente'),
    ),
    (
        'ID24',
        'Relación formación–empleo',
        ('relación', 'relacion', 'pertinencia', 'formación y', 'formacion y'),
        ('sí', 'si', 'totalmente', 'parcialmente', 'de acuerdo', 'relacionado'),
    ),
    (
        'ID27',
        'Disposición a recomendar la universidad',
        ('recomendar', 'recomendación', 'recomendacion', 'recomienda'),
        ('sí', 'si', 'totalmente', 'de acuerdo', 'seguro que sí', 'probablemente sí'),
    ),
)

POSITIVAS_GENERICAS = (
    'muy satisfecho',
    'satisfecho',
    'totalmente de acuerdo',
    'de acuerdo',
    'excelente',
    'muy bueno',
    'bueno',
    'sí',
    'si',
)


def _norm(texto: str) -> str:
    return (
        (texto or '')
        .lower()
        .replace('á', 'a')
        .replace('é', 'e')
        .replace('í', 'i')
        .replace('ó', 'o')
        .replace('ú', 'u')
        .strip()
    )


def _buscar_pregunta(claves: Sequence[str]) -> Optional[Pregunta]:
    qs = Pregunta.objects.select_related('encuesta').prefetch_related('opciones')
    for clave in claves:
        hit = qs.filter(titulo__icontains=clave).order_by('encuesta_id', 'orden', 'pk').first()
        if hit:
            return hit
    # Fallback: OR de todas las claves
    q = Q()
    for clave in claves:
        q |= Q(titulo__icontains=clave)
    return qs.filter(q).order_by('encuesta_id', 'orden', 'pk').first()


def _opciones_positivas(pregunta: Pregunta, preferidas: Sequence[str]) -> List[OpcionPregunta]:
    preferidas_n = [_norm(p) for p in preferidas]
    genericas_n = [_norm(p) for p in POSITIVAS_GENERICAS]
    elegidas: List[OpcionPregunta] = []
    for op in pregunta.opciones.all():
        t = _norm(op.texto)
        if any(p in t or t in p for p in preferidas_n) or any(g in t or t in g for g in genericas_n):
            elegidas.append(op)
    return elegidas


class Command(BaseCommand):
    help = (
        'Crea plantillas ID20–ID28 de indicadores institucionales '
        'buscando preguntas por título (sin hardcodear PKs).'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Elimina indicadores/tableros con códigos ID20–ID28 / tablero plantilla antes de recrear.',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Solo muestra qué encontraría, sin guardar.',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        dry = bool(options['dry_run'])
        if options['reset'] and not dry:
            IndicadorInstitucional.objects.filter(
                codigo__in=[p[0] for p in PLANTILLAS_ENCUESTA] + ['ID25', 'ID28']
            ).delete()
            TableroIndicadores.objects.filter(nombre='Tablero acreditación (plantilla)').delete()

        creados: List[IndicadorInstitucional] = []

        for codigo, nombre, claves, positivas in PLANTILLAS_ENCUESTA:
            existente = IndicadorInstitucional.objects.filter(codigo=codigo).first()
            if existente and not options['reset']:
                self.stdout.write(f'{codigo}: ya existe, se omite.')
                creados.append(existente)
                continue
            pregunta = _buscar_pregunta(claves)
            if not pregunta:
                self.stdout.write(self.style.WARNING(f'{codigo}: no se encontró pregunta para {claves}'))
                continue
            opts = _opciones_positivas(pregunta, positivas)
            self.stdout.write(
                f'{codigo}: pregunta «{pregunta.titulo[:80]}» '
                f'(encuesta={pregunta.encuesta_id}) opciones+={len(opts)}'
            )
            if dry:
                continue
            ind = IndicadorInstitucional.objects.create(
                codigo=codigo,
                nombre=nombre,
                descripcion=f'Plantilla automática vinculada a: {pregunta.titulo}',
                tipo=IndicadorInstitucional.TIPO_PORCENTAJE_ENCUESTA,
                activo=True,
                excluir_no_aplica=True,
            )
            IndicadorFuenteEncuesta.objects.create(
                indicador=ind,
                encuesta=pregunta.encuesta,
                pregunta=pregunta,
            )
            if opts:
                ind.opciones_positivas.set(opts)
            creados.append(ind)

        for codigo, nombre, tipo in (
            (
                'ID25',
                'Tiempo promedio egreso → título',
                IndicadorInstitucional.TIPO_TIEMPO_EGRESO_TITULO,
            ),
            (
                'ID28',
                '% titulado en ≤ 2 años post-egreso',
                IndicadorInstitucional.TIPO_PCT_TITULO_2_ANIOS,
            ),
        ):
            existente = IndicadorInstitucional.objects.filter(codigo=codigo).first()
            if existente and not options['reset']:
                self.stdout.write(f'{codigo}: ya existe, se omite.')
                creados.append(existente)
                continue
            self.stdout.write(f'{codigo}: tipo SQL {tipo}')
            if dry:
                continue
            creados.append(
                IndicadorInstitucional.objects.create(
                    codigo=codigo,
                    nombre=nombre,
                    descripcion='Calculado desde Anio_Egre y Fech_Exp (grado título).',
                    tipo=tipo,
                    activo=True,
                )
            )

        if dry:
            self.stdout.write(self.style.NOTICE('Dry-run: no se guardó nada.'))
            return

        tablero, _ = TableroIndicadores.objects.get_or_create(
            nombre='Tablero acreditación (plantilla)',
            defaults={'descripcion': 'Indicadores institucionales ID20–ID28', 'activo': True},
        )
        tablero.items.all().delete()
        for orden, ind in enumerate(creados, start=1):
            TableroIndicadorItem.objects.create(tablero=tablero, indicador=ind, orden=orden)

        self.stdout.write(
            self.style.SUCCESS(
                f'Listo: {len(creados)} indicadores, tablero pk={tablero.pk}'
            )
        )
