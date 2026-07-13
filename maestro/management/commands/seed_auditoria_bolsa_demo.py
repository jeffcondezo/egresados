from __future__ import annotations

import io
import random
from datetime import timedelta
from typing import List, Optional

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from maestro.encuesta_edicion import calcular_cambios, serializar_respuestas_legibles
from maestro.models import (
    Encuesta,
    EventoAuditoriaEncuesta,
    PublicacionBolsaLaboral,
    RespuestaEncuesta,
)

DEMO_PREFIX = '[DEMO] '
BOLSA_DEMO_TITULOS = [
    f'{DEMO_PREFIX}Analista de sistemas — Lima',
    f'{DEMO_PREFIX}Practicante de marketing digital',
    f'{DEMO_PREFIX}Asistente administrativo universitario',
    f'{DEMO_PREFIX}Desarrollador backend (borrador)',
]

BOLSA_DEMO_DESCRIPCIONES = [
    'Empresa del sector tecnológico busca egresado en ingeniería de sistemas con conocimientos en Python y bases de datos. Modalidad híbrida.',
    'Agencia digital requiere practicante para apoyo en campañas y redes sociales. Jornada de 6 horas, contrato renovable.',
    'Convocatoria interna para egresados UNHEVAL interesados en procesos administrativos y atención a estudiantes.',
    'Borrador de oferta para validación interna antes de publicar en el portal de egresados.',
]

BOLSA_DEMO_ENLACES = [
    'https://example.com/ofertas/analista-sistemas',
    'https://example.com/ofertas/marketing-digital',
    'https://example.com/ofertas/asistente-admin',
    'https://example.com/ofertas/desarrollador-backend',
]

BOLSA_DEMO_COLORES = [
    (41, 98, 255),
    (16, 124, 65),
    (180, 83, 9),
    (107, 70, 193),
]

SITUACIONES_ANTES = ['Empleado', 'Desempleado', 'Independiente', 'Estudiante']
SITUACIONES_DESPUES = ['Desempleado', 'Empleado', 'Independiente', 'Otro']


def _generar_imagen_bolsa(titulo: str, color: tuple[int, int, int]) -> ContentFile:
    imagen = Image.new('RGB', (640, 360), color=color)
    dibujo = ImageDraw.Draw(imagen)
    texto = titulo.replace(DEMO_PREFIX, '').strip()[:48]
    dibujo.rectangle((0, 0, 639, 359), outline=(255, 255, 255), width=3)
    dibujo.text((24, 24), 'UNHEVAL · Bolsa laboral', fill=(255, 255, 255))
    dibujo.text((24, 72), texto, fill=(255, 255, 255))
    buffer = io.BytesIO()
    imagen.save(buffer, format='JPEG', quality=88)
    buffer.seek(0)
    nombre = ''.join(ch if ch.isalnum() else '-' for ch in texto.lower())[:40] or 'oferta'
    return ContentFile(buffer.read(), name=f'{nombre}.jpg')


def _snapshot_con_cambio_situacion(
    snapshot: dict,
    *,
    antes: str,
    despues: str,
) -> tuple[dict, dict]:
    copia = {clave: dict(valor) for clave, valor in snapshot.items()}
    if not copia:
        return {}, {}
    primera_clave = sorted(copia.keys(), key=lambda value: int(value))[0]
    antes_snap = {clave: dict(valor) for clave, valor in copia.items()}
    despues_snap = {clave: dict(valor) for clave, valor in copia.items()}
    titulo = despues_snap[primera_clave].get('titulo', 'Situación laboral')
    antes_snap[primera_clave]['valor'] = antes
    despues_snap[primera_clave]['valor'] = despues
    antes_snap[primera_clave]['titulo'] = titulo
    despues_snap[primera_clave]['titulo'] = titulo
    return antes_snap, despues_snap


