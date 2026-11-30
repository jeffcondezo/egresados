from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch

import io
import os
from datetime import timedelta
from openpyxl import load_workbook
from PIL import Image

from .egresado_sqlserver import AlumnoConsultaGestor, ResultadoResolucionEgresado, SQLServerLookupError

from .escuelas_catalogo import (
    CARRERAS_CONEAU,
    CARRERAS_ICACIT,
    ESCUELAS_CATALOGO,
    choices_escuelas_formulario,
    listar_nombres_escuelas,
)
from .posgrado_catalogo import PROGRAMAS_POSGRADO, TIPO_MAESTRIA
from .encuesta_visibilidad import evaluar_preguntas_ocultas, reglas_para_encuesta
from .models import (
    ConfiguracionLoginEgresado,
    Egresado,
    Encuesta,
    EventoAuditoriaEncuesta,
    FilaMatrizPregunta,
    IndicadorFuenteEncuesta,
    IndicadorInstitucional,
    ObligacionReenvioEncuesta,
    OpcionPregunta,
    Pregunta,
    ProgramaAcademico,
    PublicacionBolsaLaboral,
    ReglaVisibilidadPregunta,
    RespuestaEncuesta,
    RespuestaMatriz,
    RespuestaPregunta,
    TableroIndicadorItem,
    TableroIndicadores,
)

def _imagen_prueba(nombre: str = 'test.png') -> SimpleUploadedFile:
    buffer = io.BytesIO()
    Image.new('RGB', (8, 8), color='red').save(buffer, format='PNG')
    buffer.seek(0)
    return SimpleUploadedFile(nombre, buffer.read(), content_type='image/png')


class EscuelasCatalogoTests(TestCase):
    def test_catalogo_tiene_27_escuelas(self) -> None:
        self.assertEqual(len(ESCUELAS_CATALOGO), 27)

    def test_choices_formulario_incluye_todas_las_escuelas(self) -> None:
        choices = choices_escuelas_formulario()
        self.assertEqual(len(choices), 28)
        self.assertIn('P21 — INGENIERÍA DE SISTEMAS', [label for _, label in choices])

    def test_grupos_icacit_y_coneau_particionan_catalogo(self) -> None:
        self.assertEqual(len(CARRERAS_ICACIT), 5)
        self.assertEqual(len(CARRERAS_CONEAU), 22)
        todas = set(listar_nombres_escuelas())
        self.assertEqual(set(CARRERAS_ICACIT) | set(CARRERAS_CONEAU), todas)
        self.assertEqual(set(CARRERAS_ICACIT) & set(CARRERAS_CONEAU), set())
        self.assertIn('INGENIERÍA CIVIL', CARRERAS_ICACIT)
        self.assertIn('INGENIERÍA DE SISTEMAS', CARRERAS_CONEAU)


class GestorConsultaAlumnosTests(TestCase):
    def setUp(self) -> None:
        self.gestor = get_user_model().objects.create_user(
            username='gestor_test',
            password='Gestor123!',
            first_name='Gestor',
            last_name='Prueba',
        )
        self.alumno = Egresado.objects.create(
            dni='12345678',
            codigo='20201234',
            apellido_paterno='Perez',
            apellido_materno='Lopez',
            nombres='Ana Lucia',
            facultad='Ingenieria',
            escuela='INGENIERÍA DE SISTEMAS',
        )
        self.alumno_sql = AlumnoConsultaGestor(
            dni='12345678',
            apellido_paterno='Perez',
            apellido_materno='Lopez',
            nombres='Ana Lucia',
            codigo='20201234',
            id_sit_alum='2',
            desc_sit_alum='Egresado',
            facultad='Ingenieria',
            escuela='INGENIERÍA DE SISTEMAS',
            anio_egreso=2020,
            puede_ingresar=True,
            registrado_local=True,
            tiene_password=False,
            egresado_id=self.alumno.pk,
        )

    def test_consulta_alumnos_inicia_vacia_sin_filtros(self) -> None:
        self.client.force_login(self.gestor)

        response = self.client.get(reverse('maestro:gestor_consulta_alumnos'))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['filtros_aplicados'])
        self.assertEqual(list(response.context['alumnos']), [])
        self.assertContains(response, 'Sin resultados aún')

    @patch('maestro.views.buscar_alumnos_para_gestor')
    def test_consulta_alumnos_filtra_por_dni(self, mock_buscar) -> None:
        mock_buscar.return_value = [self.alumno_sql]
        self.client.force_login(self.gestor)

        response = self.client.get(
            reverse('maestro:gestor_consulta_alumnos'),
            {'dni': '12345678'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['filtros_aplicados'])
        self.assertEqual(list(response.context['alumnos']), [self.alumno_sql])
        self.assertContains(response, 'Ana Lucia')
        self.assertContains(response, 'Pendiente activación')
        self.assertContains(response, 'Editar')
        self.assertContains(
            response,
            reverse('maestro:gestor_egresado_editar', args=[self.alumno.pk]),
        )
        mock_buscar.assert_called_once_with(
            dni='12345678',
            codigo='',
            situaciones_permitidas=['2', '3', '4', '13', '14'],
        )

    def test_gestor_puede_abrir_edicion_desde_consulta(self) -> None:
        self.client.force_login(self.gestor)
        response = self.client.get(
            reverse('maestro:gestor_egresado_editar', args=[self.alumno.pk]),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.alumno.nombre_completo)

    @patch('maestro.views.buscar_alumnos_para_gestor')
    def test_consulta_alumnos_filtra_por_codigo(self, mock_buscar) -> None:
        mock_buscar.return_value = [self.alumno_sql]
        self.client.force_login(self.gestor)

        response = self.client.get(
            reverse('maestro:gestor_consulta_alumnos'),
            {'codigo': '2020'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['filtros_aplicados'])
        self.assertEqual(list(response.context['alumnos']), [self.alumno_sql])
        self.assertContains(response, '20201234')
        mock_buscar.assert_called_once_with(
            dni='',
            codigo='2020',
            situaciones_permitidas=['2', '3', '4', '13', '14'],
        )

    @patch('maestro.views.buscar_alumnos_para_gestor', side_effect=SQLServerLookupError('fallo'))
    def test_consulta_alumnos_muestra_error_sql(self, _mock_buscar) -> None:
        self.client.force_login(self.gestor)

        response = self.client.get(
            reverse('maestro:gestor_consulta_alumnos'),
            {'dni': '12345678'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['sql_disponible'])
        self.assertEqual(list(response.context['alumnos']), [])
        self.assertContains(response, 'No se pudo consultar SQL Server')


class GestorEncuestasTests(TestCase):
    def setUp(self) -> None:
        self.gestor = get_user_model().objects.create_user(
            username='gestor_encuestas',
            password='Gestor123!',
        )
        self.encuesta = Encuesta.objects.create(
            titulo='Encuesta de prueba',
            descripcion='Descripción',
            creado_por=self.gestor,
        )

    def test_lista_encuestas_requiere_login(self) -> None:
        response = self.client.get(reverse('maestro:gestor_encuestas_lista'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/acceso/gestores/', response.url)

    def test_reporte_requiere_login(self) -> None:
        response = self.client.get(
            reverse('maestro:gestor_encuesta_reporte', args=[self.encuesta.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn('/acceso/gestores/', response.url)

    def test_reporte_html_muestra_descargar_excel(self) -> None:
        self.client.force_login(self.gestor)
        response = self.client.get(
            reverse('maestro:gestor_encuesta_reporte', args=[self.encuesta.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Descargar Excel')

    def test_reporte_excel_descarga_archivo(self) -> None:
        self.client.force_login(self.gestor)
        response = self.client.get(
            reverse('maestro:gestor_encuesta_reporte_excel', args=[self.encuesta.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            response['Content-Type'],
        )
        self.assertIn('attachment;', response['Content-Disposition'])
        self.assertIn(f'reporte_encuesta_{self.encuesta.pk}.xlsx', response['Content-Disposition'])

    def test_reporte_excel_incluye_fecha_hora_y_codigo(self) -> None:
        from datetime import datetime

        from django.utils import timezone
        from openpyxl import load_workbook

        eg = Egresado.objects.create(
            dni='55550001',
            apellido_paterno='ZETA',
            codigo='2018110099',
            escuela='INGENIERÍA DE SISTEMAS',
        )
        resp = RespuestaEncuesta.objects.create(encuesta=self.encuesta, egresado=eg)
        RespuestaEncuesta.objects.filter(pk=resp.pk).update(
            completada_en=timezone.make_aware(datetime(2025, 3, 10, 14, 45, 30))
        )

        self.client.force_login(self.gestor)
        response = self.client.get(
            reverse('maestro:gestor_encuesta_reporte_excel', args=[self.encuesta.pk])
        )
        self.assertEqual(response.status_code, 200)
        wb = load_workbook(io.BytesIO(response.content))
        ws = wb['Respuestas']
        headers = [c.value for c in ws[1]]
        self.assertEqual(headers[1], 'fecha_respuesta')
        self.assertEqual(headers[2], 'hora_respuesta')
        self.assertEqual(headers[3], 'dni')
        self.assertEqual(headers[4], 'codigo')
        self.assertEqual(ws.cell(row=2, column=2).value, '2025-03-10')
        self.assertEqual(ws.cell(row=2, column=3).value, '14:45:30')
        self.assertEqual(ws.cell(row=2, column=5).value, '2018110099')

    def test_reporte_agrega_conteos_seleccion_unica(self) -> None:
        pregunta = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='¿Trabaja?',
            tipo=Pregunta.TIPO_SELECCION_UNICA,
        )
        op_si = OpcionPregunta.objects.create(pregunta=pregunta, texto='Sí', orden=1)
        op_no = OpcionPregunta.objects.create(pregunta=pregunta, texto='No', orden=2)
        eg1 = Egresado.objects.create(dni='55555555', apellido_paterno='A', escuela='INGENIERÍA DE SISTEMAS')
        eg2 = Egresado.objects.create(dni='66666666', apellido_paterno='B', escuela='INGENIERÍA DE SISTEMAS')
        r1 = RespuestaEncuesta.objects.create(encuesta=self.encuesta, egresado=eg1)
        r2 = RespuestaEncuesta.objects.create(encuesta=self.encuesta, egresado=eg2)
        RespuestaPregunta.objects.create(respuesta_encuesta=r1, pregunta=pregunta, opcion=op_si)
        RespuestaPregunta.objects.create(respuesta_encuesta=r2, pregunta=pregunta, opcion=op_no)

        self.client.force_login(self.gestor)
        response = self.client.get(
            reverse('maestro:gestor_encuesta_reporte', args=[self.encuesta.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Sí')
        self.assertContains(response, 'No')
        self.assertContains(response, '50.0%')

    def test_reportes_index_requiere_login(self) -> None:
        response = self.client.get(reverse('maestro:gestor_reportes_index'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/acceso/gestores/', response.url)

    def test_reporte_data_filtra_por_escuela(self) -> None:
        pregunta = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='¿Trabaja?',
            tipo=Pregunta.TIPO_SELECCION_UNICA,
        )
        op_si = OpcionPregunta.objects.create(pregunta=pregunta, texto='Sí', orden=1)
        OpcionPregunta.objects.create(pregunta=pregunta, texto='No', orden=2)
        eg_sis = Egresado.objects.create(
            dni='77777777',
            apellido_paterno='C',
            escuela='INGENIERÍA DE SISTEMAS',
        )
        eg_civ = Egresado.objects.create(
            dni='88888888',
            apellido_paterno='D',
            escuela='INGENIERÍA CIVIL',
        )
        r1 = RespuestaEncuesta.objects.create(encuesta=self.encuesta, egresado=eg_sis)
        r2 = RespuestaEncuesta.objects.create(encuesta=self.encuesta, egresado=eg_civ)
        RespuestaPregunta.objects.create(respuesta_encuesta=r1, pregunta=pregunta, opcion=op_si)
        RespuestaPregunta.objects.create(respuesta_encuesta=r2, pregunta=pregunta, opcion=op_si)

        self.client.force_login(self.gestor)
        response = self.client.get(
            reverse('maestro:gestor_encuesta_reporte_data', args=[self.encuesta.pk]),
            {'escuela': 'INGENIERÍA DE SISTEMAS'},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['resumen']['total_respuestas'], 1)

    def test_reporte_excel_respeta_filtro_escuela(self) -> None:
        eg_sis = Egresado.objects.create(
            dni='99999990',
            apellido_paterno='E',
            escuela='INGENIERÍA DE SISTEMAS',
        )
        eg_civ = Egresado.objects.create(
            dni='99999991',
            apellido_paterno='F',
            escuela='INGENIERÍA CIVIL',
        )
        RespuestaEncuesta.objects.create(encuesta=self.encuesta, egresado=eg_sis)
        RespuestaEncuesta.objects.create(encuesta=self.encuesta, egresado=eg_civ)

        self.client.force_login(self.gestor)
        response = self.client.get(
            reverse('maestro:gestor_encuesta_reporte_excel', args=[self.encuesta.pk]),
            {'escuela': 'INGENIERÍA DE SISTEMAS'},
        )
        self.assertEqual(response.status_code, 200)
        wb = load_workbook(io.BytesIO(response.content))
        ws = wb['Respuestas']
        self.assertEqual(ws.max_row, 2)  # header + 1 fila

    def test_crear_encuesta_en_borrador(self) -> None:
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_encuesta_crear'),
            {
                'titulo': 'Nueva encuesta',
                'descripcion': 'Texto',
                'nivel': Encuesta.NIVEL_PREGRADO,
                'carreras_pregrado': [
                    'INGENIERÍA DE SISTEMAS',
                    'INGENIERÍA CIVIL',
                ],
            },
        )
        self.assertEqual(response.status_code, 302)
        encuesta = Encuesta.objects.get(titulo='Nueva encuesta')
        self.assertEqual(encuesta.estado, Encuesta.ESTADO_BORRADOR)
        self.assertEqual(encuesta.nivel, Encuesta.NIVEL_PREGRADO)
        self.assertEqual(encuesta.carreras_pregrado, [
            'INGENIERÍA DE SISTEMAS',
            'INGENIERÍA CIVIL',
        ])
        self.assertEqual(encuesta.creado_por, self.gestor)

    def test_crear_encuesta_posgrado_maestria(self) -> None:
        self.client.force_login(self.gestor)
        programa = PROGRAMAS_POSGRADO[TIPO_MAESTRIA][0][1]
        response = self.client.post(
            reverse('maestro:gestor_encuesta_crear'),
            {
                'titulo': 'Encuesta posgrado',
                'descripcion': 'Texto',
                'nivel': Encuesta.NIVEL_POSGRADO,
                'tipo_posgrado': TIPO_MAESTRIA,
                'programas_posgrado': [programa],
            },
        )
        self.assertEqual(response.status_code, 302)
        encuesta = Encuesta.objects.get(titulo='Encuesta posgrado')
        self.assertEqual(encuesta.nivel, Encuesta.NIVEL_POSGRADO)
        self.assertEqual(encuesta.tipo_posgrado, TIPO_MAESTRIA)
        self.assertEqual(encuesta.programas_posgrado, [programa])

    def test_crear_encuesta_pregrado_sin_carreras_falla(self) -> None:
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_encuesta_crear'),
            {
                'titulo': 'Sin carreras',
                'descripcion': '',
                'nivel': Encuesta.NIVEL_PREGRADO,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Encuesta.objects.filter(titulo='Sin carreras').exists())

    def test_crear_pregunta_seleccion_unica(self) -> None:
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_pregunta_crear', args=[self.encuesta.pk]),
            {
                'titulo': '¿Cuál es su situación laboral?',
                'tipo': Pregunta.TIPO_SELECCION_UNICA,
                'obligatoria': True,
                'alcance': Encuesta.ALCANCE_TODOS,
                'opciones-TOTAL_FORMS': 2,
                'opciones-INITIAL_FORMS': 0,
                'opciones-MIN_NUM_FORMS': 0,
                'opciones-MAX_NUM_FORMS': 1000,
                'opciones-0-texto': 'Empleado',
                'opciones-1-texto': 'Desempleado',
            },
        )
        self.assertEqual(response.status_code, 302)
        pregunta = self.encuesta.preguntas.get()
        self.assertEqual(pregunta.tipo, Pregunta.TIPO_SELECCION_UNICA)
        self.assertEqual(pregunta.opciones.count(), 2)

    def test_crear_pregunta_con_plantilla_satisfaccion(self) -> None:
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_pregunta_crear', args=[self.encuesta.pk]),
            {
                'titulo': '¿Qué tan satisfecho está?',
                'tipo': Pregunta.TIPO_SELECCION_UNICA,
                'obligatoria': True,
                'alcance': Encuesta.ALCANCE_TODOS,
                'opciones-TOTAL_FORMS': 4,
                'opciones-INITIAL_FORMS': 0,
                'opciones-MIN_NUM_FORMS': 0,
                'opciones-MAX_NUM_FORMS': 1000,
                'opciones-0-texto': 'Totalmente satisfecho',
                'opciones-1-texto': 'Satisfecho',
                'opciones-2-texto': 'Insatisfecho',
                'opciones-3-texto': 'Muy insatisfecho',
            },
        )
        self.assertEqual(response.status_code, 302)
        pregunta = self.encuesta.preguntas.get()
        self.assertEqual(pregunta.opciones.count(), 4)

    def test_crear_pregunta_matriz_seleccion(self) -> None:
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_pregunta_crear', args=[self.encuesta.pk]),
            {
                'titulo': 'Califique su satisfacción con:',
                'tipo': Pregunta.TIPO_MATRIZ_SELECCION,
                'obligatoria': True,
                'alcance': Encuesta.ALCANCE_TODOS,
                'opciones-TOTAL_FORMS': 4,
                'opciones-INITIAL_FORMS': 0,
                'opciones-MIN_NUM_FORMS': 0,
                'opciones-MAX_NUM_FORMS': 1000,
                'opciones-0-texto': 'Muy satisfecho',
                'opciones-1-texto': 'Satisfecho',
                'opciones-2-texto': 'Insatisfecho',
                'opciones-3-texto': 'Muy insatisfecho',
                'filas_matriz-TOTAL_FORMS': 3,
                'filas_matriz-INITIAL_FORMS': 0,
                'filas_matriz-MIN_NUM_FORMS': 0,
                'filas_matriz-MAX_NUM_FORMS': 1000,
                'filas_matriz-0-texto': 'Servicio de bienestar universitario',
                'filas_matriz-1-texto': 'El servicio de salud',
                'filas_matriz-2-texto': 'Los talleres deportivos, arte y cultura',
            },
        )
        self.assertEqual(response.status_code, 302)
        pregunta = self.encuesta.preguntas.get()
        self.assertEqual(pregunta.tipo, Pregunta.TIPO_MATRIZ_SELECCION)
        self.assertEqual(pregunta.opciones.count(), 4)
        self.assertEqual(pregunta.filas_matriz.count(), 3)

    def test_publicar_falla_matriz_sin_filas(self) -> None:
        pregunta = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='Matriz incompleta',
            tipo=Pregunta.TIPO_MATRIZ_SELECCION,
        )
        OpcionPregunta.objects.bulk_create([
            OpcionPregunta(pregunta=pregunta, texto='A', orden=1),
            OpcionPregunta(pregunta=pregunta, texto='B', orden=2),
        ])
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_encuesta_publicar', args=[self.encuesta.pk]),
            {'alcance': Encuesta.ALCANCE_TODOS},
        )
        self.assertEqual(response.status_code, 302)
        self.encuesta.refresh_from_db()
        self.assertEqual(self.encuesta.estado, Encuesta.ESTADO_BORRADOR)

    def test_publicar_ok_con_matriz_valida(self) -> None:
        pregunta = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='Califique su satisfacción con:',
            tipo=Pregunta.TIPO_MATRIZ_SELECCION,
        )
        OpcionPregunta.objects.bulk_create([
            OpcionPregunta(pregunta=pregunta, texto='Muy satisfecho', orden=1),
            OpcionPregunta(pregunta=pregunta, texto='Satisfecho', orden=2),
        ])
        FilaMatrizPregunta.objects.create(
            pregunta=pregunta,
            texto='Servicio de salud',
            orden=1,
        )
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_encuesta_publicar', args=[self.encuesta.pk]),
            {'alcance': Encuesta.ALCANCE_TODOS},
        )
        self.assertEqual(response.status_code, 302)
        self.encuesta.refresh_from_db()
        self.assertEqual(self.encuesta.estado, Encuesta.ESTADO_PUBLICADA)

    def test_publicar_falla_sin_preguntas(self) -> None:
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_encuesta_publicar', args=[self.encuesta.pk]),
            {'alcance': Encuesta.ALCANCE_TODOS},
        )
        self.assertEqual(response.status_code, 302)
        self.encuesta.refresh_from_db()
        self.assertEqual(self.encuesta.estado, Encuesta.ESTADO_BORRADOR)

    def test_publicar_ok_con_pregunta_valida(self) -> None:
        pregunta = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='Comentario',
            tipo=Pregunta.TIPO_TEXTO_LARGO,
        )
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_encuesta_publicar', args=[self.encuesta.pk]),
            {'alcance': Encuesta.ALCANCE_TODOS},
        )
        self.assertEqual(response.status_code, 302)
        self.encuesta.refresh_from_db()
        self.assertEqual(self.encuesta.estado, Encuesta.ESTADO_PUBLICADA)

    def test_despublicar_vuelve_a_borrador(self) -> None:
        Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='Pregunta',
            tipo=Pregunta.TIPO_TEXTO_LARGO,
        )
        self.encuesta.estado = Encuesta.ESTADO_PUBLICADA
        self.encuesta.save(update_fields=['estado'])
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_encuesta_despublicar', args=[self.encuesta.pk]),
        )
        self.assertEqual(response.status_code, 302)
        self.encuesta.refresh_from_db()
        self.assertEqual(self.encuesta.estado, Encuesta.ESTADO_BORRADOR)
        detalle = self.client.get(
            reverse('maestro:gestor_encuesta_detalle', args=[self.encuesta.pk]),
        )
        self.assertContains(detalle, 'Editar')

    def test_publicar_con_alcance_escuela(self) -> None:
        Egresado.objects.create(
            dni='11111111',
            apellido_paterno='Lopez',
            escuela='INGENIERÍA DE SISTEMAS',
        )
        pregunta = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='Comentario',
            tipo=Pregunta.TIPO_TEXTO_LARGO,
        )
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_encuesta_publicar', args=[self.encuesta.pk]),
            {
                'alcance': Encuesta.ALCANCE_ESCUELA,
                'escuela': 'INGENIERÍA DE SISTEMAS',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.encuesta.refresh_from_db()
        self.assertEqual(self.encuesta.estado, Encuesta.ESTADO_PUBLICADA)
        self.assertEqual(self.encuesta.alcance, Encuesta.ALCANCE_ESCUELA)
        self.assertEqual(self.encuesta.escuela, 'INGENIERÍA DE SISTEMAS')

    def test_crear_pregunta_con_alcance_escuela(self) -> None:
        Egresado.objects.create(
            dni='44444444',
            apellido_paterno='Diaz',
            escuela='INGENIERÍA CIVIL',
        )
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_pregunta_crear', args=[self.encuesta.pk]),
            {
                'titulo': 'Pregunta solo civil',
                'tipo': Pregunta.TIPO_TEXTO_LARGO,
                'obligatoria': True,
                'alcance': Encuesta.ALCANCE_ESCUELA,
                'escuela': 'INGENIERÍA CIVIL',
            },
        )
        self.assertEqual(response.status_code, 302)
        pregunta = self.encuesta.preguntas.get(titulo='Pregunta solo civil')
        self.assertEqual(pregunta.alcance, Encuesta.ALCANCE_ESCUELA)
        self.assertEqual(pregunta.escuela, 'INGENIERÍA CIVIL')

    def test_encuesta_publicada_no_permite_editar_pregunta(self) -> None:
        self.encuesta.estado = Encuesta.ESTADO_PUBLICADA
        self.encuesta.save()
        pregunta = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='Pregunta',
            tipo=Pregunta.TIPO_ENTERO,
        )
        self.client.force_login(self.gestor)
        response = self.client.get(
            reverse('maestro:gestor_pregunta_editar', args=[self.encuesta.pk, pregunta.pk]),
        )
        self.assertEqual(response.status_code, 302)
        self.assertRedirects(
            response,
            reverse('maestro:gestor_encuesta_detalle', args=[self.encuesta.pk]),
        )

    def test_crear_regla_visibilidad(self) -> None:
        pregunta1 = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='¿Situación laboral?',
            tipo=Pregunta.TIPO_SELECCION_UNICA,
        )
        op_empleado = OpcionPregunta.objects.create(
            pregunta=pregunta1, texto='Empleado', orden=1,
        )
        OpcionPregunta.objects.create(pregunta=pregunta1, texto='Desempleado', orden=2)
        pregunta2 = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=2,
            titulo='Detalle empleo',
            tipo=Pregunta.TIPO_TEXTO_LARGO,
            obligatoria=True,
        )
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_encuesta_reglas', args=[self.encuesta.pk]),
            {
                'pregunta_disparadora': pregunta1.pk,
                'opcion': op_empleado.pk,
                'preguntas_visibles': [pregunta2.pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        regla = ReglaVisibilidadPregunta.objects.get()
        self.assertEqual(regla.opcion_id, op_empleado.pk)
        self.assertEqual(list(regla.preguntas_visibles.all()), [pregunta2])

    def test_detalle_oculta_pregunta_condicional_por_defecto(self) -> None:
        pregunta1 = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='¿Trabaja?',
            tipo=Pregunta.TIPO_SELECCION_UNICA,
        )
        op_si = OpcionPregunta.objects.create(pregunta=pregunta1, texto='Sí', orden=1)
        OpcionPregunta.objects.create(pregunta=pregunta1, texto='No', orden=2)
        pregunta2 = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=2,
            titulo='Detalle empleo',
            tipo=Pregunta.TIPO_TEXTO_LARGO,
        )
        regla = ReglaVisibilidadPregunta.objects.create(
            encuesta=self.encuesta,
            pregunta_disparadora=pregunta1,
            opcion=op_si,
        )
        regla.preguntas_visibles.add(pregunta2)

        self.client.force_login(self.gestor)
        response = self.client.get(
            reverse('maestro:gestor_encuesta_detalle', args=[self.encuesta.pk]),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'data-pregunta-id="{pregunta2.pk}"')
        self.assertContains(response, 'encuesta-respuesta-card--oculta')
        self.assertContains(response, 'reglas-visibilidad-data')
        self.assertEqual(
            response.context['preguntas_condicionales_ids'],
            {pregunta2.pk},
        )

    def test_regla_rechaza_pregunta_anterior(self) -> None:
        pregunta1 = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=2,
            titulo='Disparadora',
            tipo=Pregunta.TIPO_SELECCION_UNICA,
        )
        opcion = OpcionPregunta.objects.create(pregunta=pregunta1, texto='Sí', orden=1)
        OpcionPregunta.objects.create(pregunta=pregunta1, texto='No', orden=2)
        pregunta_anterior = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='Anterior',
            tipo=Pregunta.TIPO_TEXTO_LARGO,
        )
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_encuesta_reglas', args=[self.encuesta.pk]),
            {
                'pregunta_disparadora': pregunta1.pk,
                'opcion': opcion.pk,
                'preguntas_visibles': [pregunta_anterior.pk],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(ReglaVisibilidadPregunta.objects.exists())

    def test_mover_pregunta_arriba_abajo(self) -> None:
        p1 = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='Primera',
            tipo=Pregunta.TIPO_TEXTO_CORTO,
        )
        p2 = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=2,
            titulo='Segunda',
            tipo=Pregunta.TIPO_TEXTO_CORTO,
        )
        self.client.force_login(self.gestor)
        url_mover = reverse(
            'maestro:gestor_pregunta_mover',
            args=[self.encuesta.pk, p2.pk],
        )
        response = self.client.post(url_mover, {'direccion': 'arriba'})
        self.assertEqual(response.status_code, 302)
        p1.refresh_from_db()
        p2.refresh_from_db()
        self.assertEqual(p2.orden, 1)
        self.assertEqual(p1.orden, 2)

        response = self.client.post(url_mover, {'direccion': 'abajo'})
        self.assertEqual(response.status_code, 302)
        p1.refresh_from_db()
        p2.refresh_from_db()
        self.assertEqual(p1.orden, 1)
        self.assertEqual(p2.orden, 2)

    def test_mover_pregunta_bloqueado_por_regla_visibilidad(self) -> None:
        disparadora = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='¿Trabaja?',
            tipo=Pregunta.TIPO_SELECCION_UNICA,
        )
        op_si = OpcionPregunta.objects.create(pregunta=disparadora, texto='Sí', orden=1)
        visible = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=2,
            titulo='Detalle',
            tipo=Pregunta.TIPO_TEXTO_LARGO,
        )
        regla = ReglaVisibilidadPregunta.objects.create(
            encuesta=self.encuesta,
            pregunta_disparadora=disparadora,
            opcion=op_si,
        )
        regla.preguntas_visibles.add(visible)

        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse(
                'maestro:gestor_pregunta_mover',
                args=[self.encuesta.pk, visible.pk],
            ),
            {'direccion': 'arriba'},
        )
        self.assertEqual(response.status_code, 302)
        disparadora.refresh_from_db()
        visible.refresh_from_db()
        self.assertEqual(disparadora.orden, 1)
        self.assertEqual(visible.orden, 2)

    def test_mover_pregunta_bloqueado_si_encuesta_publicada(self) -> None:
        pregunta = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='A',
            tipo=Pregunta.TIPO_TEXTO_CORTO,
        )
        Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=2,
            titulo='B',
            tipo=Pregunta.TIPO_TEXTO_CORTO,
        )
        self.encuesta.estado = Encuesta.ESTADO_PUBLICADA
        self.encuesta.save()
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse(
                'maestro:gestor_pregunta_mover',
                args=[self.encuesta.pk, pregunta.pk],
            ),
            {'direccion': 'abajo'},
        )
        self.assertEqual(response.status_code, 302)
        self.assertRedirects(
            response,
            reverse('maestro:gestor_encuesta_detalle', args=[self.encuesta.pk]),
        )
        pregunta.refresh_from_db()
        self.assertEqual(pregunta.orden, 1)


