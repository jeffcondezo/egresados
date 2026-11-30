"""Encuesta demo ID19: % de docentes con desempeño satisfactorio.

Crea una matriz (filas = docentes, columnas = escala de desempeño),
respuestas ficticias y el indicador institucional ID19 listo para calcular.
"""

from __future__ import annotations

import random
from datetime import timedelta
from typing import List

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from maestro.escuelas_catalogo import ESCUELAS_CATALOGO
from maestro.models import (
    Egresado,
    Encuesta,
    FilaMatrizPregunta,
    IndicadorFuenteEncuesta,
    IndicadorInstitucional,
    OpcionPregunta,
    Pregunta,
    RespuestaEncuesta,
    RespuestaMatriz,
)

TITULO_ENCUESTA = '[DEMO] Evaluación de docentes (ID19)'
CODIGO_INDICADOR = 'ID19'

DOCENTES = [
    'Mg. Ana Quispe Huamán — Matemática I',
    'Ing. Carlos Rojas Paredes — Programación',
    'Dra. María Escalante Vargas — Investigación',
    'Lic. Pedro Mendoza Silva — Comunicación',
    'Mg. Lucía Torres Díaz — Estadística',
    'Ing. Jorge Alvarado Ruiz — Bases de datos',
]

ESCALA = [
    'Muy satisfactorio',
    'Satisfactorio',
    'Regular',
    'Insatisfactorio',
    'No aplica',
]

# Pesos sesgados hacia desempeño favorable (para demo visual)
PESOS_ESCALA = [0.28, 0.42, 0.18, 0.07, 0.05]


def _rand_dni(rng: random.Random, usados: set[str]) -> str:
    while True:
        dni = ''.join(str(rng.randint(0, 9)) for _ in range(8))
        if dni not in usados:
            usados.add(dni)
            return dni


