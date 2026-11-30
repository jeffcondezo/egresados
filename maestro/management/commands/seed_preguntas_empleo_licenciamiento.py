"""Agrega a la encuesta de pregrado las preguntas laborales faltantes (c, e, f, i + extras)."""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction

from maestro.models import Encuesta, OpcionPregunta, Pregunta

TITULO_ENCUESTA = 'Encuesta de Egresados de Pregrado'

# (clave_unica_en_titulo, titulo, opciones)
NUEVAS = (
    (
        'tiempo de búsqueda de su empleo actual',
        'Tiempo de búsqueda de su empleo actual (si está laborando)',
        ['0 a 6 meses', '6 meses a 1 año', '1 año a 2 años', '2 años a más', 'No aplica'],
    ),
    (
        'medio o forma en la que encontró su empleo',
        'Medio o forma en la que encontró su empleo actual',
        [
            'Bolsa de trabajo universitaria',
            'Redes de contactos / referidos',
            'Portal de empleo / internet',
            'Prácticas preprofesionales',
            'Convocatoria pública',
            'Emprendimiento propio',
            'Otro',
            'No aplica',
        ],
    ),
    (
        'sector económico de su empleo',
        'Sector económico de su empleo actual',
        [
            'Agricultura / ganadería / pesca',
            'Minería / energía',
            'Industria / manufactura',
            'Construcción',
            'Comercio',
            'Servicios (salud, educación, finanzas, TI, etc.)',
            'Administración pública',
            'Otro',
            'No aplica',
        ],
    ),
    (
        'tipo de dedicación de su empleo',
        'Tipo de dedicación de su empleo actual',
        ['Tiempo completo', 'Tiempo parcial', 'No aplica'],
    ),
    (
        'nivel de satisfacción con su empleo actual',
        'Nivel de satisfacción con su empleo actual',
        [
            'Totalmente satisfecho',
            'Satisfecho',
            'Insatisfecho',
            'Muy insatisfecho',
            'No aplica',
        ],
    ),
    (
        'tipo de contrato o régimen laboral',
        'Tipo de contrato o régimen laboral de su empleo actual',
        [
            'Contrato indefinido',
            'Contrato temporal',
            'CAS',
            'Locación de servicios',
            'Por cuenta propia / independiente',
            'Otro',
            'No aplica',
        ],
    ),
    (
        'lugar de su empleo actual',
        'Lugar de su empleo actual (región del país o extranjero)',
        [
            'Huánuco',
            'Lima',
            'Otra región del Perú',
            'Extranjero',
            'No aplica',
        ],
    ),
)


class Command(BaseCommand):
    help = (
        'Agrega preguntas de seguimiento laboral faltantes a '
        f'«{TITULO_ENCUESTA}» (idempotente por título).'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--encuesta-id',
            type=int,
            default=None,
            help='PK de encuesta (por defecto busca por título de pregrado).',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        pk = options.get('encuesta_id')
        if pk:
            encuesta = Encuesta.objects.filter(pk=pk).first()
        else:
            encuesta = (
                Encuesta.objects.filter(titulo__iexact=TITULO_ENCUESTA).first()
                or Encuesta.objects.filter(titulo__icontains='Egresados de Pregrado').first()
            )
        if not encuesta:
            self.stderr.write(self.style.ERROR('No se encontró la encuesta de pregrado.'))
            return

        orden = encuesta.preguntas.order_by('-orden').values_list('orden', flat=True).first() or 0
        creadas = 0
        for clave, titulo, opciones in NUEVAS:
            existe = encuesta.preguntas.filter(titulo__icontains=clave).exists()
            if existe:
                self.stdout.write(f'Ya existe: {titulo}')
                continue
            orden += 1
            pregunta = Pregunta.objects.create(
                encuesta=encuesta,
                orden=orden,
                titulo=titulo,
                tipo=Pregunta.TIPO_SELECCION_UNICA,
                obligatoria=False,
            )
            OpcionPregunta.objects.bulk_create(
                [
                    OpcionPregunta(pregunta=pregunta, texto=texto, orden=i + 1)
                    for i, texto in enumerate(opciones)
                ]
            )
            creadas += 1
            self.stdout.write(self.style.SUCCESS(f'Creada P{orden}: {titulo}'))

        self.stdout.write(
            self.style.SUCCESS(
                f'Listo en encuesta pk={encuesta.pk}. Nuevas: {creadas}. Total preguntas: {encuesta.preguntas.count()}'
            )
        )