class EncuestaAsistenciaReporteTests(TestCase):
    def setUp(self) -> None:
        self.gestor = get_user_model().objects.create_user(
            username='gestor_asistencia',
            password='Gestor123!',
        )
        self.encuesta = Encuesta.objects.create(
            titulo='Reporte asistencia',
            estado=Encuesta.ESTADO_PUBLICADA,
            nivel=Encuesta.NIVEL_PREGRADO,
            alcance=Encuesta.ALCANCE_TODOS,
            carreras_pregrado=['INGENIERÍA DE SISTEMAS', 'INGENIERÍA CIVIL'],
            creado_por=self.gestor,
        )
        self.eg_completo = Egresado.objects.create(
            dni='91000001',
            codigo='COD-COMPLETO',
            apellido_paterno='COMPLETO',
            nombres='Ana',
            escuela='INGENIERÍA DE SISTEMAS',
            situacion_academica='EGRESADO',
            tiempo_estudio='5 años',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
        )
        self.eg_pendiente = Egresado.objects.create(
            dni='91000002',
            codigo='COD-PENDIENTE',
            apellido_paterno='PENDIENTE',
            nombres='Luis',
            escuela='INGENIERÍA CIVIL',
            situacion_academica='EGRESADO',
            tiempo_estudio='6 años',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
        )
        self.eg_no_elegible = Egresado.objects.create(
            dni='91000003',
            codigo='COD-NO',
            apellido_paterno='NOELEGIBLE',
            nombres='Rosa',
            escuela='MEDICINA HUMANA',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
        )
        self.respuesta = RespuestaEncuesta.objects.create(
            encuesta=self.encuesta,
            egresado=self.eg_completo,
        )

    def test_vistas_completados_y_pendientes_muestran_listas(self) -> None:
        self.client.force_login(self.gestor)

        completados = self.client.get(
            reverse('maestro:gestor_encuesta_reporte_completados', args=[self.encuesta.pk]),
        )
        self.assertEqual(completados.status_code, 200)
        self.assertEqual(completados.context['asistencia'].total_elegibles, 2)
        self.assertEqual(completados.context['asistencia'].total_completados, 1)
        self.assertEqual(completados.context['asistencia'].total_pendientes, 1)
        self.assertEqual(completados.context['completados_page'].paginator.count, 1)
        self.assertContains(completados, 'COMPLETO')
        self.assertContains(completados, 'EGRESADO')
        self.assertContains(completados, '5 años')
        self.assertNotContains(completados, 'PENDIENTE</td>')

        pendientes = self.client.get(
            reverse('maestro:gestor_encuesta_reporte_pendientes', args=[self.encuesta.pk]),
        )
        self.assertEqual(pendientes.status_code, 200)
        self.assertEqual(pendientes.context['pendientes_page'].paginator.count, 1)
        self.assertContains(pendientes, 'PENDIENTE')
        self.assertContains(pendientes, 'Tiempo de estudio')
        self.assertNotContains(pendientes, 'NOELEGIBLE')

    def test_vista_legacy_redirige_a_urls_separadas(self) -> None:
        self.client.force_login(self.gestor)

        completados = self.client.get(
            reverse('maestro:gestor_encuesta_reporte', args=[self.encuesta.pk]),
            {'vista': 'completados'},
        )
        self.assertRedirects(
            completados,
            reverse('maestro:gestor_encuesta_reporte_completados', args=[self.encuesta.pk]),
        )

        pendientes = self.client.get(
            reverse('maestro:gestor_encuesta_reporte', args=[self.encuesta.pk]),
            {'vista': 'pendientes'},
        )
        self.assertRedirects(
            pendientes,
            reverse('maestro:gestor_encuesta_reporte_pendientes', args=[self.encuesta.pk]),
        )

    def test_filtro_escuela_reduce_completados_y_pendientes(self) -> None:
        self.client.force_login(self.gestor)

        completados = self.client.get(
            reverse('maestro:gestor_encuesta_reporte_completados', args=[self.encuesta.pk]),
            {'escuela': 'INGENIERÍA DE SISTEMAS'},
        )
        self.assertEqual(completados.context['completados_page'].paginator.count, 1)
        self.assertEqual(completados.context['asistencia'].total_elegibles, 1)
        self.assertEqual(completados.context['asistencia'].total_pendientes, 0)

        pendientes = self.client.get(
            reverse('maestro:gestor_encuesta_reporte_pendientes', args=[self.encuesta.pk]),
            {'escuela': 'INGENIERÍA CIVIL'},
        )
        self.assertEqual(pendientes.context['pendientes_page'].paginator.count, 1)
        self.assertContains(pendientes, 'PENDIENTE')

    def test_filtro_fecha_solo_afecta_completados(self) -> None:
        ayer = timezone.now() - timedelta(days=1)
        manana = timezone.now() + timedelta(days=1)
        RespuestaEncuesta.objects.filter(pk=self.respuesta.pk).update(completada_en=ayer)

        self.client.force_login(self.gestor)
        completados = self.client.get(
            reverse('maestro:gestor_encuesta_reporte_completados', args=[self.encuesta.pk]),
            {'desde': manana.date().isoformat()},
        )
        self.assertEqual(completados.context['completados_page'].paginator.count, 0)

        pendientes = self.client.get(
            reverse('maestro:gestor_encuesta_reporte_pendientes', args=[self.encuesta.pk]),
            {'desde': manana.date().isoformat()},
        )
        self.assertEqual(pendientes.context['pendientes_page'].paginator.count, 1)

    def test_excel_completados_y_pendientes(self) -> None:
        self.client.force_login(self.gestor)

        completados = self.client.get(
            reverse('maestro:gestor_encuesta_reporte_completados_excel', args=[self.encuesta.pk])
        )
        self.assertEqual(completados.status_code, 200)
        self.assertIn('completados_encuesta', completados['Content-Disposition'])
        wb_completados = load_workbook(io.BytesIO(completados.content))
        ws_completados = wb_completados['Completados']
        self.assertEqual(ws_completados.max_row, 2)
        self.assertEqual(ws_completados['A2'].value, '91000001')
        self.assertEqual(ws_completados['B2'].value, 'COD-COMPLETO')
        headers_comp = [cell.value for cell in ws_completados[1]]
        self.assertIn('Situación académica', headers_comp)
        self.assertIn('Fecha de respuesta', headers_comp)
        self.assertIn('Hora de respuesta', headers_comp)
        self.assertNotIn('Completada en', headers_comp)
        self.assertNotIn('Nota promedio de egreso', headers_comp)

        pendientes = self.client.get(
            reverse('maestro:gestor_encuesta_reporte_pendientes_excel', args=[self.encuesta.pk])
        )
        self.assertEqual(pendientes.status_code, 200)
        self.assertIn('pendientes_encuesta', pendientes['Content-Disposition'])
        wb_pendientes = load_workbook(io.BytesIO(pendientes.content))
        ws_pendientes = wb_pendientes['Pendientes']
        self.assertEqual(ws_pendientes.max_row, 2)
        self.assertEqual(ws_pendientes['A2'].value, '91000002')