class Command(BaseCommand):
    help = 'Crea datos ficticios para el panel de auditoría y la bolsa laboral.'

    def add_arguments(self, parser):
        parser.add_argument('--seed', type=int, default=42, help='Semilla aleatoria.')
        parser.add_argument(
            '--eventos',
            type=int,
            default=30,
            help='Cantidad máxima de eventos de auditoría a asegurar.',
        )
        parser.add_argument(
            '--bolsa',
            type=int,
            default=4,
            help='Cantidad de publicaciones demo de bolsa laboral.',
        )
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Elimina publicaciones demo y eventos de auditoría demo antes de recrear.',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        rng = random.Random(int(options['seed']))
        max_eventos = int(options['eventos'])
        n_bolsa = min(int(options['bolsa']), len(BOLSA_DEMO_TITULOS))
        do_reset = bool(options['reset'])

        gestor = self._obtener_gestor()
        encuesta = self._obtener_encuesta_demo()

        if do_reset:
            self._limpiar_demo(encuesta)

        eventos_creados = self._crear_eventos_auditoria(encuesta, rng, max_eventos)
        publicaciones_creadas = self._crear_bolsa_laboral(gestor, n_bolsa)

        self.stdout.write(self.style.SUCCESS(f'Eventos de auditoría creados: {eventos_creados}'))
        self.stdout.write(self.style.SUCCESS(f'Publicaciones de bolsa creadas/actualizadas: {publicaciones_creadas}'))
        self.stdout.write(
            self.style.SUCCESS(
                'Panel auditoría: /gestores/auditoria/ · Bolsa laboral gestor: /gestores/bolsa-laboral/'
            )
        )
        if encuesta:
            self.stdout.write(
                self.style.NOTICE(
                    f'Encuesta demo usada: {encuesta.titulo} (pk={encuesta.pk})'
                )
            )

    def _obtener_gestor(self):
        Gestor = get_user_model()
        gestor = Gestor.objects.order_by('pk').first()
        if gestor:
            return gestor
        return Gestor.objects.create_user(
            username='gestor_demo',
            password='Gestor123!',
            es_administrador=True,
        )

    def _obtener_encuesta_demo(self) -> Optional[Encuesta]:
        encuesta = (
            Encuesta.objects.filter(titulo__startswith=DEMO_PREFIX, estado=Encuesta.ESTADO_PUBLICADA)
            .order_by('-actualizado_en')
            .first()
        )
        if encuesta:
            return encuesta
        encuesta = (
            Encuesta.objects.filter(estado=Encuesta.ESTADO_PUBLICADA)
            .order_by('-actualizado_en')
            .first()
        )
        if not encuesta:
            self.stdout.write(
                self.style.WARNING(
                    'No hay encuestas publicadas. Ejecute primero: python manage.py seed_reportes_demo'
                )
            )
        return encuesta

    def _limpiar_demo(self, encuesta: Optional[Encuesta]) -> None:
        publicaciones = PublicacionBolsaLaboral.objects.filter(titulo__startswith=DEMO_PREFIX)
        for publicacion in publicaciones:
            if publicacion.imagen:
                publicacion.imagen.delete(save=False)
        total_bolsa = publicaciones.count()
        publicaciones.delete()

        if encuesta:
            total_eventos = EventoAuditoriaEncuesta.objects.filter(encuesta=encuesta).delete()[0]
        else:
            total_eventos = EventoAuditoriaEncuesta.objects.filter(
                encuesta__titulo__startswith=DEMO_PREFIX,
            ).delete()[0]

        self.stdout.write(
            self.style.NOTICE(
                f'Reset: {total_bolsa} publicación(es) y {total_eventos} evento(s) eliminados.'
            )
        )

    def _crear_eventos_auditoria(
        self,
        encuesta: Optional[Encuesta],
        rng: random.Random,
        max_eventos: int,
    ) -> int:
        if not encuesta:
            return 0

        respuestas = list(
            RespuestaEncuesta.objects.filter(encuesta=encuesta)
            .select_related('egresado')
            .order_by('-completada_en')[: max_eventos * 2]
        )
        if not respuestas:
            self.stdout.write(
                self.style.WARNING(
                    'No hay respuestas en la encuesta demo. Ejecute: python manage.py seed_reportes_demo'
                )
            )
            return 0

        rng.shuffle(respuestas)
        seleccionadas = respuestas[:max_eventos]
        ahora = timezone.now()
        creados = 0

        for indice, respuesta in enumerate(seleccionadas):
            if EventoAuditoriaEncuesta.objects.filter(respuesta_encuesta=respuesta).exists():
                continue

            snapshot_actual = serializar_respuestas_legibles(respuesta)
            fecha_base = respuesta.completada_en or ahora

            evento = EventoAuditoriaEncuesta.objects.create(
                tipo=EventoAuditoriaEncuesta.TIPO_ENVIO_INICIAL,
                respuesta_encuesta=respuesta,
                encuesta=encuesta,
                egresado=respuesta.egresado,
                snapshot_antes={},
                snapshot_despues=snapshot_actual,
                cambios=[],
            )
            EventoAuditoriaEncuesta.objects.filter(pk=evento.pk).update(registrado_en=fecha_base)
            creados += 1

            if indice % 3 != 0:
                continue

            antes, despues = _snapshot_con_cambio_situacion(
                snapshot_actual,
                antes=rng.choice(SITUACIONES_ANTES),
                despues=rng.choice(SITUACIONES_DESPUES),
            )
            if not antes:
                continue

            evento_edicion = EventoAuditoriaEncuesta.objects.create(
                tipo=EventoAuditoriaEncuesta.TIPO_EDICION,
                respuesta_encuesta=respuesta,
                encuesta=encuesta,
                egresado=respuesta.egresado,
                snapshot_antes=antes,
                snapshot_despues=despues,
                cambios=calcular_cambios(antes, despues),
            )
            fecha_edicion = fecha_base + timedelta(
                days=rng.randint(2, 20),
                hours=rng.randint(1, 10),
            )
            EventoAuditoriaEncuesta.objects.filter(pk=evento_edicion.pk).update(
                registrado_en=fecha_edicion,
            )
            creados += 1

            if indice % 9 != 0:
                continue

            clave = sorted(despues.keys(), key=lambda value: int(value))[0]
            antes_reenvio, despues_reenvio = _snapshot_con_cambio_situacion(
                despues,
                antes=despues[clave]['valor'],
                despues=rng.choice(SITUACIONES_DESPUES),
            )
            evento_reenvio = EventoAuditoriaEncuesta.objects.create(
                tipo=EventoAuditoriaEncuesta.TIPO_REENVIO,
                respuesta_encuesta=respuesta,
                encuesta=encuesta,
                egresado=respuesta.egresado,
                snapshot_antes=antes_reenvio,
                snapshot_despues=despues_reenvio,
                cambios=calcular_cambios(antes_reenvio, despues_reenvio),
            )
            fecha_reenvio = fecha_base + timedelta(
                days=rng.randint(25, 45),
                hours=rng.randint(1, 10),
            )
            EventoAuditoriaEncuesta.objects.filter(pk=evento_reenvio.pk).update(
                registrado_en=fecha_reenvio,
            )
            creados += 1

        return creados

    def _crear_bolsa_laboral(self, gestor, cantidad: int) -> int:
        creadas = 0
        for indice in range(cantidad):
            titulo = BOLSA_DEMO_TITULOS[indice]
            publicacion, creada = PublicacionBolsaLaboral.objects.get_or_create(
                titulo=titulo,
                defaults={
                    'descripcion': BOLSA_DEMO_DESCRIPCIONES[indice],
                    'enlace_contacto': BOLSA_DEMO_ENLACES[indice],
                    'estado': (
                        PublicacionBolsaLaboral.ESTADO_BORRADOR
                        if 'borrador' in titulo.lower()
                        else PublicacionBolsaLaboral.ESTADO_PUBLICADA
                    ),
                    'creado_por': gestor,
                },
            )
            if publicacion.imagen:
                publicacion.imagen.delete(save=False)
            archivo = _generar_imagen_bolsa(titulo, BOLSA_DEMO_COLORES[indice])
            publicacion.imagen.save(archivo.name, archivo, save=False)
            publicacion.descripcion = BOLSA_DEMO_DESCRIPCIONES[indice]
            publicacion.enlace_contacto = BOLSA_DEMO_ENLACES[indice]
            publicacion.creado_por = gestor
            publicacion.estado = (
                PublicacionBolsaLaboral.ESTADO_BORRADOR
                if 'borrador' in titulo.lower()
                else PublicacionBolsaLaboral.ESTADO_PUBLICADA
            )
            publicacion.save()
            if creada:
                creadas += 1
            else:
                creadas += 1
        return creadas