class Command(BaseCommand):
    help = (
        'Crea encuesta demo de docentes (matriz) + indicador ID19 '
        'para probar el módulo de indicadores institucionales.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--seed', type=int, default=19, help='Semilla aleatoria.')
        parser.add_argument(
            '--respuestas',
            type=int,
            default=40,
            help='Cantidad de respuestas de egresados a crear.',
        )
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Elimina la encuesta/indicador demo previos y recrea.',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        rng = random.Random(int(options['seed']))
        n_resp = max(5, int(options['respuestas']))
        do_reset = bool(options['reset'])

        if do_reset:
            enc_prev = Encuesta.objects.filter(titulo=TITULO_ENCUESTA)
            RespuestaEncuesta.objects.filter(encuesta__in=enc_prev).delete()
            enc_prev.delete()
            IndicadorInstitucional.objects.filter(codigo=CODIGO_INDICADOR).delete()

        escuelas = [nombre for _, nombre in ESCUELAS_CATALOGO]

        encuesta, created = Encuesta.objects.get_or_create(
            titulo=TITULO_ENCUESTA,
            defaults={
                'descripcion': (
                    'Encuesta de ejemplo para el indicador ID19 '
                    '(porcentaje de docentes con desempeño satisfactorio). '
                    'Cada fila es un docente; las opciones positivas son '
                    '«Muy satisfactorio» y «Satisfactorio».'
                ),
                'estado': Encuesta.ESTADO_PUBLICADA,
                'alcance': Encuesta.ALCANCE_TODOS,
                'nivel': Encuesta.NIVEL_PREGRADO,
                'carreras_pregrado': escuelas,
            },
        )
        if not created and encuesta.preguntas.exists() and not do_reset:
            self.stdout.write(
                self.style.NOTICE(
                    f'Ya existe «{TITULO_ENCUESTA}» (pk={encuesta.pk}). '
                    'Use --reset para recrear.'
                )
            )
        else:
            if encuesta.estado != Encuesta.ESTADO_PUBLICADA:
                encuesta.estado = Encuesta.ESTADO_PUBLICADA
                encuesta.save(update_fields=['estado'])
            if not encuesta.carreras_pregrado:
                encuesta.carreras_pregrado = escuelas
                encuesta.save(update_fields=['carreras_pregrado'])

            encuesta.preguntas.all().delete()
            pregunta = Pregunta.objects.create(
                encuesta=encuesta,
                orden=1,
                titulo=(
                    'Califique el desempeño de los docentes de su programa '
                    '(desempeño satisfactorio — ID19).'
                ),
                tipo=Pregunta.TIPO_MATRIZ_SELECCION,
                obligatoria=True,
            )
            OpcionPregunta.objects.bulk_create(
                [
                    OpcionPregunta(pregunta=pregunta, texto=t, orden=i + 1)
                    for i, t in enumerate(ESCALA)
                ]
            )
            FilaMatrizPregunta.objects.bulk_create(
                [
                    FilaMatrizPregunta(pregunta=pregunta, texto=t, orden=i + 1)
                    for i, t in enumerate(DOCENTES)
                ]
            )
            self.stdout.write(self.style.SUCCESS(f'Encuesta creada pk={encuesta.pk}'))

        pregunta = (
            encuesta.preguntas.filter(tipo=Pregunta.TIPO_MATRIZ_SELECCION)
            .prefetch_related('opciones', 'filas_matriz')
            .first()
        )
        if not pregunta:
            self.stdout.write(self.style.ERROR('No hay pregunta matriz en la encuesta.'))
            return

        columnas = list(pregunta.opciones.order_by('orden', 'pk'))
        filas = list(pregunta.filas_matriz.order_by('orden', 'pk'))
        positivas = [o for o in columnas if o.texto in ('Muy satisfactorio', 'Satisfactorio')]

        # Asegurar egresados suficientes
        usados = set(Egresado.objects.values_list('dni', flat=True))
        existentes = list(Egresado.objects.filter(anio_egreso__isnull=False)[: max(n_resp, 20)])
        faltan = max(0, n_resp - len(existentes))
        nuevos: List[Egresado] = []
        for _ in range(faltan):
            dni = _rand_dni(rng, usados)
            escuela = rng.choice(escuelas)
            nuevos.append(
                Egresado(
                    dni=dni,
                    apellido_paterno=rng.choice(['PEREZ', 'RAMIREZ', 'GARCIA', 'ROJAS', 'FLORES']),
                    apellido_materno=rng.choice(['LOPEZ', 'SOTO', 'TORRES', 'VARGAS', 'MEDINA']),
                    nombres=rng.choice(['ANA', 'LUIS', 'MARIA', 'CARLOS', 'JOSE'])
                    + ' '
                    + rng.choice(['A.', 'B.', 'C.']),
                    escuela=escuela,
                    facultad=rng.choice(['INGENIERÍA', 'EDUCACIÓN', 'SALUD', 'ECONOMÍA']),
                    anio_ingreso=rng.randint(2012, 2019),
                    anio_egreso=rng.randint(2018, 2025),
                )
            )
        if nuevos:
            Egresado.objects.bulk_create(nuevos, ignore_conflicts=True)

        pool = list(Egresado.objects.filter(anio_egreso__isnull=False).order_by('?')[: n_resp * 3])
        ahora = timezone.now()
        creadas = 0
        for eg in pool:
            if creadas >= n_resp:
                break
            if RespuestaEncuesta.objects.filter(encuesta=encuesta, egresado=eg).exists():
                continue
            re = RespuestaEncuesta.objects.create(encuesta=encuesta, egresado=eg)
            re.completada_en = ahora - timedelta(
                days=rng.randint(0, 45), hours=rng.randint(0, 23)
            )
            re.save(update_fields=['completada_en'])
            for fila in filas:
                op = rng.choices(columnas, weights=PESOS_ESCALA, k=1)[0]
                RespuestaMatriz.objects.create(respuesta_encuesta=re, fila=fila, opcion=op)
            creadas += 1

        self.stdout.write(self.style.SUCCESS(f'Respuestas creadas/aseguradas: {creadas}'))

        indicador, ind_created = IndicadorInstitucional.objects.get_or_create(
            codigo=CODIGO_INDICADOR,
            defaults={
                'nombre': 'Porcentaje de docentes con desempeño satisfactorio',
                'descripcion': (
                    'ID19 demo: respuestas en «Muy satisfactorio» o «Satisfactorio» '
                    'sobre el total de calificaciones válidas (excluye «No aplica»). '
                    'Fuente: matriz de docentes de la encuesta demo.'
                ),
                'tipo': IndicadorInstitucional.TIPO_PORCENTAJE_ENCUESTA,
                'activo': True,
                'excluir_no_aplica': True,
            },
        )
        if not ind_created:
            indicador.nombre = 'Porcentaje de docentes con desempeño satisfactorio'
            indicador.tipo = IndicadorInstitucional.TIPO_PORCENTAJE_ENCUESTA
            indicador.excluir_no_aplica = True
            indicador.activo = True
            indicador.save()

        IndicadorFuenteEncuesta.objects.update_or_create(
            indicador=indicador,
            pregunta=pregunta,
            defaults={'encuesta': encuesta},
        )
        indicador.opciones_positivas.set(positivas)

        from maestro.indicadores_institucionales import calcular_indicador
        from maestro.reportes_filtros import ReporteFiltros

        resultado = calcular_indicador(indicador, ReporteFiltros())
        self.stdout.write(
            self.style.SUCCESS(
                f'Indicador {indicador.codigo} pk={indicador.pk}: '
                f'{resultado.valor}% '
                f'({resultado.numerador}/{resultado.denominador})'
            )
        )
        self.stdout.write(
            self.style.NOTICE(
                f'Encuesta: /gestores/encuestas/{encuesta.pk}/  |  '
                f'Indicador: /gestores/indicadores-institucionales/{indicador.pk}/'
            )
        )