class SqlServerConnectionStringTests(SimpleTestCase):
    def test_windows_auth_sin_usuario(self) -> None:
        from .sqlserver import build_connection_string

        with patch.dict(os.environ, {}, clear=True):
            cs = build_connection_string()
        self.assertIn('Trusted_Connection=yes;', cs)
        self.assertNotIn('UID=', cs)

    def test_buscar_alumno_sql_compara_situacion_como_entero(self) -> None:
        from maestro.egresado_sqlserver import (
            BUSCAR_ALUMNOS_POR_CODIGOS_SQL,
            BUSCAR_ALUMNOS_POR_CLAVES_SQL,
            BUSCAR_PERSONAS_POR_DNI_SQL,
            BUSCAR_PERSONAS_POR_CODIGOS_SQL,
            _norm_id_sit_alum,
        )

        self.assertIn('FROM', BUSCAR_PERSONAS_POR_DNI_SQL)
        self.assertNotIn('INNER JOIN', BUSCAR_PERSONAS_POR_DNI_SQL)
        self.assertNotIn('INNER JOIN', BUSCAR_PERSONAS_POR_CODIGOS_SQL)
        self.assertNotIn('INNER JOIN', BUSCAR_ALUMNOS_POR_CLAVES_SQL)
        self.assertIn('a.Id_Gen = e.Id_Gen', BUSCAR_ALUMNOS_POR_CODIGOS_SQL)
        self.assertIn('a.Id_Gen = e.Id_Gen', BUSCAR_ALUMNOS_POR_CLAVES_SQL)
        self.assertIn('CAST(a.Id_Sit_Alum AS INT) IN', BUSCAR_ALUMNOS_POR_CODIGOS_SQL)
        self.assertIn('CAST(a.Codigo AS VARCHAR(30)) IN', BUSCAR_ALUMNOS_POR_CODIGOS_SQL)
        self.assertIn('CAST(a.Id_Alumno AS VARCHAR(30)) IN', BUSCAR_ALUMNOS_POR_CODIGOS_SQL)
        self.assertIn('{claves_ph}', BUSCAR_ALUMNOS_POR_CODIGOS_SQL)
        self.assertEqual(_norm_id_sit_alum('02'), '2')
        self.assertEqual(_norm_id_sit_alum('03'), '3')
        self.assertEqual(_norm_id_sit_alum(2), '2')
        self.assertEqual(_norm_id_sit_alum('2'), '2')

    def test_sql_auth_con_usuario_en_entorno(self) -> None:
        from .sqlserver import build_connection_string

        env = {
            'SQLSERVER_HOST': 'prod-sql',
            'SQLSERVER_USER': 'app_egresados',
            'SQLSERVER_PASSWORD': 'secreto',
        }
        with patch.dict(os.environ, env, clear=True):
            cs = build_connection_string()
        self.assertIn('SERVER=prod-sql;', cs)
        self.assertIn('UID=app_egresados;', cs)
        self.assertIn('PWD=secreto;', cs)
        self.assertNotIn('Trusted_Connection', cs)


class EgresadoIntegracionSqlTests(TestCase):
    def test_sexo_desde_id_sql(self) -> None:
        from maestro.egresado_sqlserver import _sexo_desde_id_sql

        self.assertEqual(_sexo_desde_id_sql(1), 'M')
        self.assertEqual(_sexo_desde_id_sql('2'), 'F')
        self.assertEqual(_sexo_desde_id_sql(3), '')
        self.assertEqual(_sexo_desde_id_sql(None), '')

    def test_crear_egresado_desde_sql_copia_datos_academicos(self) -> None:
        from maestro.egresado_sqlserver import crear_egresado_desde_sql

        persona = {
            'DNI': '90000002',
            'Paterno': 'LOPEZ',
            'Id_Sexo': 2,
            'E_Mail': '',
            'EMail_UNHV': '',
            'Telefono': '',
            'Materno': '',
            'Nombres': '',
            'Fech_Nac': None,
        }
        trayectorias = [{
            'Codigo_Alumno': '99000002',
            'Id_Alumno': '99000002',
            'Id_Sit_Alum': '2',
            'Desc_Sit_Alum': 'EGRESADO',
            'Duracion': '5 años',
            'Anio_Ingre': 2015,
            'Anio_Egre': 2020,
            'Desc_Facu': 'INGENIERÍA',
            'Desc_EAP': 'SISTEMAS',
            'Id_Niv_Acad': '1',
            'Email_Alumno': '',
        }]
        egresado = crear_egresado_desde_sql(persona, trayectorias)
        self.assertEqual(egresado.codigo, '99000002')
        self.assertEqual(egresado.id_sit_alum, '2')
        self.assertEqual(egresado.situacion_academica, 'EGRESADO')
        self.assertEqual(egresado.tiempo_estudio, '5 años')
        self.assertEqual(egresado.sexo, 'F')
        self.assertEqual(egresado.nivel_academico, Egresado.NIVEL_ACADEMICO_PREGRADO)
        self.assertEqual(egresado.trayectorias.count(), 1)

    def test_mapear_nivel_prioriza_nombre_maestria_sobre_id_niv_1(self) -> None:
        from maestro.egresado_sqlserver import _mapear_nivel_desde_sql
        from maestro.models import ProgramaAcademico

        nivel, tipo, programa = _mapear_nivel_desde_sql(
            '1',
            'MAESTRÍA EN INGENIERÍA DE SISTEMAS',
            'ESCUELA DE POSGRADO',
        )
        self.assertEqual(nivel, Egresado.NIVEL_ACADEMICO_POSGRADO)
        self.assertEqual(tipo, ProgramaAcademico.TIPO_MAESTRIA)
        self.assertEqual(programa, 'MAESTRÍA EN INGENIERÍA DE SISTEMAS')

    def test_crear_egresado_guarda_pregrado_y_posgrado(self) -> None:
        from maestro.egresado_sqlserver import crear_egresado_desde_sql
        from maestro.models import ProgramaAcademico

        persona = {
            'DNI': '90000099',
            'Paterno': 'RAMOS',
            'Materno': 'DIAZ',
            'Nombres': 'ANA',
            'Id_Sexo': 2,
            'E_Mail': 'ana@test.com',
            'EMail_UNHV': '',
            'Telefono': '',
            'Fech_Nac': None,
        }
        trayectorias = [
            {
                'Codigo_Alumno': '2010001',
                'Id_Alumno': '2010001',
                'Id_Sit_Alum': '2',
                'Desc_Sit_Alum': 'EGRESADO',
                'Duracion': '5',
                'Anio_Ingre': 2010,
                'Anio_Egre': 2015,
                'Desc_Facu': 'INGENIERÍA',
                'Desc_EAP': 'INGENIERÍA DE SISTEMAS',
                'Id_Niv_Acad': '1',
                'Email_Alumno': '',
            },
            {
                'Codigo_Alumno': '2023001',
                'Id_Alumno': '2023001',
                'Id_Sit_Alum': '3',
                'Desc_Sit_Alum': 'EGRESADO POS',
                'Duracion': '2',
                'Anio_Ingre': 2023,
                'Anio_Egre': 2025,
                'Desc_Facu': 'ESCUELA DE POSGRADO',
                'Desc_EAP': 'MAESTRÍA EN INGENIERÍA DE SISTEMAS',
                'Id_Niv_Acad': '3',
                'Email_Alumno': '',
            },
        ]
        egresado = crear_egresado_desde_sql(persona, trayectorias)
        self.assertEqual(egresado.trayectorias.count(), 2)
        niveles = set(egresado.trayectorias.values_list('nivel_academico', flat=True))
        self.assertEqual(
            niveles,
            {Egresado.NIVEL_ACADEMICO_PREGRADO, Egresado.NIVEL_ACADEMICO_POSGRADO},
        )
        pos = egresado.trayectorias.get(nivel_academico=Egresado.NIVEL_ACADEMICO_POSGRADO)
        self.assertEqual(pos.tipo_posgrado, ProgramaAcademico.TIPO_MAESTRIA)

        encuesta_pre = Encuesta.objects.create(
            titulo='Pre sistemas',
            estado=Encuesta.ESTADO_PUBLICADA,
            nivel=Encuesta.NIVEL_PREGRADO,
            alcance=Encuesta.ALCANCE_TODOS,
            carreras_pregrado=['INGENIERÍA DE SISTEMAS'],
        )
        encuesta_pos = Encuesta.objects.create(
            titulo='Mae sistemas',
            estado=Encuesta.ESTADO_PUBLICADA,
            nivel=Encuesta.NIVEL_POSGRADO,
            tipo_posgrado=ProgramaAcademico.TIPO_MAESTRIA,
            programas_posgrado=['MAESTRÍA EN INGENIERÍA DE SISTEMAS'],
            alcance=Encuesta.ALCANCE_TODOS,
        )
        self.assertTrue(encuesta_pre.visible_para_egresado(egresado))
        self.assertTrue(encuesta_pos.visible_para_egresado(egresado))

    def test_actualizar_datos_academicos_sincroniza_sexo(self) -> None:
        from maestro.egresado_sqlserver import actualizar_datos_academicos_egresado

        egresado = Egresado.objects.create(
            dni='90000003',
            apellido_paterno='GOMEZ',
            codigo='99000003',
        )
        actualizados = actualizar_datos_academicos_egresado(
            egresado,
            {
                'Codigo_Alumno': '99000003',
                'Id_Sit_Alum': '2',
                'Desc_Sit_Alum': 'EGRESADO',
                'Id_Sexo': 1,
            },
        )
        egresado.refresh_from_db()
        self.assertIn('sexo', actualizados)
        self.assertEqual(egresado.sexo, 'M')


