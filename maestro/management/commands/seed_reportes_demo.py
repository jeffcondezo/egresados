from __future__ import annotations

import random
from datetime import timedelta
from typing import List, Tuple

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from maestro.escuelas_catalogo import ESCUELAS_CATALOGO
from maestro.posgrado_catalogo import PROGRAMAS_POSGRADO, TIPO_DOCTORADO, TIPO_MAESTRIA
from maestro.models import (
    Encuesta,
    Egresado,
    FilaMatrizPregunta,
    OpcionPregunta,
    Pregunta,
    RespuestaEncuesta,
    RespuestaMatriz,
    RespuestaPregunta,
    RespuestaPreguntaOpcion,
)


def _rand_dni(rng: random.Random, usados: set[str]) -> str:
    while True:
        dni = ''.join(str(rng.randint(0, 9)) for _ in range(8))
        if dni not in usados:
            usados.add(dni)
            return dni


class Command(BaseCommand):
    help = 'Crea datos ficticios para probar reportes de encuestas.'

    def add_arguments(self, parser):
        parser.add_argument('--seed', type=int, default=123, help='Semilla aleatoria.')
        parser.add_argument('--egresados', type=int, default=120, help='Cantidad de egresados a crear.')
        parser.add_argument('--respuestas', type=int, default=180, help='Cantidad de respuestas a crear.')
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Elimina encuestas demo y respuestas asociadas antes de recrear.',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        rng = random.Random(int(options['seed']))
        n_eg = int(options['egresados'])
        n_resp = int(options['respuestas'])
        do_reset = bool(options['reset'])

        demo_prefix = '[DEMO] '

        if do_reset:
            demo_encuestas = Encuesta.objects.filter(titulo__startswith=demo_prefix)
            RespuestaEncuesta.objects.filter(encuesta__in=demo_encuestas).delete()
            demo_encuestas.delete()

        escuelas = [nombre for _, nombre in ESCUELAS_CATALOGO]
        tipos_posgrado = [TIPO_MAESTRIA, TIPO_DOCTORADO]
        self.stdout.write(self.style.NOTICE(f'Creando/asegurando {n_eg} egresados...'))

        usados = set(Egresado.objects.values_list('dni', flat=True))
        nuevos: List[Egresado] = []
        for _ in range(n_eg):
            dni = _rand_dni(rng, usados)
            es_posgrado = rng.random() < 0.12
            if es_posgrado:
                tipo_pg = rng.choice(tipos_posgrado)
                _, programa = rng.choice(PROGRAMAS_POSGRADO[tipo_pg])
                nuevos.append(
                    Egresado(
                        dni=dni,
                        apellido_paterno=rng.choice(['PEREZ', 'RAMIREZ', 'GARCIA', 'ROJAS', 'FLORES', 'DIAZ']),
                        apellido_materno=rng.choice(['LOPEZ', 'SOTO', 'TORRES', 'VARGAS', 'MEDINA', 'CASTILLO']),
                        nombres=rng.choice(['ANA', 'LUIS', 'MARIA', 'CARLOS', 'JOSE', 'ELENA'])
                        + ' '
                        + rng.choice(['A.', 'B.', 'C.', 'D.']),
                        nivel_academico=Egresado.NIVEL_ACADEMICO_POSGRADO,
                        tipo_posgrado=tipo_pg,
                        programa_posgrado=programa,
                        facultad=rng.choice(['SALUD', 'EDUCACIÓN', 'INGENIERÍA', 'DERECHO', 'ECONOMÍA']),
                        anio_ingreso=rng.randint(2005, 2020),
                        anio_egreso=rng.randint(2010, 2025),
                    )
                )
            else:
                escuela = rng.choice(escuelas)
                nuevos.append(
                    Egresado(
                        dni=dni,
                        apellido_paterno=rng.choice(['PEREZ', 'RAMIREZ', 'GARCIA', 'ROJAS', 'FLORES', 'DIAZ']),
                        apellido_materno=rng.choice(['LOPEZ', 'SOTO', 'TORRES', 'VARGAS', 'MEDINA', 'CASTILLO']),
                        nombres=rng.choice(['ANA', 'LUIS', 'MARIA', 'CARLOS', 'JOSE', 'ELENA'])
                        + ' '
                        + rng.choice(['A.', 'B.', 'C.', 'D.']),
                        escuela=escuela,
                        facultad=rng.choice(['SALUD', 'EDUCACIÓN', 'INGENIERÍA', 'DERECHO', 'ECONOMÍA']),
                        anio_ingreso=rng.randint(2005, 2020),
                        anio_egreso=rng.randint(2010, 2025),
                    )
                )
        Egresado.objects.bulk_create(nuevos, ignore_conflicts=True)

        # Encuesta demo 1 (para todos)
        encuesta1, _ = Encuesta.objects.get_or_create(
            titulo=f'{demo_prefix}Satisfacción y empleabilidad',
            defaults={
                'descripcion': 'Encuesta ficticia para probar reportes con filtros y gráficos.',
                'estado': Encuesta.ESTADO_PUBLICADA,
                'alcance': Encuesta.ALCANCE_TODOS,
                'nivel': Encuesta.NIVEL_PREGRADO,
                'carreras_pregrado': escuelas,
            },
        )
        if encuesta1.estado != Encuesta.ESTADO_PUBLICADA:
            encuesta1.estado = Encuesta.ESTADO_PUBLICADA
            encuesta1.save(update_fields=['estado'])
        if not encuesta1.carreras_pregrado:
            encuesta1.carreras_pregrado = escuelas
            encuesta1.save(update_fields=['carreras_pregrado'])

        # Limpiar preguntas demo si la encuesta ya existía sin reset
        if encuesta1.preguntas.count() == 0:
            self.stdout.write(self.style.NOTICE('Creando preguntas demo...'))
            p1 = Pregunta.objects.create(
                encuesta=encuesta1,
                orden=1,
                titulo='¿Cuál es su situación laboral actual?',
                tipo=Pregunta.TIPO_SELECCION_UNICA,
                obligatoria=True,
            )
            ops1 = ['Empleado', 'Desempleado', 'Independiente', 'Estudiante', 'Otro']
            OpcionPregunta.objects.bulk_create(
                [OpcionPregunta(pregunta=p1, texto=t, orden=i + 1) for i, t in enumerate(ops1)]
            )

            p2 = Pregunta.objects.create(
                encuesta=encuesta1,
                orden=2,
                titulo='¿Qué tan satisfecho está con su formación?',
                tipo=Pregunta.TIPO_SELECCION_UNICA,
                obligatoria=True,
            )
            ops2 = ['Muy satisfecho', 'Satisfecho', 'Regular', 'Insatisfecho', 'Muy insatisfecho']
            OpcionPregunta.objects.bulk_create(
                [OpcionPregunta(pregunta=p2, texto=t, orden=i + 1) for i, t in enumerate(ops2)]
            )

            p3 = Pregunta.objects.create(
                encuesta=encuesta1,
                orden=3,
                titulo='Seleccione los servicios que utilizó (puede elegir varios).',
                tipo=Pregunta.TIPO_SELECCION_MULTIPLE,
                obligatoria=False,
            )
            ops3 = ['Bolsa laboral', 'Biblioteca', 'Bienestar', 'Talleres', 'Tutoría']
            OpcionPregunta.objects.bulk_create(
                [OpcionPregunta(pregunta=p3, texto=t, orden=i + 1) for i, t in enumerate(ops3)]
            )

            p4 = Pregunta.objects.create(
                encuesta=encuesta1,
                orden=4,
                titulo='Comentario o sugerencia (opcional).',
                tipo=Pregunta.TIPO_TEXTO_LARGO,
                obligatoria=False,
            )

            p5 = Pregunta.objects.create(
                encuesta=encuesta1,
                orden=5,
                titulo='Califique su satisfacción con los servicios (matriz).',
                tipo=Pregunta.TIPO_MATRIZ_SELECCION,
                obligatoria=True,
            )
            cols = ['Muy bueno', 'Bueno', 'Regular', 'Malo']
            OpcionPregunta.objects.bulk_create(
                [OpcionPregunta(pregunta=p5, texto=t, orden=i + 1) for i, t in enumerate(cols)]
            )
            filas = ['Biblioteca', 'Bienestar', 'Bolsa laboral', 'Laboratorios']
            FilaMatrizPregunta.objects.bulk_create(
                [FilaMatrizPregunta(pregunta=p5, texto=t, orden=i + 1) for i, t in enumerate(filas)]
            )

            p6 = Pregunta.objects.create(
                encuesta=encuesta1,
                orden=6,
                titulo='¿Cuántos meses tardó en conseguir empleo? (si aplica)',
                tipo=Pregunta.TIPO_ENTERO,
                obligatoria=False,
            )

        # Respuestas ficticias
        self.stdout.write(self.style.NOTICE(f'Creando {n_resp} respuestas ficticias...'))

        egresados = list(Egresado.objects.order_by('?')[: max(n_eg, 50)])
        preguntas = list(encuesta1.preguntas.prefetch_related('opciones', 'filas_matriz').all())
        preguntas_map = {p.orden: p for p in preguntas}

        p1 = preguntas_map.get(1)
        p2 = preguntas_map.get(2)
        p3 = preguntas_map.get(3)
        p4 = preguntas_map.get(4)
        p5 = preguntas_map.get(5)
        p6 = preguntas_map.get(6)

        if not all([p1, p2, p3, p4, p5, p6]):
            self.stdout.write(self.style.ERROR('Faltan preguntas demo. Use --reset para recrear.'))
            return

        opciones_p1 = list(p1.opciones.all())
        opciones_p2 = list(p2.opciones.all())
        opciones_p3 = list(p3.opciones.all())
        columnas_p5 = list(p5.opciones.all())
        filas_p5 = list(p5.filas_matriz.all())

        now = timezone.now()
        creadas = 0
        intentos = 0
        while creadas < n_resp and intentos < n_resp * 5:
            intentos += 1
            eg = rng.choice(egresados)
            if RespuestaEncuesta.objects.filter(encuesta=encuesta1, egresado=eg).exists():
                continue
            re = RespuestaEncuesta.objects.create(encuesta=encuesta1, egresado=eg)
            # distribuir fechas recientes
            re.completada_en = now - timedelta(days=rng.randint(0, 60), hours=rng.randint(0, 23))
            re.save(update_fields=['completada_en'])

            # P1 única
            op1 = rng.choice(opciones_p1)
            RespuestaPregunta.objects.create(respuesta_encuesta=re, pregunta=p1, opcion=op1)

            # P2 única
            op2 = rng.choice(opciones_p2)
            RespuestaPregunta.objects.create(respuesta_encuesta=re, pregunta=p2, opcion=op2)

            # P3 múltiple (0-3)
            rp3 = RespuestaPregunta.objects.create(respuesta_encuesta=re, pregunta=p3)
            k = rng.randint(0, 3)
            for op in rng.sample(opciones_p3, k=k):
                RespuestaPreguntaOpcion.objects.create(respuesta_pregunta=rp3, opcion=op)

            # P4 texto (30% prob)
            if rng.random() < 0.3:
                txt = rng.choice(
                    [
                        'Me gustaría más talleres prácticos.',
                        'Excelente experiencia.',
                        'Mejorar la comunicación de actividades.',
                        'Más convenios con empresas.',
                        'Todo bien, gracias.',
                    ]
                )
                RespuestaPregunta.objects.create(respuesta_encuesta=re, pregunta=p4, valor_texto=txt)
            else:
                RespuestaPregunta.objects.create(respuesta_encuesta=re, pregunta=p4, valor_texto='')

            # P5 matriz: una columna por fila
            for fila in filas_p5:
                op = rng.choice(columnas_p5)
                RespuestaMatriz.objects.create(respuesta_encuesta=re, fila=fila, opcion=op)

            # P6 entero (si trabaja)
            if op1.texto in ('Empleado', 'Independiente') and rng.random() < 0.7:
                RespuestaPregunta.objects.create(
                    respuesta_encuesta=re,
                    pregunta=p6,
                    valor_entero=rng.randint(0, 24),
                )
            else:
                RespuestaPregunta.objects.create(respuesta_encuesta=re, pregunta=p6, valor_entero=None)

            creadas += 1

        self.stdout.write(self.style.SUCCESS(f'Listo. Respuestas creadas: {creadas}'))
        self.stdout.write(
            self.style.SUCCESS(
                f'Vea reportes en /gestores/encuestas/{encuesta1.pk}/reporte/ y /gestores/reportes/'
            )
        )