class EgresadoEncuestasTests(TestCase):
    def setUp(self) -> None:
        self.egresado_sistemas = Egresado.objects.create(
            dni='22222222',
            apellido_paterno='Garcia',
            escuela='INGENIERÍA DE SISTEMAS',
        )
        self.egresado_otra = Egresado.objects.create(
            dni='33333333',
            apellido_paterno='Ruiz',
            escuela='CIENCIAS ADMINISTRATIVAS',
        )
        self.encuesta_todos = Encuesta.objects.create(
            titulo='Para todos',
            estado=Encuesta.ESTADO_PUBLICADA,
            alcance=Encuesta.ALCANCE_TODOS,
        )
        self.encuesta_escuela = Encuesta.objects.create(
            titulo='Solo Sistemas',
            estado=Encuesta.ESTADO_PUBLICADA,
            alcance=Encuesta.ALCANCE_ESCUELA,
            escuela='INGENIERÍA DE SISTEMAS',
        )
        self.pregunta_unica = Pregunta.objects.create(
            encuesta=self.encuesta_todos,
            orden=1,
            titulo='¿Situación laboral?',
            tipo=Pregunta.TIPO_SELECCION_UNICA,
        )
        self.opcion_a = OpcionPregunta.objects.create(
            pregunta=self.pregunta_unica,
            texto='Empleado',
            orden=1,
        )
        self.opcion_b = OpcionPregunta.objects.create(
            pregunta=self.pregunta_unica,
            texto='Desempleado',
            orden=2,
        )

    def _login_egresado(self, egresado: Egresado) -> None:
        session = self.client.session
        session['egresado_id'] = egresado.pk
        session.save()

    def test_lista_filtra_por_escuela(self) -> None:
        self._login_egresado(self.egresado_sistemas)
        response = self.client.get(reverse('maestro:egresado_encuestas_lista'))
        self.assertEqual(response.status_code, 200)
        titulos = [e.titulo for e in response.context['encuestas']]
        self.assertIn('Para todos', titulos)
        self.assertIn('Solo Sistemas', titulos)

        self._login_egresado(self.egresado_otra)
        response = self.client.get(reverse('maestro:egresado_encuestas_lista'))
        titulos = [e.titulo for e in response.context['encuestas']]
        self.assertIn('Para todos', titulos)
        self.assertNotIn('Solo Sistemas', titulos)

    def test_responder_seleccion_unica_y_ver_completada(self) -> None:
        self._login_egresado(self.egresado_sistemas)
        url = reverse('maestro:egresado_encuesta_responder', args=[self.encuesta_todos.pk])
        response = self.client.post(
            url,
            {f'pregunta_{self.pregunta_unica.pk}': str(self.opcion_a.pk)},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            RespuestaEncuesta.objects.filter(
                encuesta=self.encuesta_todos,
                egresado=self.egresado_sistemas,
            ).exists()
        )
        rp = RespuestaPregunta.objects.get(
            respuesta_encuesta__encuesta=self.encuesta_todos,
            pregunta=self.pregunta_unica,
        )
        self.assertEqual(rp.opcion_id, self.opcion_a.pk)

        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['solo_lectura'])
        self.assertContains(response, 'Completada')
        self.assertContains(response, 'Empleado')

    def test_segundo_envio_no_permitido(self) -> None:
        self._login_egresado(self.egresado_sistemas)
        url = reverse('maestro:egresado_encuesta_responder', args=[self.encuesta_todos.pk])
        self.client.post(
            url,
            {f'pregunta_{self.pregunta_unica.pk}': str(self.opcion_a.pk)},
        )
        count_antes = RespuestaEncuesta.objects.filter(
            encuesta=self.encuesta_todos,
            egresado=self.egresado_sistemas,
        ).count()
        self.client.post(
            url,
            {f'pregunta_{self.pregunta_unica.pk}': str(self.opcion_b.pk)},
        )
        count_despues = RespuestaEncuesta.objects.filter(
            encuesta=self.encuesta_todos,
            egresado=self.egresado_sistemas,
        ).count()
        self.assertEqual(count_antes, count_despues)
        rp = RespuestaPregunta.objects.get(
            respuesta_encuesta__encuesta=self.encuesta_todos,
            pregunta=self.pregunta_unica,
        )
        self.assertEqual(rp.opcion_id, self.opcion_a.pk)

    def test_matriz_persiste_respuestas(self) -> None:
        encuesta = Encuesta.objects.create(
            titulo='Matriz',
            estado=Encuesta.ESTADO_PUBLICADA,
            alcance=Encuesta.ALCANCE_TODOS,
        )
        pregunta = Pregunta.objects.create(
            encuesta=encuesta,
            orden=1,
            titulo='Califique',
            tipo=Pregunta.TIPO_MATRIZ_SELECCION,
        )
        col1 = OpcionPregunta.objects.create(pregunta=pregunta, texto='Bueno', orden=1)
        col2 = OpcionPregunta.objects.create(pregunta=pregunta, texto='Malo', orden=2)
        fila = FilaMatrizPregunta.objects.create(pregunta=pregunta, texto='Servicio', orden=1)
        self._login_egresado(self.egresado_sistemas)
        url = reverse('maestro:egresado_encuesta_responder', args=[encuesta.pk])
        self.client.post(url, {f'matriz_{fila.pk}': str(col1.pk)})
        rm = RespuestaMatriz.objects.get(
            respuesta_encuesta__encuesta=encuesta,
            fila=fila,
        )
        self.assertEqual(rm.opcion_id, col1.pk)

    def test_pregunta_por_escuela_solo_visible_para_egresado_coincidente(self) -> None:
        pregunta_sistemas = Pregunta.objects.create(
            encuesta=self.encuesta_todos,
            orden=2,
            titulo='¿Cómo califica su escuela?',
            tipo=Pregunta.TIPO_TEXTO_LARGO,
            alcance=Encuesta.ALCANCE_ESCUELA,
            escuela='INGENIERÍA DE SISTEMAS',
        )
        pregunta_admin = Pregunta.objects.create(
            encuesta=self.encuesta_todos,
            orden=3,
            titulo='¿Cómo califica administración?',
            tipo=Pregunta.TIPO_TEXTO_LARGO,
            alcance=Encuesta.ALCANCE_ESCUELA,
            escuela='CIENCIAS ADMINISTRATIVAS',
        )

        self._login_egresado(self.egresado_sistemas)
        url = reverse('maestro:egresado_encuesta_responder', args=[self.encuesta_todos.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        titulos = [item['pregunta'].titulo for item in response.context['preguntas_items']]
        self.assertIn(self.pregunta_unica.titulo, titulos)
        self.assertIn(pregunta_sistemas.titulo, titulos)
        self.assertNotIn(pregunta_admin.titulo, titulos)

        self._login_egresado(self.egresado_otra)
        response = self.client.get(url)
        titulos = [item['pregunta'].titulo for item in response.context['preguntas_items']]
        self.assertIn(self.pregunta_unica.titulo, titulos)
        self.assertNotIn(pregunta_sistemas.titulo, titulos)
        self.assertIn(pregunta_admin.titulo, titulos)

    def test_envio_con_regla_visibilidad_exige_pregunta_visible(self) -> None:
        pregunta_disparadora = Pregunta.objects.create(
            encuesta=self.encuesta_todos,
            orden=1,
            titulo='¿Trabaja actualmente?',
            tipo=Pregunta.TIPO_SELECCION_UNICA,
        )
        op_si = OpcionPregunta.objects.create(
            pregunta=pregunta_disparadora, texto='Sí', orden=1,
        )
        op_no = OpcionPregunta.objects.create(
            pregunta=pregunta_disparadora, texto='No', orden=2,
        )
        pregunta_detalle = Pregunta.objects.create(
            encuesta=self.encuesta_todos,
            orden=2,
            titulo='Describa su empleo',
            tipo=Pregunta.TIPO_TEXTO_LARGO,
            obligatoria=True,
        )
        self.pregunta_unica.delete()
        regla = ReglaVisibilidadPregunta.objects.create(
            encuesta=self.encuesta_todos,
            pregunta_disparadora=pregunta_disparadora,
            opcion=op_si,
        )
        regla.preguntas_visibles.add(pregunta_detalle)

        self._login_egresado(self.egresado_sistemas)
        url = reverse('maestro:egresado_encuesta_responder', args=[self.encuesta_todos.pk])

        response = self.client.post(
            url,
            {f'pregunta_{pregunta_disparadora.pk}': str(op_no.pk)},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(
            RespuestaPregunta.objects.filter(pregunta=pregunta_detalle).exists()
        )

        response = self.client.post(
            url,
            {f'pregunta_{pregunta_disparadora.pk}': str(op_si.pk)},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            RespuestaPregunta.objects.filter(pregunta=pregunta_detalle).exists()
        )

        RespuestaEncuesta.objects.all().delete()

        response = self.client.post(
            url,
            {
                f'pregunta_{pregunta_disparadora.pk}': str(op_si.pk),
                f'pregunta_{pregunta_detalle.pk}': 'Trabajo en una empresa local',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            RespuestaPregunta.objects.filter(pregunta=pregunta_detalle).exists()
        )

        reglas = reglas_para_encuesta(self.encuesta_todos)
        ocultas = evaluar_preguntas_ocultas(
            reglas,
            {f'pregunta_{pregunta_disparadora.pk}': str(op_no.pk)},
        )
        self.assertIn(pregunta_detalle.pk, ocultas)
        ocultas_si = evaluar_preguntas_ocultas(
            reglas,
            {f'pregunta_{pregunta_disparadora.pk}': str(op_si.pk)},
        )
        self.assertNotIn(pregunta_detalle.pk, ocultas_si)


class EncuestaAudienciaVisibilidadTests(TestCase):
    def setUp(self) -> None:
        self.gestor = get_user_model().objects.create_user(
            username='gestor_audiencia',
            password='Gestor123!',
        )
        self.eg_pregrado_sistemas = Egresado.objects.create(
            dni='81111111',
            apellido_paterno='Soto',
            escuela='INGENIERÍA DE SISTEMAS',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
        )
        self.eg_pregrado_civil = Egresado.objects.create(
            dni='82222222',
            apellido_paterno='Vega',
            escuela='INGENIERÍA CIVIL',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
        )
        self.programa_maestria = PROGRAMAS_POSGRADO[TIPO_MAESTRIA][0][1]
        self.eg_posgrado = Egresado.objects.create(
            dni='83333333',
            apellido_paterno='Nunez',
            nivel_academico=Egresado.NIVEL_ACADEMICO_POSGRADO,
            tipo_posgrado=TIPO_MAESTRIA,
            programa_posgrado=self.programa_maestria,
        )

    def test_visible_pregrado_por_carreras(self) -> None:
        encuesta = Encuesta.objects.create(
            titulo='Solo sistemas y civil',
            estado=Encuesta.ESTADO_PUBLICADA,
            nivel=Encuesta.NIVEL_PREGRADO,
            alcance=Encuesta.ALCANCE_TODOS,
            carreras_pregrado=['INGENIERÍA DE SISTEMAS', 'INGENIERÍA CIVIL'],
        )
        self.assertTrue(encuesta.visible_para_egresado(self.eg_pregrado_sistemas))
        self.assertTrue(encuesta.visible_para_egresado(self.eg_pregrado_civil))
        self.assertFalse(encuesta.visible_para_egresado(self.eg_posgrado))

        encuesta.carreras_pregrado = ['INGENIERÍA DE SISTEMAS']
        encuesta.save(update_fields=['carreras_pregrado'])
        self.assertTrue(encuesta.visible_para_egresado(self.eg_pregrado_sistemas))
        self.assertFalse(encuesta.visible_para_egresado(self.eg_pregrado_civil))

    def test_visible_posgrado_por_programa(self) -> None:
        encuesta = Encuesta.objects.create(
            titulo='Maestria admin',
            estado=Encuesta.ESTADO_PUBLICADA,
            nivel=Encuesta.NIVEL_POSGRADO,
            tipo_posgrado=TIPO_MAESTRIA,
            programas_posgrado=[self.programa_maestria],
            alcance=Encuesta.ALCANCE_TODOS,
        )
        self.assertTrue(encuesta.visible_para_egresado(self.eg_posgrado))
        self.assertFalse(encuesta.visible_para_egresado(self.eg_pregrado_sistemas))

    def test_visible_posgrado_con_trayectoria_mal_clasificada(self) -> None:
        """Maestría guardada como pregrado con el nombre solo en escuela."""
        egresado = Egresado.objects.create(
            dni='70776858',
            apellido_paterno='De la Cruz',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
            escuela=self.programa_maestria,
            facultad='ESCUELA DE POSGRADO',
        )
        from .models import EgresadoTrayectoria

        EgresadoTrayectoria.objects.create(
            egresado=egresado,
            escuela=self.programa_maestria,
            facultad='ESCUELA DE POSGRADO',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
            codigo='2013003380',
        )
        encuesta = Encuesta.objects.create(
            titulo='Maestrias sistemas',
            estado=Encuesta.ESTADO_PUBLICADA,
            nivel=Encuesta.NIVEL_POSGRADO,
            tipo_posgrado=TIPO_MAESTRIA,
            programas_posgrado=[self.programa_maestria, 'MAESTRÍA EN PSICOLOGÍA'],
            alcance=Encuesta.ALCANCE_TODOS,
        )
        self.assertTrue(encuesta.visible_para_egresado(egresado))

        from .egresado_trayectorias import reparar_clasificacion_trayectorias

        self.assertTrue(reparar_clasificacion_trayectorias(egresado))
        egresado.refresh_from_db()
        t = egresado.trayectorias.get()
        self.assertEqual(t.nivel_academico, Egresado.NIVEL_ACADEMICO_POSGRADO)
        self.assertEqual(t.tipo_posgrado, TIPO_MAESTRIA)
        self.assertEqual(t.programa_posgrado, self.programa_maestria)
        self.assertTrue(encuesta.visible_para_egresado(egresado))

    def test_audiencia_y_alcance_publicacion_and(self) -> None:
        encuesta = Encuesta.objects.create(
            titulo='Sistemas con restriccion publicacion',
            estado=Encuesta.ESTADO_PUBLICADA,
            nivel=Encuesta.NIVEL_PREGRADO,
            carreras_pregrado=['INGENIERÍA DE SISTEMAS', 'INGENIERÍA CIVIL'],
            alcance=Encuesta.ALCANCE_ESCUELA,
            escuela='CIENCIAS ADMINISTRATIVAS',
        )
        self.assertFalse(encuesta.visible_para_egresado(self.eg_pregrado_sistemas))

        encuesta.escuela = 'INGENIERÍA DE SISTEMAS'
        encuesta.save(update_fields=['escuela'])
        self.assertTrue(encuesta.visible_para_egresado(self.eg_pregrado_sistemas))

    def test_publicar_posgrado_fuerza_alcance_todos(self) -> None:
        encuesta = Encuesta.objects.create(
            titulo='Posgrado publicar',
            creado_por=self.gestor,
            nivel=Encuesta.NIVEL_POSGRADO,
            tipo_posgrado=TIPO_MAESTRIA,
            programas_posgrado=[self.programa_maestria],
        )
        Pregunta.objects.create(
            encuesta=encuesta,
            orden=1,
            titulo='Comentario',
            tipo=Pregunta.TIPO_TEXTO_LARGO,
        )
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_encuesta_publicar', args=[encuesta.pk]),
            {
                'alcance': Encuesta.ALCANCE_ESCUELA,
                'escuela': 'INGENIERÍA DE SISTEMAS',
            },
        )
        self.assertEqual(response.status_code, 302)
        encuesta.refresh_from_db()
        self.assertEqual(encuesta.estado, Encuesta.ESTADO_PUBLICADA)
        self.assertEqual(encuesta.alcance, Encuesta.ALCANCE_TODOS)
        self.assertEqual(encuesta.escuela, '')

    def test_nivel_solo_pregrado_y_posgrado(self) -> None:
        valores = {valor for valor, _ in Encuesta.NIVEL_CHOICES}
        self.assertEqual(valores, {Encuesta.NIVEL_PREGRADO, Encuesta.NIVEL_POSGRADO})


class LoginEgresadoSQLServerTests(TestCase):
    def setUp(self) -> None:
        self.gestor = get_user_model().objects.create_user(
            username='gestor_login',
            password='Gestor123!',
        )
        self.admin = get_user_model().objects.create_user(
            username='admin_login',
            password='Admin123!',
            es_administrador=True,
        )
        self.egresado_local = Egresado.objects.create(
            dni='12345678',
            apellido_paterno='PEREZ',
        )
        ConfiguracionLoginEgresado.get_solo()

    def test_login_dni_existente_local(self) -> None:
        response = self.client.post(
            reverse('maestro:egresado_ingreso_dni'),
            {'dni': '12345678'},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('maestro:egresado_activar_cuenta'))
        self.assertEqual(self.client.session.get('egresado_ingreso_dni'), '12345678')

    @patch('maestro.views.resolver_o_crear_egresado_por_dni')
    def test_login_dni_crea_desde_sql(self, mock_resolver) -> None:
        nuevo = Egresado.objects.create(dni='87654321', apellido_paterno='GARCIA')
        mock_resolver.return_value = ResultadoResolucionEgresado(nuevo, creado=True)

        response = self.client.post(
            reverse('maestro:egresado_ingreso_dni'),
            {'dni': '87654321'},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('maestro:egresado_activar_cuenta'))
        self.assertEqual(self.client.session.get('egresado_ingreso_dni'), '87654321')
        mock_resolver.assert_called_once_with('87654321')

    @patch('maestro.views.resolver_o_crear_egresado_por_dni')
    def test_login_dni_sql_no_encontrado(self, mock_resolver) -> None:
        mock_resolver.return_value = ResultadoResolucionEgresado(
            None,
            error='No hay un egresado registrado con ese DNI.',
        )
        response = self.client.post(
            reverse('maestro:egresado_ingreso_dni'),
            {'dni': '99999999'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('egresado_ingreso_dni', self.client.session)
        self.assertFalse(Egresado.objects.filter(dni='99999999').exists())

    @patch('maestro.views.resolver_o_crear_egresado_por_dni')
    def test_login_dni_sql_no_disponible(self, mock_resolver) -> None:
        mock_resolver.return_value = ResultadoResolucionEgresado(
            None,
            sql_disponible=False,
            error='No se pudo validar en este momento. Intente más tarde.',
        )
        response = self.client.post(
            reverse('maestro:egresado_ingreso_dni'),
            {'dni': '11111111'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No se pudo validar en este momento')

    def test_config_login_solo_administrador(self) -> None:
        url = reverse('maestro:gestor_config_login_egresado')
        self.client.force_login(self.gestor)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

        self.client.force_login(self.admin)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    @patch('maestro.views.listar_situaciones_alumno')
    def test_config_login_guarda_situaciones(self, mock_catalogo) -> None:
        mock_catalogo.return_value = [('2', 'Egresado'), ('3', 'Titulado')]
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('maestro:gestor_config_login_egresado'),
            {
                'situaciones_alumno_permitidas': ['2', '3'],
                'anio_egreso_desde': '2018',
            },
        )
        self.assertEqual(response.status_code, 302)
        config = ConfiguracionLoginEgresado.get_solo()
        self.assertEqual(config.situaciones_alumno_permitidas, [2, 3])
        self.assertEqual(config.anio_egreso_desde, 2018)
        self.assertEqual(config.actualizado_por, self.admin)


class EgresadoPasswordLoginTests(TestCase):
    def setUp(self) -> None:
        self.gestor = get_user_model().objects.create_user(
            username='gestor_pwd',
            password='Gestor123!',
        )
        self.admin = get_user_model().objects.create_user(
            username='admin_pwd',
            password='Admin123!',
            es_administrador=True,
        )
        self.egresado = Egresado.objects.create(
            dni='12345678',
            apellido_paterno='PEREZ',
        )
        self.password_plana = 'Egresado123!'

    def _post_dni(self, dni: str = '12345678'):
        return self.client.post(
            reverse('maestro:egresado_ingreso_dni'),
            {'dni': dni},
        )

    def test_dni_sin_password_redirige_a_activar(self) -> None:
        response = self._post_dni()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('maestro:egresado_activar_cuenta'))

    def test_activacion_correcta_crea_password_y_sesion(self) -> None:
        self._post_dni()
        apellido = self.client.post(
            reverse('maestro:egresado_activar_cuenta'),
            {'apellido_paterno': 'PEREZ'},
        )
        self.assertEqual(apellido.status_code, 200)
        self.assertContains(apellido, 'Crear contraseña')
        self.assertContains(apellido, reverse('maestro:egresado_activar_password'))

        response = self.client.post(
            reverse('maestro:egresado_activar_password'),
            {
                'password1': self.password_plana,
                'password2': self.password_plana,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('maestro:egresado_panel'))
        self.assertEqual(self.client.session.get('egresado_id'), self.egresado.pk)
        self.egresado.refresh_from_db()
        self.assertTrue(self.egresado.tiene_password_configurada)
        self.assertTrue(check_password(self.password_plana, self.egresado.password))

    def test_activacion_apellido_incorrecto_no_guarda_password(self) -> None:
        self._post_dni()
        response = self.client.post(
            reverse('maestro:egresado_activar_cuenta'),
            {'apellido_paterno': 'LOPEZ'},
        )
        self.assertEqual(response.status_code, 200)
        self.egresado.refresh_from_db()
        self.assertFalse(self.egresado.tiene_password_configurada)
        self.assertNotIn('egresado_id', self.client.session)

    def test_activacion_password_get_redirige_a_apellido(self) -> None:
        self._post_dni()
        response = self.client.get(reverse('maestro:egresado_activar_password'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('maestro:egresado_activar_cuenta'))

    def test_reingreso_dni_sin_password_siempre_pide_apellido(self) -> None:
        self._post_dni()
        self.client.post(
            reverse('maestro:egresado_activar_cuenta'),
            {'apellido_paterno': 'PEREZ'},
        )
        response = self._post_dni()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('maestro:egresado_activar_cuenta'))
        pantalla = self.client.get(reverse('maestro:egresado_activar_cuenta'))
        self.assertEqual(pantalla.status_code, 200)
        self.assertContains(pantalla, 'Verificar apellido')

    def test_dni_con_password_redirige_a_ingreso_password(self) -> None:
        self.egresado.set_password(self.password_plana)
        response = self._post_dni()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('maestro:egresado_ingreso_password'))

    def test_login_password_correcto_e_incorrecto(self) -> None:
        self.egresado.set_password(self.password_plana)
        self._post_dni()

        ok = self.client.post(
            reverse('maestro:egresado_ingreso_password'),
            {'password': self.password_plana},
        )
        self.assertEqual(ok.status_code, 302)
        self.assertEqual(ok.url, reverse('maestro:egresado_panel'))
        self.assertEqual(self.client.session.get('egresado_id'), self.egresado.pk)

        self.client.session.flush()
        self._post_dni()
        bad = self.client.post(
            reverse('maestro:egresado_ingreso_password'),
            {'password': 'incorrecta'},
        )
        self.assertEqual(bad.status_code, 200)
        self.assertNotIn('egresado_id', self.client.session)

    def test_egresado_existente_sin_password_debe_activar(self) -> None:
        self.assertFalse(self.egresado.tiene_password_configurada)
        self._post_dni()
        response = self.client.get(reverse('maestro:egresado_ingreso_password'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('maestro:egresado_activar_cuenta'))

    def test_admin_puede_restablecer_password(self) -> None:
        self.client.force_login(self.admin)
        nueva = 'NuevaClave123!'
        response = self.client.post(
            reverse('maestro:gestor_egresado_reset_password', args=[self.egresado.pk]),
            {'password1': nueva, 'password2': nueva},
        )
        self.assertEqual(response.status_code, 302)
        self.egresado.refresh_from_db()
        self.assertTrue(check_password(nueva, self.egresado.password))

    def test_egresado_puede_cambiar_password_desde_perfil(self) -> None:
        self.egresado.set_password(self.password_plana)
        session = self.client.session
        session['egresado_id'] = self.egresado.pk
        session.save()

        perfil = self.client.get(reverse('maestro:egresado_perfil'))
        self.assertEqual(perfil.status_code, 200)
        self.assertContains(perfil, reverse('maestro:egresado_cambiar_password'))

        nueva = 'OtraClave456!'
        mala = self.client.post(
            reverse('maestro:egresado_cambiar_password'),
            {
                'password_actual': 'incorrecta',
                'password1': nueva,
                'password2': nueva,
            },
        )
        self.assertEqual(mala.status_code, 200)
        self.egresado.refresh_from_db()
        self.assertTrue(self.egresado.check_password(self.password_plana))

        ok = self.client.post(
            reverse('maestro:egresado_cambiar_password'),
            {
                'password_actual': self.password_plana,
                'password1': nueva,
                'password2': nueva,
            },
        )
        self.assertEqual(ok.status_code, 302)
        self.assertEqual(ok.url, reverse('maestro:egresado_perfil'))
        self.egresado.refresh_from_db()
        self.assertTrue(self.egresado.check_password(nueva))

    def test_restablecer_password_solo_administrador(self) -> None:
        url = reverse('maestro:gestor_egresado_reset_password', args=[self.egresado.pk])
        self.client.force_login(self.gestor)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

        self.client.force_login(self.admin)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_listado_usuarios_solo_administrador(self) -> None:
        url = reverse('maestro:gestor_egresados_usuarios')
        self.client.force_login(self.gestor)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

        self.client.force_login(self.admin)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'PEREZ')

        response_filtrado = self.client.get(url, {'dni': '12345678'})
        self.assertEqual(response_filtrado.status_code, 200)
        self.assertContains(response_filtrado, 'PEREZ')

    def test_listado_usuarios_paginado_y_busqueda_por_codigo(self) -> None:
        for i in range(25):
            Egresado.objects.create(
                dni=f'700000{i:02d}',
                apellido_paterno=f'APELLIDO{i}',
                codigo=f'COD{i}',
            )
        Egresado.objects.filter(dni='12345678').update(codigo='COD-TEST-123')
        Egresado.objects.create(
            dni='90000001',
            apellido_paterno='PRUEBAUNO',
            codigo='99000001',
        )

        url = reverse('maestro:gestor_egresados_usuarios')
        self.client.force_login(self.admin)

        primera = self.client.get(url)
        self.assertEqual(primera.status_code, 200)
        self.assertEqual(len(primera.context['page_obj']), 20)
        self.assertContains(primera, 'Página 1 de')

        segunda = self.client.get(url, {'page': 2})
        self.assertEqual(segunda.status_code, 200)
        self.assertGreater(len(segunda.context['page_obj']), 0)

        por_codigo = self.client.get(url, {'codigo': '99000001'})
        self.assertEqual(por_codigo.status_code, 200)
        self.assertEqual(por_codigo.context['page_obj'].paginator.count, 1)
        self.assertContains(por_codigo, '99000001')
        self.assertContains(por_codigo, 'PRUEBAUNO')

        por_dni_prueba = self.client.get(url, {'dni': '90000001'})
        self.assertEqual(por_dni_prueba.status_code, 200)
        self.assertEqual(por_dni_prueba.context['page_obj'].paginator.count, 1)
        self.assertContains(por_dni_prueba, 'PRUEBAUNO')

    def test_admin_puede_crear_egresado_sin_sql(self) -> None:
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('maestro:gestor_egresado_crear'),
            {
                'dni': '87654321',
                'apellido_paterno': 'GARCIA',
                'apellido_materno': 'LOPEZ',
                'nombres': 'Maria',
                'escuela': 'INGENIERÍA DE SISTEMAS',
                'nivel_academico': Egresado.NIVEL_ACADEMICO_PREGRADO,
                'password1': 'Clave1234',
                'password2': 'Clave1234',
            },
        )
        self.assertEqual(response.status_code, 302)
        egresado = Egresado.objects.get(dni='87654321')
        self.assertEqual(egresado.apellido_paterno, 'GARCIA')
        self.assertTrue(egresado.tiene_password_configurada)
        self.assertTrue(egresado.check_password('Clave1234'))

    def test_admin_puede_editar_egresado_y_trayectoria(self) -> None:
        egresado = Egresado.objects.create(
            dni='55555555',
            apellido_paterno='RAMOS',
            nombres='Luis',
            escuela='INGENIERÍA CIVIL',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
        )
        from .models import EgresadoTrayectoria

        EgresadoTrayectoria.objects.create(
            egresado=egresado,
            escuela='INGENIERÍA CIVIL',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
            codigo='111',
        )
        self.client.force_login(self.admin)
        url = reverse('maestro:gestor_egresado_editar', args=[egresado.pk])
        get_resp = self.client.get(url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, 'Trayectorias académicas')

        formset = get_resp.context['formset']
        total = formset.total_form_count()
        data = {
            'dni': '55555555',
            'apellido_paterno': 'RAMOS',
            'apellido_materno': 'DIAZ',
            'nombres': 'Luis Angel',
            'fecha_nacimiento': '',
            'sexo': '',
            'correo': 'ramos@example.com',
            'celular': '999000111',
            'direccion': 'Av. Test 1',
            'codigo': '2013001',
            'id_sit_alum': '2',
            'situacion_academica': 'EGRESADO',
            'tiempo_estudio': '',
            'anio_ingreso': '2013',
            'anio_egreso': '2018',
            'facultad': 'ESCUELA DE POSGRADO',
            'escuela': 'MAESTRÍA EN INGENIERÍA DE SISTEMAS',
            'nivel_academico': Egresado.NIVEL_ACADEMICO_POSGRADO,
            'tipo_posgrado': 'maestria',
            'programa_posgrado': 'MAESTRÍA EN INGENIERÍA DE SISTEMAS',
            'departamento_nacimiento': 'Huánuco',
            'provincia_nacimiento': '',
            'distrito_nacimiento': '',
            'trayectorias-TOTAL_FORMS': str(total),
            'trayectorias-INITIAL_FORMS': str(formset.initial_form_count()),
            'trayectorias-MIN_NUM_FORMS': '0',
            'trayectorias-MAX_NUM_FORMS': '1000',
        }
        # Primera trayectoria existente → convertir a maestría
        t0 = formset.forms[0]
        data[f'{t0.prefix}-id'] = str(t0.instance.pk)
        data[f'{t0.prefix}-codigo'] = '2013001'
        data[f'{t0.prefix}-id_alumno'] = ''
        data[f'{t0.prefix}-id_sit_alum'] = '2'
        data[f'{t0.prefix}-situacion_academica'] = 'EGRESADO'
        data[f'{t0.prefix}-anio_ingreso'] = '2018'
        data[f'{t0.prefix}-anio_egreso'] = '2020'
        data[f'{t0.prefix}-tiempo_estudio'] = ''
        data[f'{t0.prefix}-facultad'] = 'ESCUELA DE POSGRADO'
        data[f'{t0.prefix}-escuela'] = 'MAESTRÍA EN INGENIERÍA DE SISTEMAS'
        data[f'{t0.prefix}-id_niv_acad'] = '3'
        data[f'{t0.prefix}-nivel_academico'] = Egresado.NIVEL_ACADEMICO_POSGRADO
        data[f'{t0.prefix}-tipo_posgrado'] = 'maestria'
        data[f'{t0.prefix}-programa_posgrado'] = 'MAESTRÍA EN INGENIERÍA DE SISTEMAS'
        # Extra vacía
        if total > 1:
            t1 = formset.forms[1]
            for name in t1.fields:
                data.setdefault(f'{t1.prefix}-{name}', '')

        post = self.client.post(url, data)
        self.assertEqual(post.status_code, 302)
        egresado.refresh_from_db()
        self.assertEqual(egresado.nivel_academico, Egresado.NIVEL_ACADEMICO_POSGRADO)
        self.assertEqual(egresado.correo, 'ramos@example.com')
        t = egresado.trayectorias.get()
        self.assertEqual(t.nivel_academico, Egresado.NIVEL_ACADEMICO_POSGRADO)
        self.assertEqual(t.tipo_posgrado, 'maestria')

        self.client.force_login(self.gestor)
        self.assertEqual(self.client.get(url).status_code, 200)

        escuela = get_user_model().objects.create_user(
            username='escuela_edit_block',
            password='Escuela123!',
            es_usuario_escuela=True,
        )
        self.client.force_login(escuela)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_export_usuarios_egresados_excel(self) -> None:
        from .models import EgresadoTrayectoria

        self.egresado.correo = 'perez@example.com'
        self.egresado.celular = '999111222'
        self.egresado.direccion = 'Jr. Lima 100'
        self.egresado.escuela = 'INGENIERÍA DE SISTEMAS'
        self.egresado.save()
        EgresadoTrayectoria.objects.create(
            egresado=self.egresado,
            escuela='INGENIERÍA DE SISTEMAS',
            facultad='Ingeniería',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
            codigo='20201234',
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse('maestro:gestor_egresados_usuarios_excel'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            response['Content-Type'],
        )
        wb = load_workbook(io.BytesIO(response.content))
        self.assertIn('Egresados', wb.sheetnames)
        self.assertIn('Trayectorias', wb.sheetnames)
        ws = wb['Egresados']
        headers = [cell.value for cell in ws[1]]
        self.assertIn('DNI', headers)
        self.assertIn('Correo', headers)
        self.assertIn('Dirección', headers)
        filas = list(ws.iter_rows(min_row=2, values_only=True))
        self.assertTrue(any(row[0] == '12345678' for row in filas))
        tray = list(wb['Trayectorias'].iter_rows(min_row=2, values_only=True))
        self.assertTrue(any(row[0] == '12345678' and 'SISTEMAS' in str(row[11]) for row in tray))

        self.client.force_login(self.gestor)
        self.assertEqual(
            self.client.get(reverse('maestro:gestor_egresados_usuarios_excel')).status_code,
            404,
        )


class IndicadoresCoberturaTests(TestCase):
    def setUp(self) -> None:
        self.admin = get_user_model().objects.create_user(
            username='admin_ind',
            password='Admin123!',
            es_administrador=True,
        )
        config = ConfiguracionLoginEgresado.get_solo()
        config.anio_egreso_desde = 2018
        config.situaciones_alumno_permitidas = [14]
        config.save()

    def _alumno_row(
        self,
        codigo,
        id_gen,
        cod_fac,
        cod_eap,
        anio,
        id_niv,
        eap,
        fac,
        id_alumno=None,
        condicion='EGRESADO',
        duracion='5 años',
        prom=14.5,
        cred=200,
        sem_egre=1,
    ):
        return (
            codigo,
            id_gen,
            cod_fac,
            cod_eap,
            anio,
            sem_egre,
            id_niv,
            eap,
            fac,
            id_alumno if id_alumno is not None else codigo,
            condicion,
            duracion,
            prom,
            cred,
        )

    def _persona_row(
        self,
        codigo,
        dni,
        paterno='P',
        materno='M',
        nombres='N',
        telefono='',
        email='',
        email_unhv='',
        fech_nac=None,
    ):
        return (codigo, dni, paterno, materno, nombres, telefono, email, email_unhv, fech_nac)

    def _grado_row(
        self,
        codigo,
        id_grado,
        fech_exp=None,
        escuela_corr='',
        especialidad='',
        denominacion='',
        desc_eap='',
    ):
        return (codigo, id_grado, fech_exp, escuela_corr, especialidad, denominacion, desc_eap)

    def _mock_cobertura(self, mock_fetch, alumnos, personas=None, grados=None):
        """Simula paso 1 (alumnos) + paso 2 (personas) + paso 3 (grados)."""
        personas = personas if personas is not None else []
        grados = grados if grados is not None else []
        mock_fetch.side_effect = [alumnos, personas, grados]

    @patch('maestro.indicadores_cobertura.fetch_all')
    def test_calcula_porcentajes_pregrado_posgrado(self, mock_fetch) -> None:
        from .indicadores_cobertura import calcular_indicadores_cobertura
        from .models import EgresadoTrayectoria

        self._mock_cobertura(
            mock_fetch,
            [
                self._alumno_row('C1', '1', '01', '21', 2020, '1', 'INGENIERÍA DE SISTEMAS', 'Ingeniería'),
                self._alumno_row('C2', '1', '01', '22', 2019, '1', 'AGRONOMÍA', 'Agraria'),
                self._alumno_row('C3', '3', '10', '05', 2021, '3', 'MAESTRÍA EN GESTIÓN', 'Posgrado'),
            ],
            [
                self._persona_row('C1', '11111111'),
                self._persona_row('C2', '22222222'),
                self._persona_row('C3', '33333333'),
            ],
        )
        registrado = Egresado.objects.create(
            dni='11111111',
            apellido_paterno='REG',
            codigo='C1',
        )
        EgresadoTrayectoria.objects.create(
            egresado=registrado,
            codigo='C1',
            id_gen='1',
            cod_fac='01',
            cod_eap='21',
            escuela='INGENIERÍA DE SISTEMAS',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
            anio_egreso=2020,
        )

        resumen = calcular_indicadores_cobertura()
        self.assertTrue(resumen.sql_disponible)
        self.assertEqual(resumen.anio_egreso_desde, 2018)
        self.assertEqual(resumen.pregrado.total_sql, 2)
        self.assertEqual(resumen.pregrado.registrados, 1)
        self.assertEqual(resumen.pregrado.no_registrados, 1)
        self.assertEqual(resumen.pregrado.pct_registrados, 50.0)
        self.assertEqual(resumen.posgrado.total_sql, 1)
        self.assertEqual(resumen.posgrado.registrados, 0)
        self.assertEqual(resumen.posgrado.pct_registrados, 0.0)
        self.assertEqual(resumen.pregrado.registrados_encuestas_ok, 1)
        self.assertEqual(resumen.pregrado.pct_encuestas_ok, 100.0)
        self.assertEqual(mock_fetch.call_count, 3)

    @patch('maestro.indicadores_cobertura.fetch_all')
    def test_vista_sin_precarga_y_carga_con_filtros(self, mock_fetch) -> None:
        self._mock_cobertura(
            mock_fetch,
            [self._alumno_row('C1', '1', '01', '21', 2020, '1', 'SISTEMAS', 'Ingeniería')],
            [self._persona_row('C1', '11111111')],
        )
        Egresado.objects.create(dni='11111111', apellido_paterno='REG', codigo='C1')
        self.client.force_login(self.admin)

        vacia = self.client.get(reverse('maestro:gestor_indicadores_cobertura'))
        self.assertEqual(vacia.status_code, 200)
        self.assertContains(vacia, 'Sin datos cargados')
        self.assertIsNone(vacia.context['resultado'])
        mock_fetch.assert_not_called()

        cargada = self.client.get(
            reverse('maestro:gestor_indicadores_cobertura'),
            {'cargar': '1', 'nivel': 'pregrado', 'desde': '2018', 'hasta': '2025'},
        )
        self.assertEqual(cargada.status_code, 200)
        self.assertContains(cargada, 'Total egresados')
        self.assertContains(cargada, '100')
        self.assertTrue(cargada.context['resultado'].cargado)
        self.assertEqual(mock_fetch.call_count, 3)

    @patch('maestro.indicadores_cobertura.fetch_all')
    def test_consultar_indicadores_filtra_nivel(self, mock_fetch) -> None:
        from .indicadores_cobertura import FiltrosIndicadores, consultar_indicadores

        # Con nivel=pregrado el SQL ya filtra Id_Niv_Acad=1; el mock solo
        # devuelve filas pregrado (como haría SQL Server).
        self._mock_cobertura(
            mock_fetch,
            [self._alumno_row('C1', '1', '01', '21', 2020, '1', 'SISTEMAS', 'Ingeniería')],
            [self._persona_row('C1', '11111111')],
        )
        resultado = consultar_indicadores(
            FiltrosIndicadores(nivel='pregrado', anio_desde=2018, anio_hasta=2025)
        )
        self.assertTrue(resultado.cargado)
        self.assertEqual(resultado.total_sql, 1)
        self.assertEqual(resultado.filas[0].codigo, 'C1')
        sql_alumnos = mock_fetch.call_args_list[0][0][0]
        self.assertIn('Id_Niv_Acad', sql_alumnos)
        self.assertNotIn('Persona', sql_alumnos)
        self.assertIn('Persona', mock_fetch.call_args_list[1][0][0])
        self.assertIn('grado', mock_fetch.call_args_list[2][0][0].lower())

    @patch('maestro.indicadores_cobertura.fetch_all')
    def test_consultar_indicadores_enriquece_contacto_y_grados(self, mock_fetch) -> None:
        from datetime import datetime

        from django.utils import timezone

        from .indicadores_cobertura import FiltrosIndicadores, consultar_indicadores, workbook_indicadores

        self._mock_cobertura(
            mock_fetch,
            [self._alumno_row('C1', '1', '01', '21', 2020, '1', 'SISTEMAS', 'Ingeniería')],
            [
                self._persona_row(
                    'C1',
                    '11111111',
                    telefono='999111222',
                    email='ana@test.com',
                    fech_nac=datetime(1995, 5, 20),
                )
            ],
            [
                self._grado_row('C1', 1, datetime(2018, 3, 10), desc_eap='SISTEMAS'),
                self._grado_row('C1', 2, datetime(2019, 7, 1), desc_eap='SISTEMAS'),
                self._grado_row(
                    'C1',
                    3,
                    datetime(2022, 1, 15),
                    escuela_corr='MAESTRÍA EN GESTIÓN',
                    especialidad='GESTIÓN PÚBLICA',
                ),
            ],
        )
        eg = Egresado.objects.create(dni='11111111', apellido_paterno='REG', codigo='C1')
        Egresado.objects.filter(pk=eg.pk).update(
            registrado_en=timezone.make_aware(datetime(2024, 6, 15, 10, 30, 0))
        )
        resultado = consultar_indicadores(
            FiltrosIndicadores(nivel='pregrado', anio_desde=2018, anio_hasta=2025)
        )
        fila = resultado.filas[0]
        self.assertEqual(fila.telefono, '999111222')
        self.assertEqual(fila.email, 'ana@test.com')
        self.assertEqual(fila.fecha_nacimiento, '1995-05-20')
        self.assertEqual(fila.fecha_bachiller, '2018-03-10')
        self.assertEqual(fila.fecha_titulo, '2019-07-01')
        self.assertEqual(fila.maestria, 'MAESTRÍA EN GESTIÓN')
        self.assertEqual(fila.mencion_maestria, 'GESTIÓN PÚBLICA')
        self.assertEqual(fila.fecha_maestria, '2022-01-15')
        self.assertEqual(fila.doctorado, '')
        self.assertEqual(fila.fecha_doctorado, '')
        self.assertTrue(fila.registrado)
        self.assertEqual(fila.fecha_registro, '2024-06-15 10:30:00')

        wb = workbook_indicadores(resultado)
        headers = [c.value for c in wb.active[1]]
        self.assertIn('Fecha bachiller', headers)
        self.assertIn('Maestría', headers)
        self.assertIn('Doctorado', headers)
        self.assertIn('Teléfono/Celular', headers)
        self.assertIn('Semestre egreso', headers)
        self.assertEqual(fila.sem_egreso, 'I')
        self.assertEqual(headers[-1], 'Fecha y hora de registro')
        self.assertEqual(wb.active.cell(row=2, column=len(headers)).value, '2024-06-15 10:30:00')
        idx_sem = headers.index('Semestre egreso') + 1
        self.assertEqual(wb.active.cell(row=2, column=idx_sem).value, 'I')

    def test_sem_egreso_romano(self) -> None:
        from .indicadores_cobertura import _sem_egreso_romano

        self.assertEqual(_sem_egreso_romano(1), 'I')
        self.assertEqual(_sem_egreso_romano('01'), 'I')
        self.assertEqual(_sem_egreso_romano(2), 'II')
        self.assertEqual(_sem_egreso_romano('02'), 'II')
        self.assertEqual(_sem_egreso_romano(None), '')
        self.assertEqual(_sem_egreso_romano(''), '')


class CompletarClavesSqlTrayectoriasTests(TestCase):
    def setUp(self) -> None:
        self.admin = get_user_model().objects.create_user(
            username='admin_claves',
            password='Admin123!',
            es_administrador=True,
        )
        ConfiguracionLoginEgresado.get_solo()
        self.egresado = Egresado.objects.create(
            dni='81111111',
            apellido_paterno='INCOMPLETO',
            nombres='Ana',
            codigo='1981110052',
            escuela='INGENIERÍA DE SISTEMAS',
        )

    def test_detecta_incompletos_y_dedupe_local(self) -> None:
        from .egresado_trayectorias import (
            egresados_con_claves_sql_incompletas,
            eliminar_trayectorias_duplicadas_sin_clave,
        )
        from .models import EgresadoTrayectoria

        completa = EgresadoTrayectoria.objects.create(
            egresado=self.egresado,
            codigo='1981110052',
            id_alumno='A1',
            escuela='INGENIERÍA DE SISTEMAS',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
            id_gen='1',
            cod_fac='01',
            cod_eap='21',
        )
        incompleta = EgresadoTrayectoria.objects.create(
            egresado=self.egresado,
            codigo='1981110052',
            id_alumno='LEGACY',
            escuela='INGENIERÍA DE SISTEMAS',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
        )
        self.assertIn(self.egresado, egresados_con_claves_sql_incompletas())

        eliminadas = eliminar_trayectorias_duplicadas_sin_clave(self.egresado)
        self.assertEqual(eliminadas, 1)
        self.assertFalse(EgresadoTrayectoria.objects.filter(pk=incompleta.pk).exists())
        self.assertTrue(EgresadoTrayectoria.objects.filter(pk=completa.pk).exists())
        self.assertNotIn(self.egresado, egresados_con_claves_sql_incompletas())

    def test_sincronizar_reemplaza_desde_sql(self) -> None:
        from .egresado_trayectorias import sincronizar_claves_sql_trayectorias
        from .models import EgresadoTrayectoria

        EgresadoTrayectoria.objects.create(
            egresado=self.egresado,
            codigo='1981110052',
            escuela='INGENIERÍA DE SISTEMAS',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
        )

        with patch(
            'maestro.egresado_sqlserver.buscar_personas_y_trayectorias_por_dni'
        ) as mock_buscar:
            mock_buscar.return_value = (
                {'DNI': '81111111', 'Paterno': 'INCOMPLETO', 'Nombres': 'Ana'},
                [
                    {
                        'Codigo_Alumno': '1981110052',
                        'Id_Alumno': '1',
                        'Id_Sit_Alum': '14',
                        'Desc_Sit_Alum': 'Egresado',
                        'Anio_Ingre': 2015,
                        'Anio_Egre': 2020,
                        'Duracion': '5',
                        'Email_Alumno': '',
                        'Desc_EAP': 'INGENIERÍA DE SISTEMAS',
                        'Desc_Facu': 'Ingeniería',
                        'Id_Niv_Acad': '1',
                        'Id_Gen': '1',
                        'Cod_Fac': '01',
                        'Cod_EAP': '21',
                    }
                ],
            )
            resultado = sincronizar_claves_sql_trayectorias([self.egresado])

        self.assertEqual(resultado.actualizados_desde_sql, 1)
        tray = self.egresado.trayectorias.get()
        self.assertEqual(tray.id_gen, '1')
        self.assertEqual(tray.cod_fac, '01')
        self.assertEqual(tray.cod_eap, '21')

    def test_vista_gestor_lista_y_sincroniza(self) -> None:
        from .models import EgresadoTrayectoria

        EgresadoTrayectoria.objects.create(
            egresado=self.egresado,
            codigo='1981110052',
            escuela='INGENIERÍA DE SISTEMAS',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
        )
        url = reverse('maestro:gestor_egresados_completar_claves_sql')
        self.client.force_login(self.admin)

        get_resp = self.client.get(url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, '81111111')
        self.assertContains(get_resp, 'Completar Id_Gen')

        with patch(
            'maestro.egresado_sqlserver.buscar_personas_y_trayectorias_por_dni'
        ) as mock_buscar:
            mock_buscar.return_value = (
                {'DNI': '81111111', 'Paterno': 'INCOMPLETO', 'Nombres': 'Ana'},
                [
                    {
                        'Codigo_Alumno': '1981110052',
                        'Id_Alumno': '1',
                        'Id_Sit_Alum': '14',
                        'Desc_Sit_Alum': 'Egresado',
                        'Anio_Ingre': 2015,
                        'Anio_Egre': 2020,
                        'Duracion': '5',
                        'Email_Alumno': '',
                        'Desc_EAP': 'INGENIERÍA DE SISTEMAS',
                        'Desc_Facu': 'Ingeniería',
                        'Id_Niv_Acad': '1',
                        'Id_Gen': '2',
                        'Cod_Fac': '01',
                        'Cod_EAP': '21',
                    }
                ],
            )
            post_resp = self.client.post(url, {'todos': '1'})

        self.assertEqual(post_resp.status_code, 302)
        tray = self.egresado.trayectorias.get()
        self.assertEqual(tray.id_gen, '2')


class UsuarioEscuelaTests(TestCase):
    def setUp(self) -> None:
        self.admin = get_user_model().objects.create_user(
            username='admin_esc',
            password='Admin123!',
            es_administrador=True,
        )
        self.gestor = get_user_model().objects.create_user(
            username='gestor_esc',
            password='Gestor123!',
        )
        self.programa = ProgramaAcademico.objects.create(
            nivel=ProgramaAcademico.NIVEL_PREGRADO,
            cod_fac='01',
            cod_eap='21',
            nombre='INGENIERÍA DE SISTEMAS',
            facultad='Ingeniería',
            id_niv_acad='1',
            activo=True,
        )
        self.otro_programa = ProgramaAcademico.objects.create(
            nivel=ProgramaAcademico.NIVEL_PREGRADO,
            cod_fac='01',
            cod_eap='20',
            nombre='INGENIERÍA CIVIL',
            facultad='Ingeniería',
            id_niv_acad='1',
            activo=True,
        )
        self.usuario_escuela = get_user_model().objects.create_user(
            username='escuela_sistemas',
            password='Escuela123!',
            es_usuario_escuela=True,
        )
        self.usuario_escuela.programas_permitidos.add(self.programa)
        self.encuesta_propia = Encuesta.objects.create(
            titulo='Encuesta sistemas',
            nivel=Encuesta.NIVEL_PREGRADO,
            carreras_pregrado=['INGENIERÍA DE SISTEMAS'],
            creado_por=self.usuario_escuela,
            estado=Encuesta.ESTADO_PUBLICADA,
        )
        self.encuesta_ajena = Encuesta.objects.create(
            titulo='Encuesta civil',
            nivel=Encuesta.NIVEL_PREGRADO,
            carreras_pregrado=['INGENIERÍA CIVIL'],
            creado_por=self.gestor,
            estado=Encuesta.ESTADO_PUBLICADA,
        )

    def test_admin_crea_usuario_escuela(self) -> None:
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('maestro:gestor_usuario_escuela_crear'),
            {
                'username': 'facultad_ing',
                'first_name': 'Ana',
                'last_name': 'Ruiz',
                'email': 'ana@example.com',
                'is_active': 'on',
                'password1': 'Escuela123!',
                'password2': 'Escuela123!',
                'programas_permitidos': [self.programa.pk, self.otro_programa.pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        usuario = get_user_model().objects.get(username='facultad_ing')
        self.assertTrue(usuario.es_usuario_escuela)
        self.assertFalse(usuario.es_administrador)
        self.assertEqual(usuario.programas_permitidos.count(), 2)

    def test_usuario_escuela_solo_ve_encuestas_de_su_alcance(self) -> None:
        self.client.force_login(self.usuario_escuela)
        response = self.client.get(reverse('maestro:gestor_encuestas_lista'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Encuesta sistemas')
        self.assertNotContains(response, 'Encuesta civil')

    def test_usuario_escuela_no_accede_a_bolsa_ni_consulta(self) -> None:
        self.client.force_login(self.usuario_escuela)
        self.assertEqual(
            self.client.get(reverse('maestro:gestor_bolsa_laboral_lista')).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse('maestro:gestor_consulta_alumnos')).status_code,
            404,
        )

    def test_usuario_escuela_no_abre_encuesta_ajena(self) -> None:
        self.client.force_login(self.usuario_escuela)
        response = self.client.get(
            reverse('maestro:gestor_encuesta_detalle', args=[self.encuesta_ajena.pk]),
        )
        self.assertEqual(response.status_code, 404)

    def test_usuario_escuela_no_crea_ni_publica_ni_despublica(self) -> None:
        self.client.force_login(self.usuario_escuela)
        self.assertEqual(
            self.client.get(reverse('maestro:gestor_encuesta_crear')).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse('maestro:gestor_encuesta_publicar', args=[self.encuesta_propia.pk]),
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse('maestro:gestor_encuesta_despublicar', args=[self.encuesta_propia.pk]),
            ).status_code,
            404,
        )
        lista = self.client.get(reverse('maestro:gestor_encuestas_lista'))
        self.assertEqual(lista.status_code, 200)
        self.assertNotContains(lista, 'Nueva encuesta')
        self.assertNotContains(lista, reverse('maestro:gestor_encuesta_crear'))


class EscuelaSqlServerTests(TestCase):
    def test_mapear_pregrado(self) -> None:
        from .escuela_sqlserver import mapear_fila_escuela_sql

        resultado = mapear_fila_escuela_sql({
            'Cod_Fac': '01',
            'Cod_EAP': '21',
            'Desc_EAP': 'INGENIERÍA DE SISTEMAS',
            'Id_Niv_Acad': '1',
            'Desc_Facu': 'INGENIERÍA',
        })
        self.assertIsNotNone(resultado)
        assert resultado is not None
        self.assertEqual(resultado['nivel'], 'pregrado')
        self.assertEqual(resultado['tipo_posgrado'], '')
        self.assertEqual(resultado['nombre'], 'INGENIERÍA DE SISTEMAS')

    def test_mapear_maestria_y_doctorado(self) -> None:
        from .escuela_sqlserver import mapear_fila_escuela_sql

        maestria = mapear_fila_escuela_sql({
            'Cod_Fac': '02',
            'Cod_EAP': '01',
            'Desc_EAP': 'MAESTRÍA EN ADMINISTRACIÓN',
            'Id_Niv_Acad': '3',
            'Desc_Facu': 'POSGRADO',
        })
        doctorado = mapear_fila_escuela_sql({
            'Cod_Fac': '02',
            'Cod_EAP': '02',
            'Desc_EAP': 'DOCTORADO EN ADMINISTRACIÓN',
            'Id_Niv_Acad': '3',
            'Desc_Facu': 'POSGRADO',
        })
        assert maestria is not None
        assert doctorado is not None
        self.assertEqual(maestria['tipo_posgrado'], 'maestria')
        self.assertEqual(doctorado['tipo_posgrado'], 'doctorado')

    def test_mapear_segunda_especialidad(self) -> None:
        from .escuela_sqlserver import mapear_fila_escuela_sql

        resultado = mapear_fila_escuela_sql({
            'Cod_Fac': '03',
            'Cod_EAP': '01',
            'Desc_EAP': 'SEGUNDA ESPECIALIDAD EN PEDIATRÍA',
            'Id_Niv_Acad': '5',
            'Desc_Facu': 'SALUD',
        })
        assert resultado is not None
        self.assertEqual(resultado['nivel'], 'posgrado')
        self.assertEqual(resultado['tipo_posgrado'], 'segundas_especialidades')

    @patch('maestro.escuela_sqlserver.listar_escuelas_sql')
    def test_sincronizar_crea_actualiza_y_desactiva(self, mock_listar) -> None:
        from .escuela_sqlserver import sincronizar_programas_academicos
        from .models import ProgramaAcademico, SincronizacionEscuelas

        ProgramaAcademico.objects.create(
            cod_fac='99',
            cod_eap='99',
            nombre='PROGRAMA ANTIGUO',
            nivel=ProgramaAcademico.NIVEL_PREGRADO,
            id_niv_acad='1',
            activo=True,
        )

        mock_listar.return_value = [
            {
                'nivel': ProgramaAcademico.NIVEL_PREGRADO,
                'tipo_posgrado': '',
                'cod_fac': '01',
                'cod_eap': '21',
                'nombre': 'INGENIERÍA DE SISTEMAS',
                'facultad': 'INGENIERÍA',
                'id_niv_acad': '1',
                'activo': True,
            },
            {
                'nivel': ProgramaAcademico.NIVEL_POSGRADO,
                'tipo_posgrado': ProgramaAcademico.TIPO_MAESTRIA,
                'cod_fac': '02',
                'cod_eap': '01',
                'nombre': 'MAESTRÍA EN EDUCACIÓN',
                'facultad': 'EDUCACIÓN',
                'id_niv_acad': '3',
                'activo': True,
            },
        ]

        admin = get_user_model().objects.create_user(
            username='admin_escuelas',
            password='Admin123!',
            es_administrador=True,
        )
        resultado = sincronizar_programas_academicos(gestor=admin)

        self.assertEqual(resultado.creados, 2)
        self.assertEqual(resultado.desactivados, 1)
        self.assertEqual(resultado.total, 2)
        self.assertTrue(
            ProgramaAcademico.objects.filter(
                cod_fac='01',
                cod_eap='21',
                activo=True,
            ).exists()
        )
        antiguo = ProgramaAcademico.objects.get(cod_fac='99', cod_eap='99')
        self.assertFalse(antiguo.activo)

        estado = SincronizacionEscuelas.get_solo()
        self.assertEqual(estado.total_programas, 2)
        self.assertEqual(estado.actualizado_por, admin)

        mock_listar.return_value = [
            {
                'nivel': ProgramaAcademico.NIVEL_PREGRADO,
                'tipo_posgrado': '',
                'cod_fac': '01',
                'cod_eap': '21',
                'nombre': 'INGENIERÍA DE SISTEMAS ACTUALIZADA',
                'facultad': 'INGENIERÍA',
                'id_niv_acad': '1',
                'activo': True,
            },
        ]
        segundo = sincronizar_programas_academicos()
        self.assertEqual(segundo.creados, 0)
        self.assertEqual(segundo.actualizados, 1)
        programa = ProgramaAcademico.objects.get(cod_fac='01', cod_eap='21')
        self.assertEqual(programa.nombre, 'INGENIERÍA DE SISTEMAS ACTUALIZADA')


class ProgramaAcademicoCatalogoTests(TestCase):
    def test_fallback_estatico_sin_datos_en_bd(self) -> None:
        from .escuelas_catalogo import choices_carreras_pregrado, listar_nombres_escuelas
        from .posgrado_catalogo import choices_programas_por_tipo

        self.assertEqual(len(listar_nombres_escuelas()), 27)
        self.assertIn('P21 — INGENIERÍA DE SISTEMAS', [l for _, l in choices_carreras_pregrado()])
        self.assertIn(
            'M01 — MAESTRÍA EN ADMINISTRACIÓN',
            [l for _, l in choices_programas_por_tipo(TIPO_MAESTRIA)],
        )

    def test_choices_desde_bd_cuando_hay_programas(self) -> None:
        from .escuelas_catalogo import choices_carreras_pregrado, listar_nombres_escuelas
        from .models import ProgramaAcademico
        from .posgrado_catalogo import choices_programas_por_tipo, TIPO_DOCTORADO

        ProgramaAcademico.objects.create(
            cod_fac='01',
            cod_eap='21',
            nombre='INGENIERÍA DE SISTEMAS SQL',
            nivel=ProgramaAcademico.NIVEL_PREGRADO,
            id_niv_acad='1',
        )
        ProgramaAcademico.objects.create(
            cod_fac='02',
            cod_eap='01',
            nombre='DOCTORADO EN CIENCIAS SQL',
            nivel=ProgramaAcademico.NIVEL_POSGRADO,
            tipo_posgrado=ProgramaAcademico.TIPO_DOCTORADO,
            id_niv_acad='3',
        )

        self.assertEqual(listar_nombres_escuelas(), ['INGENIERÍA DE SISTEMAS SQL'])
        self.assertEqual(
            choices_carreras_pregrado(),
            [('INGENIERÍA DE SISTEMAS SQL', 'INGENIERÍA DE SISTEMAS SQL')],
        )
        self.assertEqual(
            choices_programas_por_tipo(TIPO_DOCTORADO),
            [('DOCTORADO EN CIENCIAS SQL', 'DOCTORADO EN CIENCIAS SQL')],
        )


class GestorEscuelasSyncTests(TestCase):
    def setUp(self) -> None:
        self.gestor = get_user_model().objects.create_user(
            username='gestor_escuelas',
            password='Gestor123!',
        )
        self.admin = get_user_model().objects.create_user(
            username='admin_escuelas_sync',
            password='Admin123!',
            es_administrador=True,
        )
        self.url = reverse('maestro:gestor_escuelas_sync')

    def test_vista_solo_administrador(self) -> None:
        self.client.force_login(self.gestor)
        self.assertEqual(self.client.get(self.url).status_code, 404)

        self.client.force_login(self.admin)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Sincronizar desde SQL Server')

    @patch('maestro.views.sincronizar_programas_academicos')
    def test_post_sincroniza_y_redirige(self, mock_sync) -> None:
        from .escuela_sqlserver import ResultadoSincronizacionEscuelas

        mock_sync.return_value = ResultadoSincronizacionEscuelas(
            creados=3,
            actualizados=1,
            desactivados=0,
            total=4,
        )
        self.client.force_login(self.admin)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, self.url)
        mock_sync.assert_called_once()


class CursoAlumnoSQLServerTests(TestCase):
    @patch('maestro.curso_alumno_sqlserver.fetch_all')
    def test_listar_cursos_por_codigo(self, mock_fetch_all) -> None:
        from .curso_alumno_sqlserver import listar_cursos_por_codigo

        mock_fetch_all.return_value = [
            ('1', '10', 'AVICULTURA', 1999),
            ('1', '10', 'CULTIVOS INDUSTRIALES', 1999),
        ]

        cursos = listar_cursos_por_codigo('1981110052')

        self.assertEqual(len(cursos), 2)
        self.assertEqual(cursos[0]['etiqueta'], 'AVICULTURA (1999)')
        self.assertEqual(len(cursos[0]['clave']), 64)
        mock_fetch_all.assert_called_once()
        self.assertEqual(mock_fetch_all.call_args.args[1], ['1981110052'])

    @patch('maestro.curso_alumno_sqlserver.fetch_all')
    def test_listar_cursos_por_trayectoria(self, mock_fetch_all) -> None:
        from .curso_alumno_sqlserver import listar_cursos_por_filtro

        mock_fetch_all.return_value = [
            ('01', '21', 'ALGORITMOS', 2020),
        ]

        cursos = listar_cursos_por_filtro(
            codigo='1981110052',
            id_gen='1',
            cod_fac='01',
            cod_eap='21',
        )

        self.assertEqual(len(cursos), 1)
        self.assertEqual(cursos[0]['etiqueta'], 'ALGORITMOS (2020)')
        mock_fetch_all.assert_called_once()
        self.assertEqual(
            mock_fetch_all.call_args.args[1],
            ['1981110052', '1', '01', '21'],
        )

    def test_trayectorias_segun_nivel_encuesta(self) -> None:
        from .curso_alumno_sqlserver import trayectorias_para_cursos_encuesta
        from .models import EgresadoTrayectoria

        egresado = Egresado.objects.create(
            dni='46666666',
            apellido_paterno='Filtro',
            codigo='1999000001',
        )
        pre = EgresadoTrayectoria.objects.create(
            egresado=egresado,
            codigo='1999000001',
            escuela='INGENIERÍA DE SISTEMAS',
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
            id_gen='1',
            cod_fac='01',
            cod_eap='21',
        )
        pos = EgresadoTrayectoria.objects.create(
            egresado=egresado,
            codigo='2019000099',
            escuela='MAESTRÍA EN GESTIÓN',
            programa_posgrado='MAESTRÍA EN GESTIÓN',
            nivel_academico=Egresado.NIVEL_ACADEMICO_POSGRADO,
            tipo_posgrado='maestria',
            id_gen='3',
            cod_fac='10',
            cod_eap='05',
        )
        encuesta_pre = Encuesta.objects.create(
            titulo='Pregrado cursos',
            nivel=Encuesta.NIVEL_PREGRADO,
            estado=Encuesta.ESTADO_PUBLICADA,
            alcance=Encuesta.ALCANCE_TODOS,
        )
        encuesta_pos = Encuesta.objects.create(
            titulo='Posgrado cursos',
            nivel=Encuesta.NIVEL_POSGRADO,
            estado=Encuesta.ESTADO_PUBLICADA,
            alcance=Encuesta.ALCANCE_TODOS,
        )

        self.assertEqual(
            trayectorias_para_cursos_encuesta(egresado, encuesta_pre),
            [pre],
        )
        self.assertEqual(
            trayectorias_para_cursos_encuesta(egresado, encuesta_pos),
            [pos],
        )


class PreguntaCursosSQLTests(TestCase):
    def setUp(self) -> None:
        self.egresado = Egresado.objects.create(
            dni='45555555',
            apellido_paterno='CURSOS',
            codigo='1981110052',
        )
        self.encuesta = Encuesta.objects.create(
            titulo='Cursos llevados',
            estado=Encuesta.ESTADO_PUBLICADA,
            alcance=Encuesta.ALCANCE_TODOS,
        )
        self.pregunta = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='Seleccione los cursos que llevó',
            tipo=Pregunta.TIPO_SELECCION_MULTIPLE_CURSOS,
            obligatoria=True,
        )
        self.opciones = [
            {
                'clave': 'a' * 64,
                'etiqueta': 'AVICULTURA (1999)',
                'es_ninguno': False,
            },
            {
                'clave': 'b' * 64,
                'etiqueta': 'CULTIVOS INDUSTRIALES (1999)',
                'es_ninguno': False,
            },
            {
                'clave': '__ninguno__',
                'etiqueta': 'Ninguno',
                'es_ninguno': True,
            },
        ]
        session = self.client.session
        session['egresado_id'] = self.egresado.pk
        session.save()
        self.url = reverse(
            'maestro:egresado_encuesta_responder',
            args=[self.encuesta.pk],
        )

    @patch('maestro.views.opciones_cursos_para_egresado')
    def test_render_carga_cursos_dinamicos(self, mock_opciones) -> None:
        mock_opciones.return_value = (self.opciones, True)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'AVICULTURA (1999)')
        self.assertContains(response, 'CULTIVOS INDUSTRIALES (1999)')
        self.assertContains(response, 'Ninguno')
        mock_opciones.assert_called_once()
        args, kwargs = mock_opciones.call_args
        self.assertEqual(args[0], self.egresado)
        self.assertEqual(args[1], self.encuesta)

    def test_sin_codigo_muestra_solo_ninguno(self) -> None:
        self.egresado.codigo = ''
        self.egresado.save(update_fields=['codigo'])

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No se encontraron cursos para su código.')
        self.assertContains(response, 'Ninguno')

    @patch('maestro.encuesta_respuestas.opciones_cursos_para_egresado')
    def test_guarda_varios_cursos(self, mock_opciones) -> None:
        from .models import RespuestaPreguntaCurso

        mock_opciones.return_value = (self.opciones, True)
        response = self.client.post(
            self.url,
            {
                f'pregunta_{self.pregunta.pk}_curso_{"a" * 64}': '1',
                f'pregunta_{self.pregunta.pk}_curso_{"b" * 64}': '1',
            },
        )

        self.assertEqual(response.status_code, 302)
        guardados = list(
            RespuestaPreguntaCurso.objects.filter(
                respuesta_pregunta__pregunta=self.pregunta
            ).order_by('etiqueta')
        )
        self.assertEqual(len(guardados), 2)
        self.assertEqual(
            {curso.etiqueta for curso in guardados},
            {'AVICULTURA (1999)', 'CULTIVOS INDUSTRIALES (1999)'},
        )

        detalle = self.client.get(self.url)
        self.assertContains(detalle, 'AVICULTURA (1999)')
        self.assertContains(detalle, 'CULTIVOS INDUSTRIALES (1999)')

    @patch('maestro.encuesta_respuestas.opciones_cursos_para_egresado')
    def test_guarda_ninguno(self, mock_opciones) -> None:
        from .models import RespuestaPreguntaCurso

        mock_opciones.return_value = (self.opciones, True)
        response = self.client.post(
            self.url,
            {f'pregunta_{self.pregunta.pk}_curso___ninguno__': '1'},
        )

        self.assertEqual(response.status_code, 302)
        curso = RespuestaPreguntaCurso.objects.get(
            respuesta_pregunta__pregunta=self.pregunta
        )
        self.assertTrue(curso.es_ninguno)
        self.assertEqual(curso.etiqueta, 'Ninguno')

    @patch('maestro.views.opciones_cursos_para_egresado')
    @patch('maestro.encuesta_respuestas.opciones_cursos_para_egresado')
    def test_ninguno_es_excluyente(
        self,
        mock_opciones_respuestas,
        mock_opciones_vista,
    ) -> None:
        mock_opciones_respuestas.return_value = (self.opciones, True)
        mock_opciones_vista.return_value = (self.opciones, True)

        response = self.client.post(
            self.url,
            {
                f'pregunta_{self.pregunta.pk}_curso_{"a" * 64}': '1',
                f'pregunta_{self.pregunta.pk}_curso___ninguno__': '1',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            '«Ninguno» no puede seleccionarse junto con otros cursos.',
        )
        self.assertFalse(
            RespuestaEncuesta.objects.filter(
                encuesta=self.encuesta,
                egresado=self.egresado,
            ).exists()
        )

    def test_reporte_y_excel_incluyen_cursos(self) -> None:
        from .encuesta_reportes import export_rows_por_respuesta, resultados_por_pregunta
        from .models import RespuestaPreguntaCurso

        respuesta = RespuestaEncuesta.objects.create(
            encuesta=self.encuesta,
            egresado=self.egresado,
        )
        rp = RespuestaPregunta.objects.create(
            respuesta_encuesta=respuesta,
            pregunta=self.pregunta,
        )
        RespuestaPreguntaCurso.objects.create(
            respuesta_pregunta=rp,
            clave='a' * 64,
            etiqueta='AVICULTURA (1999)',
        )

        resultados = resultados_por_pregunta(self.encuesta)
        self.assertEqual(resultados[0]['opciones'][0]['texto'], 'AVICULTURA (1999)')
        self.assertEqual(resultados[0]['opciones'][0]['count'], 1)

        filas = export_rows_por_respuesta(self.encuesta)
        self.assertEqual(
            filas[0][f'p_{self.pregunta.pk}'],
            'AVICULTURA (1999)',
        )

    def test_gestor_crea_y_publica_pregunta_sin_opciones(self) -> None:
        gestor = get_user_model().objects.create_user(
            username='gestor_cursos',
            password='Gestor123!',
        )
        encuesta = Encuesta.objects.create(
            titulo='Encuesta cursos borrador',
            estado=Encuesta.ESTADO_BORRADOR,
        )
        self.client.force_login(gestor)

        response = self.client.post(
            reverse('maestro:gestor_pregunta_crear', args=[encuesta.pk]),
            {
                'titulo': 'Cursos cursados',
                'tipo': Pregunta.TIPO_SELECCION_MULTIPLE_CURSOS,
                'obligatoria': True,
                'alcance': Encuesta.ALCANCE_TODOS,
            },
        )

        self.assertEqual(response.status_code, 302)
        pregunta = encuesta.preguntas.get()
        self.assertEqual(pregunta.tipo, Pregunta.TIPO_SELECCION_MULTIPLE_CURSOS)
        self.assertEqual(pregunta.opciones.count(), 0)
        self.assertTrue(encuesta.puede_publicarse())

        response = self.client.post(
            reverse('maestro:gestor_encuesta_publicar', args=[encuesta.pk]),
            {'alcance': Encuesta.ALCANCE_TODOS},
        )
        self.assertEqual(response.status_code, 302)
        encuesta.refresh_from_db()
        self.assertEqual(encuesta.estado, Encuesta.ESTADO_PUBLICADA)


class ConstanciaEgresadoTests(TestCase):
    def setUp(self) -> None:
        self.egresado = Egresado.objects.create(
            dni='77777777',
            apellido_paterno='Constancia',
            apellido_materno='Prueba',
            nombres='Ana',
            sexo='F',
            correo='ana@example.com',
            celular='999888777',
            direccion='Av. Principal 123',
            escuela='INGENIERÍA DE SISTEMAS',
            anio_egreso=2023,
        )
        self.encuesta = Encuesta.objects.create(
            titulo='Encuesta constancia',
            estado=Encuesta.ESTADO_PUBLICADA,
            alcance=Encuesta.ALCANCE_TODOS,
        )
        self.pregunta = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='¿Situación laboral?',
            tipo=Pregunta.TIPO_SELECCION_UNICA,
        )
        self.opcion = OpcionPregunta.objects.create(
            pregunta=self.pregunta,
            texto='Empleado',
            orden=1,
        )
        session = self.client.session
        session['egresado_id'] = self.egresado.pk
        session.save()

    def _completar_encuesta(self) -> None:
        url = reverse('maestro:egresado_encuesta_responder', args=[self.encuesta.pk])
        self.client.post(url, {f'pregunta_{self.pregunta.pk}': str(self.opcion.pk)})

    def test_perfil_oculta_descarga_con_encuesta_pendiente(self) -> None:
        response = self.client.get(reverse('maestro:egresado_perfil'))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['puede_descargar_constancia'])
        self.assertNotContains(response, 'Descargar constancia (PDF)')
        self.assertContains(response, 'encuestas obligatorias pendientes')

    def test_descarga_bloqueada_con_encuesta_pendiente(self) -> None:
        response = self.client.get(reverse('maestro:egresado_constancia_descargar'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('maestro:egresado_perfil'))
        self.assertIsNone(self.egresado.constancia_token)

    def test_descarga_pdf_genera_token(self) -> None:
        self._completar_encuesta()
        response = self.client.get(reverse('maestro:egresado_constancia_descargar'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertTrue(response.content.startswith(b'%PDF'))
        self.egresado.refresh_from_db()
        self.assertIsNotNone(self.egresado.constancia_token)

    def test_varias_trayectorias_pide_seleccion(self) -> None:
        from maestro.models import EgresadoTrayectoria

        self._completar_encuesta()
        EgresadoTrayectoria.objects.create(
            egresado=self.egresado,
            escuela='INGENIERÍA DE SISTEMAS',
            anio_egreso=2020,
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
        )
        EgresadoTrayectoria.objects.create(
            egresado=self.egresado,
            escuela='MAESTRÍA EN GESTIÓN',
            programa_posgrado='MAESTRÍA EN GESTIÓN',
            anio_egreso=2023,
            nivel_academico=Egresado.NIVEL_ACADEMICO_POSGRADO,
            tipo_posgrado='maestria',
        )
        response = self.client.get(reverse('maestro:egresado_constancia_descargar'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'].split(';')[0], 'text/html')
        self.assertContains(response, 'Elegir programa para la constancia')
        self.assertContains(response, 'INGENIERÍA DE SISTEMAS')
        self.assertContains(response, 'MAESTRÍA EN GESTIÓN')

    def test_descarga_con_trayectoria_seleccionada(self) -> None:
        from maestro.models import EgresadoTrayectoria

        self._completar_encuesta()
        t1 = EgresadoTrayectoria.objects.create(
            egresado=self.egresado,
            escuela='INGENIERÍA DE SISTEMAS',
            anio_egreso=2020,
            nivel_academico=Egresado.NIVEL_ACADEMICO_PREGRADO,
        )
        EgresadoTrayectoria.objects.create(
            egresado=self.egresado,
            escuela='MAESTRÍA EN GESTIÓN',
            programa_posgrado='MAESTRÍA EN GESTIÓN',
            anio_egreso=2023,
            nivel_academico=Egresado.NIVEL_ACADEMICO_POSGRADO,
            tipo_posgrado='maestria',
        )
        url = reverse('maestro:egresado_constancia_descargar')
        response = self.client.get(url, {'trayectoria': t1.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))

    def test_vista_publica_muestra_constancia_vigente(self) -> None:
        self._completar_encuesta()
        self.client.get(reverse('maestro:egresado_constancia_descargar'))
        self.egresado.refresh_from_db()
        url = reverse(
            'maestro:constancia_publica',
            kwargs={'token': str(self.egresado.constancia_token)},
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['vigente'])
        self.assertContains(response, 'Constancia vigente')
        self.assertContains(response, '77777777')
        self.assertContains(response, 'INGENIERÍA DE SISTEMAS')

    def test_vista_publica_token_invalido_404(self) -> None:
        import uuid

        url = reverse('maestro:constancia_publica', kwargs={'token': str(uuid.uuid4())})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_vista_publica_no_vigente_tras_nueva_encuesta(self) -> None:
        self._completar_encuesta()
        self.client.get(reverse('maestro:egresado_constancia_descargar'))
        self.egresado.refresh_from_db()
        encuesta_nueva = Encuesta.objects.create(
            titulo='Nueva encuesta',
            estado=Encuesta.ESTADO_PUBLICADA,
            alcance=Encuesta.ALCANCE_TODOS,
        )
        Pregunta.objects.create(
            encuesta=encuesta_nueva,
            orden=1,
            titulo='Pregunta nueva',
            tipo=Pregunta.TIPO_TEXTO_CORTO,
        )
        url = reverse(
            'maestro:constancia_publica',
            kwargs={'token': str(self.egresado.constancia_token)},
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['vigente'])
        self.assertContains(response, 'ya no está vigente')

    def test_editar_perfil_actualiza_datos_actualizados_en(self) -> None:
        self.assertIsNone(self.egresado.datos_actualizados_en)
        nombres_antes = self.egresado.nombres
        response = self.client.post(
            reverse('maestro:egresado_perfil_editar'),
            {
                'correo': 'ana.nueva@example.com',
                'celular': '999888777',
                'departamento_nacimiento': 'Huánuco',
                'provincia_nacimiento': 'Huánuco',
                'distrito_nacimiento': 'Huánuco',
                'direccion': 'Av. Principal 123',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.egresado.refresh_from_db()
        self.assertIsNotNone(self.egresado.datos_actualizados_en)
        self.assertEqual(self.egresado.correo, 'ana.nueva@example.com')
        self.assertEqual(self.egresado.celular, '999888777')
        self.assertEqual(self.egresado.nombres, nombres_antes)

    def test_perfil_muestra_trayectoria_y_backfill_desde_plano(self) -> None:
        self.egresado.escuela = 'INGENIERÍA DE SISTEMAS'
        self.egresado.facultad = 'Ingeniería'
        self.egresado.codigo = '20201234'
        self.egresado.anio_egreso = 2020
        self.egresado.save()
        self.assertFalse(self.egresado.trayectorias.exists())

        response = self.client.get(reverse('maestro:egresado_perfil'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Trayectoria académica')
        self.assertContains(response, 'INGENIERÍA DE SISTEMAS')
        self.assertContains(response, '20201234')
        self.assertEqual(self.egresado.trayectorias.count(), 1)


class EncuestaEdicionAuditoriaTests(TestCase):
    def setUp(self) -> None:
        self.gestor = get_user_model().objects.create_user(
            username='gestor_audit',
            password='Gestor123!',
        )
        self.egresado = Egresado.objects.create(
            dni='88888888',
            apellido_paterno='Edicion',
            escuela='INGENIERÍA DE SISTEMAS',
        )
        self.encuesta = Encuesta.objects.create(
            titulo='Encuesta editable',
            estado=Encuesta.ESTADO_PUBLICADA,
            alcance=Encuesta.ALCANCE_TODOS,
            permite_edicion_egresado=True,
        )
        self.pregunta = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='¿Situación laboral?',
            tipo=Pregunta.TIPO_SELECCION_UNICA,
        )
        self.opcion_a = OpcionPregunta.objects.create(
            pregunta=self.pregunta,
            texto='Empleado',
            orden=1,
        )
        self.opcion_b = OpcionPregunta.objects.create(
            pregunta=self.pregunta,
            texto='Desempleado',
            orden=2,
        )
        session = self.client.session
        session['egresado_id'] = self.egresado.pk
        session.save()
        self.url = reverse('maestro:egresado_encuesta_responder', args=[self.encuesta.pk])

    def _responder_inicial(self) -> None:
        self.client.post(self.url, {f'pregunta_{self.pregunta.pk}': str(self.opcion_a.pk)})

    def test_envio_inicial_registra_auditoria(self) -> None:
        self._responder_inicial()
        evento = EventoAuditoriaEncuesta.objects.get()
        self.assertEqual(evento.tipo, EventoAuditoriaEncuesta.TIPO_ENVIO_INICIAL)
        self.assertEqual(evento.egresado, self.egresado)
        self.assertEqual(evento.cambios, [])

    def test_sin_flag_no_permite_edicion(self) -> None:
        self.encuesta.permite_edicion_egresado = False
        self.encuesta.save(update_fields=['permite_edicion_egresado'])
        self._responder_inicial()
        self.client.post(self.url, {f'pregunta_{self.pregunta.pk}': str(self.opcion_b.pk)})
        rp = RespuestaPregunta.objects.get(
            respuesta_encuesta__encuesta=self.encuesta,
            pregunta=self.pregunta,
        )
        self.assertEqual(rp.opcion_id, self.opcion_a.pk)
        self.assertEqual(EventoAuditoriaEncuesta.objects.count(), 1)

    def test_edicion_actualiza_respuesta_y_auditoria(self) -> None:
        self._responder_inicial()
        response = self.client.post(
            self.url,
            {f'pregunta_{self.pregunta.pk}': str(self.opcion_b.pk)},
        )
        self.assertEqual(response.status_code, 302)
        rp = RespuestaPregunta.objects.get(
            respuesta_encuesta__encuesta=self.encuesta,
            pregunta=self.pregunta,
        )
        self.assertEqual(rp.opcion_id, self.opcion_b.pk)
        evento_edicion = EventoAuditoriaEncuesta.objects.filter(
            tipo=EventoAuditoriaEncuesta.TIPO_EDICION,
        ).get()
        self.assertEqual(len(evento_edicion.cambios), 1)
        self.assertEqual(evento_edicion.cambios[0]['antes'], 'Empleado')
        self.assertEqual(evento_edicion.cambios[0]['despues'], 'Desempleado')

    def test_edicion_bloqueada_si_encuesta_no_publicada(self) -> None:
        self._responder_inicial()
        self.encuesta.estado = Encuesta.ESTADO_BORRADOR
        self.encuesta.save(update_fields=['estado'])
        response = self.client.get(self.url)
        self.assertTrue(response.context['solo_lectura'])
        self.assertFalse(response.context['modo_edicion'])

    def test_lista_muestra_editar_respuestas(self) -> None:
        self._responder_inicial()
        response = self.client.get(reverse('maestro:egresado_encuestas_lista'))
        self.assertContains(response, 'Editar respuestas')

    def test_gestor_auditoria_index_y_detalle(self) -> None:
        self._responder_inicial()
        self.client.post(
            self.url,
            {f'pregunta_{self.pregunta.pk}': str(self.opcion_b.pk)},
        )
        self.client.force_login(self.gestor)
        index = self.client.get(reverse('maestro:gestor_auditoria_index'), {'dni': '88888888'})
        self.assertEqual(index.status_code, 200)
        self.assertEqual(index.context['page_obj'].paginator.count, 2)
        self.assertEqual(len(index.context['respuestas_egresado']), 1)
        respuesta = index.context['respuestas_egresado'][0]
        self.assertEqual(len(respuesta.eventos_ordenados), 2)
        evento = EventoAuditoriaEncuesta.objects.filter(
            tipo=EventoAuditoriaEncuesta.TIPO_EDICION,
        ).first()
        self.assertContains(
            index,
            reverse('maestro:gestor_auditoria_detalle', args=[evento.pk]),
        )
        detalle = self.client.get(reverse('maestro:gestor_auditoria_detalle', args=[evento.pk]))
        self.assertEqual(detalle.status_code, 200)
        self.assertContains(detalle, 'Desempleado')
        self.assertContains(detalle, 'Empleado')


class BolsaLaboralReenvioTests(TestCase):
    def setUp(self) -> None:
        self.gestor = get_user_model().objects.create_user(
            username='gestor_bolsa',
            password='Gestor123!',
        )
        self.egresado = Egresado.objects.create(
            dni='66666666',
            apellido_paterno='Bolsa',
            escuela='INGENIERÍA DE SISTEMAS',
        )
        self.encuesta = Encuesta.objects.create(
            titulo='Encuesta bolsa',
            estado=Encuesta.ESTADO_PUBLICADA,
            alcance=Encuesta.ALCANCE_TODOS,
        )
        self.pregunta = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='¿Situación laboral?',
            tipo=Pregunta.TIPO_SELECCION_UNICA,
        )
        self.opcion_a = OpcionPregunta.objects.create(
            pregunta=self.pregunta,
            texto='Empleado',
            orden=1,
        )
        self.opcion_b = OpcionPregunta.objects.create(
            pregunta=self.pregunta,
            texto='Desempleado',
            orden=2,
        )
        self.imagen = _imagen_prueba('oferta.png')
        self.publicacion = PublicacionBolsaLaboral.objects.create(
            titulo='Oferta sistemas',
            imagen=self.imagen,
            descripcion='Puesto de analista',
            enlace_contacto='https://example.com/oferta',
            estado=PublicacionBolsaLaboral.ESTADO_PUBLICADA,
            creado_por=self.gestor,
        )
        session = self.client.session
        session['egresado_id'] = self.egresado.pk
        session.save()
        self.url_encuesta = reverse('maestro:egresado_encuesta_responder', args=[self.encuesta.pk])

    def _completar_encuesta(self) -> None:
        self.client.post(
            self.url_encuesta,
            {f'pregunta_{self.pregunta.pk}': str(self.opcion_a.pk)},
        )

    def test_bolsa_permite_acceso_si_solo_hay_encuestas_opcionales(self) -> None:
        self.encuesta.es_obligatoria = False
        self.encuesta.save(update_fields=['es_obligatoria'])
        response = self.client.get(reverse('maestro:egresado_bolsa_laboral_lista'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['al_dia'])
        self.assertContains(response, 'Oferta sistemas')

    def test_bolsa_bloqueada_con_encuesta_pendiente(self) -> None:
        response = self.client.get(reverse('maestro:egresado_bolsa_laboral_lista'))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['al_dia'])
        self.assertContains(response, 'Acceso restringido')
        self.assertNotContains(response, 'Oferta sistemas')

    def test_bolsa_visible_al_completar_encuestas(self) -> None:
        self._completar_encuesta()
        response = self.client.get(reverse('maestro:egresado_bolsa_laboral_lista'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['al_dia'])
        self.assertContains(response, 'Oferta sistemas')

    def test_gestor_crea_y_publica_bolsa(self) -> None:
        self.client.force_login(self.gestor)
        imagen = _imagen_prueba('nueva.png')
        response = self.client.post(
            reverse('maestro:gestor_bolsa_laboral_crear'),
            {
                'titulo': 'Nueva oferta',
                'imagen': imagen,
                'descripcion': 'Descripción de prueba',
                'enlace_contacto': 'https://example.com/nueva',
            },
        )
        self.assertEqual(response.status_code, 302)
        publicacion = PublicacionBolsaLaboral.objects.get(titulo='Nueva oferta')
        self.assertEqual(publicacion.estado, PublicacionBolsaLaboral.ESTADO_BORRADOR)
        self.client.post(reverse('maestro:gestor_bolsa_laboral_publicar', args=[publicacion.pk]))
        publicacion.refresh_from_db()
        self.assertEqual(publicacion.estado, PublicacionBolsaLaboral.ESTADO_PUBLICADA)

    def test_reenvio_manual_marca_pendiente_y_bloquea_bolsa(self) -> None:
        self._completar_encuesta()
        self.client.force_login(self.gestor)
        self.client.post(
            reverse('maestro:gestor_encuesta_reporte_completados_reenvio', args=[self.encuesta.pk]),
            {'egresado_ids': [str(self.egresado.pk)]},
        )
        self.assertTrue(
            ObligacionReenvioEncuesta.objects.filter(
                encuesta=self.encuesta,
                egresado=self.egresado,
                activa=True,
            ).exists()
        )
        lista = self.client.get(reverse('maestro:egresado_encuestas_lista'))
        self.assertContains(lista, 'Reenvío pendiente')
        bolsa = self.client.get(reverse('maestro:egresado_bolsa_laboral_lista'))
        self.assertFalse(bolsa.context['al_dia'])

    def test_egresado_reenvia_y_cumple_obligacion(self) -> None:
        self._completar_encuesta()
        ObligacionReenvioEncuesta.objects.create(
            encuesta=self.encuesta,
            egresado=self.egresado,
            origen=ObligacionReenvioEncuesta.ORIGEN_MANUAL,
            solicitado_por=self.gestor,
        )
        response = self.client.post(
            self.url_encuesta,
            {f'pregunta_{self.pregunta.pk}': str(self.opcion_b.pk)},
        )
        self.assertEqual(response.status_code, 302)
        obligacion = ObligacionReenvioEncuesta.objects.get(
            encuesta=self.encuesta,
            egresado=self.egresado,
        )
        self.assertIsNotNone(obligacion.cumplida_en)
        self.assertFalse(obligacion.activa)
        evento = EventoAuditoriaEncuesta.objects.filter(
            tipo=EventoAuditoriaEncuesta.TIPO_REENVIO,
        ).get()
        self.assertEqual(evento.cambios[0]['despues'], 'Desempleado')
        bolsa = self.client.get(reverse('maestro:egresado_bolsa_laboral_lista'))
        self.assertTrue(bolsa.context['al_dia'])

    def test_reenvio_por_criterios(self) -> None:
        self._completar_encuesta()
        self.client.force_login(self.gestor)
        response = self.client.post(
            reverse('maestro:gestor_encuesta_reenvio', args=[self.encuesta.pk]),
            {
                'accion': 'aplicar',
                'escuela': 'INGENIERÍA DE SISTEMAS',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            ObligacionReenvioEncuesta.objects.filter(
                encuesta=self.encuesta,
                origen=ObligacionReenvioEncuesta.ORIGEN_CRITERIO,
            ).count(),
            1,
        )

    def test_reporte_pendientes_incluye_reenvio(self) -> None:
        self._completar_encuesta()
        ObligacionReenvioEncuesta.objects.create(
            encuesta=self.encuesta,
            egresado=self.egresado,
            origen=ObligacionReenvioEncuesta.ORIGEN_MANUAL,
        )
        self.client.force_login(self.gestor)
        pendientes = self.client.get(
            reverse('maestro:gestor_encuesta_reporte_pendientes', args=[self.encuesta.pk]),
        )
        self.assertEqual(pendientes.status_code, 200)
        self.assertContains(pendientes, '66666666')


class LicenciamientoExcelTests(SimpleTestCase):
    def test_helpers_formato_excel(self) -> None:
        from datetime import datetime

        from .licenciamiento import (
            HEADERS,
            filas_a_workbook,
            _fmt_fecha,
            _map_sexo,
            _periodo,
        )

        self.assertEqual(len(HEADERS), 17)
        self.assertEqual(_map_sexo(1), 'MASCULINO')
        self.assertEqual(_map_sexo(2), 'FEMENINO')
        self.assertEqual(_periodo(2026, 1), '2026 - I')
        self.assertEqual(_fmt_fecha(datetime(2026, 7, 24)), '24-07-2026')
        wb = filas_a_workbook(
            [
                {
                    **{h: '' for h in HEADERS},
                    'APELLIDO PATERNO': 'PEREZ',
                    'NOMBRES': 'ANA',
                    'N° DE DOCUMENTO DE IDENTIDAD': '12345678',
                }
            ]
        )
        ws = wb.active
        self.assertEqual([c.value for c in ws[1]], list(HEADERS))
        self.assertEqual(ws['A2'].value, 'PEREZ')


class IndicadoresInstitucionalesTests(TestCase):
    def setUp(self) -> None:
        User = get_user_model()
        self.gestor = User.objects.create_user(
            username='gestor_ind_inst',
            password='Gestor123!',
        )
        self.escuela = User.objects.create_user(
            username='escuela_ind_inst',
            password='Gestor123!',
            es_usuario_escuela=True,
        )
        self.encuesta = Encuesta.objects.create(
            titulo='Encuesta indicadores test',
            estado=Encuesta.ESTADO_PUBLICADA,
            nivel=Encuesta.NIVEL_PREGRADO,
        )
        self.pregunta = Pregunta.objects.create(
            encuesta=self.encuesta,
            titulo='¿Qué tan satisfecho está con la formación?',
            tipo=Pregunta.TIPO_SELECCION_UNICA,
            orden=1,
            obligatoria=True,
        )
        self.op_pos = OpcionPregunta.objects.create(
            pregunta=self.pregunta, texto='Muy satisfecho', orden=1
        )
        self.op_neg = OpcionPregunta.objects.create(
            pregunta=self.pregunta, texto='Insatisfecho', orden=2
        )
        self.op_na = OpcionPregunta.objects.create(
            pregunta=self.pregunta, texto='No aplica', orden=3
        )
        eg1 = Egresado.objects.create(
            dni='11110001',
            codigo='EG001',
            apellido_paterno='A',
            apellido_materno='B',
            nombres='Uno',
            facultad='Ingenieria',
            escuela='INGENIERÍA DE SISTEMAS',
            anio_egreso=2020,
        )
        eg2 = Egresado.objects.create(
            dni='11110002',
            codigo='EG002',
            apellido_paterno='C',
            apellido_materno='D',
            nombres='Dos',
            facultad='Ingenieria',
            escuela='INGENIERÍA DE SISTEMAS',
            anio_egreso=2021,
        )
        eg3 = Egresado.objects.create(
            dni='11110003',
            codigo='EG003',
            apellido_paterno='E',
            apellido_materno='F',
            nombres='Tres',
            facultad='Ingenieria',
            escuela='INGENIERÍA CIVIL',
            anio_egreso=2020,
        )
        for eg, op in ((eg1, self.op_pos), (eg2, self.op_neg), (eg3, self.op_na)):
            resp = RespuestaEncuesta.objects.create(encuesta=self.encuesta, egresado=eg)
            RespuestaPregunta.objects.create(
                respuesta_encuesta=resp,
                pregunta=self.pregunta,
                opcion=op,
            )
        self.indicador = IndicadorInstitucional.objects.create(
            codigo='ID20',
            nombre='Satisfacción formación',
            tipo=IndicadorInstitucional.TIPO_PORCENTAJE_ENCUESTA,
            excluir_no_aplica=True,
        )
        IndicadorFuenteEncuesta.objects.create(
            indicador=self.indicador,
            encuesta=self.encuesta,
            pregunta=self.pregunta,
        )
        self.indicador.opciones_positivas.add(self.op_pos)

    def test_porcentaje_encuesta_excluye_no_aplica(self) -> None:
        from .indicadores_institucionales import calcular_indicador
        from .reportes_filtros import ReporteFiltros

        r = calcular_indicador(self.indicador, ReporteFiltros())
        self.assertEqual(r.denominador, 2)
        self.assertEqual(r.numerador, 1)
        self.assertEqual(r.valor, 50.0)
        self.assertEqual(len(r.desglose), 1)

    def test_sql_tiempo_egreso_titulo_mock(self) -> None:
        from .indicadores_institucionales import calcular_indicador
        from .reportes_filtros import ReporteFiltros

        ind = IndicadorInstitucional.objects.create(
            codigo='ID25',
            nombre='Tiempo egreso título',
            tipo=IndicadorInstitucional.TIPO_TIEMPO_EGRESO_TITULO,
        )
        alumnos = [
            {'codigo': 'A1', 'anio_egreso': 2018},
            {'codigo': 'A2', 'anio_egreso': 2019},
        ]
        titulos = {'a1': 2020, 'a2': 2020}
        with patch(
            'maestro.indicadores_institucionales._listar_alumnos_anio_egreso',
            return_value=alumnos,
        ), patch(
            'maestro.indicadores_institucionales._fechas_titulo_por_codigo',
            return_value=titulos,
        ):
            r = calcular_indicador(ind, ReporteFiltros())
        self.assertEqual(r.unidad, 'años')
        self.assertEqual(r.valor, 1.5)
        self.assertEqual(r.numerador, 2)

    def test_sql_pct_titulo_2_anios_mock(self) -> None:
        from .indicadores_institucionales import calcular_indicador
        from .reportes_filtros import ReporteFiltros

        ind = IndicadorInstitucional.objects.create(
            codigo='ID28',
            nombre='Pct título 2 años',
            tipo=IndicadorInstitucional.TIPO_PCT_TITULO_2_ANIOS,
        )
        alumnos = [
            {'codigo': 'B1', 'anio_egreso': 2018},
            {'codigo': 'B2', 'anio_egreso': 2018},
            {'codigo': 'B3', 'anio_egreso': 2018},
        ]
        titulos = {'b1': 2019, 'b2': 2021, 'b3': 2022}
        with patch(
            'maestro.indicadores_institucionales._listar_alumnos_anio_egreso',
            return_value=alumnos,
        ), patch(
            'maestro.indicadores_institucionales._fechas_titulo_por_codigo',
            return_value=titulos,
        ):
            r = calcular_indicador(ind, ReporteFiltros())
        # b1 en plazo, b2 en plazo (=+3? 2018+2=2020, 2021 > 2020 fuera), b3 fuera
        # b2: 2021 <= 2020? No. So only b1
        self.assertEqual(r.numerador, 1)
        self.assertEqual(r.denominador, 3)
        self.assertEqual(r.valor, round(100 / 3, 2))

    def test_lista_y_detalle_gestor(self) -> None:
        self.client.force_login(self.gestor)
        lista = self.client.get(reverse('maestro:gestor_indicadores_institucionales'))
        self.assertEqual(lista.status_code, 200)
        self.assertContains(lista, 'ID20')
        detalle = self.client.get(
            reverse('maestro:gestor_indicador_institucional_detalle', args=[self.indicador.pk])
        )
        self.assertEqual(detalle.status_code, 200)
        self.assertContains(detalle, '50')

    def test_escuela_solo_lectura(self) -> None:
        self.client.force_login(self.escuela)
        lista = self.client.get(reverse('maestro:gestor_indicadores_institucionales'))
        self.assertEqual(lista.status_code, 200)
        crear = self.client.get(reverse('maestro:gestor_indicador_institucional_crear'))
        self.assertEqual(crear.status_code, 404)
        detalle = self.client.get(
            reverse('maestro:gestor_indicador_institucional_detalle', args=[self.indicador.pk])
        )
        self.assertEqual(detalle.status_code, 200)

    def test_tablero_kpi_y_excel(self) -> None:
        tablero = TableroIndicadores.objects.create(nombre='Tablero test')
        TableroIndicadorItem.objects.create(
            tablero=tablero, indicador=self.indicador, orden=1
        )
        self.client.force_login(self.gestor)
        detalle = self.client.get(
            reverse('maestro:gestor_tablero_indicadores_detalle', args=[tablero.pk])
        )
        self.assertEqual(detalle.status_code, 200)
        self.assertContains(detalle, 'Satisfacción formación')
        excel = self.client.get(
            reverse('maestro:gestor_tablero_indicadores_excel', args=[tablero.pk])
        )
        self.assertEqual(excel.status_code, 200)
        self.assertIn(
            'spreadsheet',
            excel.get('Content-Type', '') + excel.get('Content-Disposition', ''),
        )


class EncuestasEmpleadorTests(TestCase):
    def setUp(self) -> None:
        self.gestor = get_user_model().objects.create_user(
            username='gestor_emp',
            password='Gestor123!',
        )
        self.encuesta = Encuesta.objects.create(
            titulo='Satisfaccion empleadores',
            descripcion='Opinion de contratantes',
            destino=Encuesta.DESTINO_EMPLEADOR,
            creado_por=self.gestor,
            es_obligatoria=False,
        )
        self.pregunta_dni = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=1,
            titulo='DNI del empleador',
            tipo=Pregunta.TIPO_TEXTO_CORTO,
            texto_maximo=12,
            obligatoria=True,
            es_validador=True,
        )
        self.pregunta_nombre = Pregunta.objects.create(
            encuesta=self.encuesta,
            orden=2,
            titulo='Nombres y apellidos',
            tipo=Pregunta.TIPO_TEXTO_CORTO,
            texto_maximo=120,
            obligatoria=True,
        )

    def test_lista_egresado_no_incluye_empleador(self) -> None:
        Encuesta.objects.create(
            titulo='Solo egresados',
            destino=Encuesta.DESTINO_EGRESADO,
            creado_por=self.gestor,
        )
        self.client.force_login(self.gestor)
        resp = self.client.get(reverse('maestro:gestor_encuestas_lista'))
        self.assertEqual(resp.status_code, 200)
        titulos = [e.titulo for e in resp.context['encuestas']]
        self.assertIn('Solo egresados', titulos)
        self.assertNotIn('Satisfaccion empleadores', titulos)

    def test_publicar_genera_token_y_exige_validador(self) -> None:
        self.client.force_login(self.gestor)
        Pregunta.objects.filter(pk=self.pregunta_dni.pk).update(es_validador=False)
        self.client.post(
            reverse('maestro:gestor_encuesta_empleador_publicar', args=[self.encuesta.pk])
        )
        self.encuesta.refresh_from_db()
        self.assertEqual(self.encuesta.estado, Encuesta.ESTADO_BORRADOR)
        self.assertIsNone(self.encuesta.enlace_publico_token)

        Pregunta.objects.filter(pk=self.pregunta_dni.pk).update(es_validador=True)
        resp = self.client.post(
            reverse('maestro:gestor_encuesta_empleador_publicar', args=[self.encuesta.pk])
        )
        self.assertEqual(resp.status_code, 302)
        self.encuesta.refresh_from_db()
        self.assertEqual(self.encuesta.estado, Encuesta.ESTADO_PUBLICADA)
        self.assertIsNotNone(self.encuesta.enlace_publico_token)

    def test_anti_duplicado_dni_y_dni_distinto_ok(self) -> None:
        self.encuesta.estado = Encuesta.ESTADO_PUBLICADA
        self.encuesta.save(update_fields=['estado'])
        self.encuesta.asegurar_enlace_publico()
        url = reverse(
            'maestro:empleador_encuesta_responder',
            kwargs={'token': self.encuesta.enlace_publico_token},
        )
        post = {
            f'pregunta_{self.pregunta_dni.pk}': '01-2345678',
            f'pregunta_{self.pregunta_nombre.pk}': 'Ana Perez',
        }
        r1 = self.client.post(url, post)
        self.assertEqual(r1.status_code, 200)
        self.assertContains(r1, 'Gracias')
        self.assertEqual(
            RespuestaEncuesta.objects.filter(encuesta=self.encuesta).count(),
            1,
        )
        self.assertEqual(
            RespuestaEncuesta.objects.get(encuesta=self.encuesta).valor_validador,
            '012345678',
        )

        r2 = self.client.post(url, post)
        self.assertEqual(r2.status_code, 200)
        self.assertContains(r2, 'Ya registramos una respuesta')
        self.assertEqual(
            RespuestaEncuesta.objects.filter(encuesta=self.encuesta).count(),
            1,
        )

        post2 = {
            f'pregunta_{self.pregunta_dni.pk}': '87654321',
            f'pregunta_{self.pregunta_nombre.pk}': 'Luis Gomez',
        }
        r3 = self.client.post(url, post2)
        self.assertContains(r3, 'Gracias')
        self.assertEqual(
            RespuestaEncuesta.objects.filter(encuesta=self.encuesta).count(),
            2,
        )

    def test_encuesta_egresado_sigue_exigiendo_egresado(self) -> None:
        encuesta = Encuesta.objects.create(
            titulo='Egresado clasica',
            destino=Encuesta.DESTINO_EGRESADO,
            estado=Encuesta.ESTADO_PUBLICADA,
            creado_por=self.gestor,
        )
        eg = Egresado.objects.create(
            dni='11112222',
            apellido_paterno='Test',
            nombres='Uno',
            codigo='C99',
        )
        resp = RespuestaEncuesta.objects.create(encuesta=encuesta, egresado=eg)
        self.assertEqual(resp.egresado_id, eg.pk)
        self.assertIsNone(resp.valor_validador)
        self.assertIsNone(encuesta.enlace_publico_token)

    def test_reporte_excel_empleador(self) -> None:
        self.encuesta.estado = Encuesta.ESTADO_PUBLICADA
        self.encuesta.save(update_fields=['estado'])
        self.encuesta.asegurar_enlace_publico()
        from .encuesta_empleador import validar_y_guardar_respuesta_empleador

        ok, errs = validar_y_guardar_respuesta_empleador(
            self.encuesta,
            {
                f'pregunta_{self.pregunta_dni.pk}': '99998888',
                f'pregunta_{self.pregunta_nombre.pk}': 'Empresa SA',
            },
        )
        self.assertTrue(ok)
        self.assertEqual(errs, {})
        self.client.force_login(self.gestor)
        excel = self.client.get(
            reverse('maestro:gestor_encuesta_empleador_reporte_excel', args=[self.encuesta.pk])
        )
        self.assertEqual(excel.status_code, 200)
        self.assertIn('spreadsheet', excel['Content-Type'])
        reporte = self.client.get(
            reverse('maestro:gestor_encuesta_empleador_reporte', args=[self.encuesta.pk])
        )
        self.assertEqual(reporte.status_code, 200)
        self.assertContains(reporte, '1 respuesta')
