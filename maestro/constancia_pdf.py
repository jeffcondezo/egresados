"""Generación del PDF de constancia de egresado (réplica de la plantilla UNHEVAL)."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Optional

import qrcode
from django.conf import settings
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .constancia_egresado import ContextoConstancia

PAGE_W, PAGE_H = A4  # 595.27 x 841.89 pt

NAVY = colors.HexColor('#14366E')
BLUE_LINE = colors.HexColor('#2F5AA8')
TEXT_DARK = colors.HexColor('#1F2933')

IMG_DIR = Path(settings.BASE_DIR) / 'maestro' / 'static' / 'maestro' / 'img'
LOGO_IZQUIERDO = IMG_DIR / 'logo_izquierdo.jpg'
LOGO_DERECHO = IMG_DIR / 'logo_derecho.jpg'


def _image_reader(path: Path) -> Optional[ImageReader]:
    if path.is_file():
        return ImageReader(str(path))
    return None


def _watermark_reader(path: Path, opacidad: float = 0.10) -> Optional[ImageReader]:
    if not path.is_file():
        return None
    original = PILImage.open(path).convert('RGB')
    blanco = PILImage.new('RGB', original.size, (255, 255, 255))
    desvanecida = PILImage.blend(blanco, original, opacidad)
    buffer = io.BytesIO()
    desvanecida.save(buffer, format='PNG')
    buffer.seek(0)
    return ImageReader(buffer)


def _qr_reader(url_verificacion: str) -> ImageReader:
    qr = qrcode.QRCode(version=1, box_size=10, border=1)
    qr.add_data(url_verificacion)
    qr.make(fit=True)
    imagen = qr.make_image(fill_color='black', back_color='white').convert('RGB')
    buffer = io.BytesIO()
    imagen.save(buffer, format='PNG')
    buffer.seek(0)
    return ImageReader(buffer)


def _top(y_top: float) -> float:
    """Convierte una coordenada superior (origen arriba) a coordenada ReportLab."""
    return PAGE_H - y_top


def _draw_text(c, x, y_top, texto, font, size, color, size_baseline=None):
    c.setFont(font, size)
    c.setFillColor(color)
    baseline = size_baseline if size_baseline is not None else size
    c.drawString(x, _top(y_top) - baseline, texto)


def _wrap_text(c, texto, font, size, max_width):
    palabras = texto.split()
    lineas = []
    actual = ''
    for palabra in palabras:
        prueba = f'{actual} {palabra}'.strip()
        if c.stringWidth(prueba, font, size) <= max_width:
            actual = prueba
        else:
            if actual:
                lineas.append(actual)
            actual = palabra
    if actual:
        lineas.append(actual)
    return lineas


def _draw_justified(c, x, y_top, texto, font, size, max_width, leading, color):
    c.setFillColor(color)
    lineas = _wrap_text(c, texto, font, size, max_width)
    y = y_top
    for indice, linea in enumerate(lineas):
        ultima = indice == len(lineas) - 1
        palabras = linea.split()
        if ultima or len(palabras) == 1:
            _draw_text(c, x, y, linea, font, size, color)
        else:
            ancho_palabras = sum(c.stringWidth(p, font, size) for p in palabras)
            espacio_extra = (max_width - ancho_palabras) / (len(palabras) - 1)
            cursor = x
            c.setFont(font, size)
            for palabra in palabras:
                c.drawString(cursor, _top(y) - size, palabra)
                cursor += c.stringWidth(palabra, font, size) + espacio_extra
        y += leading
    return y


def _draw_borde(c):
    c.setStrokeColor(BLUE_LINE)
    c.setLineWidth(2.2)
    c.rect(22, 22, PAGE_W - 44, PAGE_H - 44)
    c.setLineWidth(0.6)
    c.rect(27, 27, PAGE_W - 54, PAGE_H - 54)


def _draw_encabezado(c):
    logo_izq = _image_reader(LOGO_IZQUIERDO)
    logo_der = _image_reader(LOGO_DERECHO)
    if logo_izq:
        c.drawImage(
            logo_izq, 42, _top(122), width=76, height=76,
            preserveAspectRatio=True, mask='auto',
        )
    if logo_der:
        c.drawImage(
            logo_der, PAGE_W - 42 - 76, _top(122), width=76, height=76,
            preserveAspectRatio=True, mask='auto',
        )

    centro = PAGE_W / 2
    c.setFillColor(NAVY)
    c.setFont('Helvetica-Bold', 15.5)
    c.drawCentredString(centro, _top(41) - 15.5, 'UNIVERSIDAD NACIONAL HERMILIO VALDIZÁN')
    c.setFont('Times-Roman', 12)
    c.drawCentredString(centro, _top(62) - 12, 'DIRECCIÓN DE ASUNTOS Y SERVICIOS ACADÉMICOS')
    c.drawCentredString(centro, _top(78) - 12, 'UNIDAD DE GESTIÓN PEDAGÓGICA')
    c.setFont('Helvetica-BoldOblique', 10.8)
    c.drawCentredString(
        centro, _top(98) - 10.8,
        '"UNIDAD FUNCIONAL DE SEGUIMIENTO AL EGRESADO Y',
    )
    c.drawCentredString(centro, _top(112) - 10.8, 'VINCULACIÓN LABORAL"')

    c.setStrokeColor(BLUE_LINE)
    c.setLineWidth(1.6)
    c.line(40, _top(140), PAGE_W - 40, _top(140))


def _draw_titulo(c):
    centro = PAGE_W / 2
    c.setFillColor(NAVY)
    c.setFont('Helvetica-BoldOblique', 17.5)
    lineas = [
        'CONSTANCIA DE SATISFACCIÓN Y ACTUALIZACIÓN DE',
        'DATOS DEL EGRESADO DE LA UNIVERSIDAD NACIONAL',
        'HERMILIO VALDIZÁN - HUÁNUCO',
    ]
    y = 165
    for linea in lineas:
        c.drawCentredString(centro, _top(y) - 17.5, linea)
        y += 22
    c.setStrokeColor(BLUE_LINE)
    c.setLineWidth(1.6)
    c.line(40, _top(232), PAGE_W - 40, _top(232))


def _draw_campos(c, contexto: ContextoConstancia):
    campos = [
        ('APELLIDOS', contexto.apellidos),
        ('NOMBRES', contexto.nombres),
        ('SEXO', contexto.sexo),
        ('DOCUMENTO DE IDENTIDAD', contexto.dni),
        ('PROGRAMA DE EGRESO', contexto.programa_egreso),
        ('AÑO DE EGRESO', contexto.anio_egreso),
        ('CORREO ELECTRÓNICO', contexto.correo),
        ('DOMICILIO ACTUAL', contexto.domicilio),
        ('TELÉFONO CELULAR', contexto.celular),
        ('ESTADO DE ENCUESTA', contexto.estado_encuesta),
        ('ESTADO DE DATOS', contexto.estado_datos),
    ]
    bullet_x = 40
    label_x = 48
    colon_x = 188
    value_x = 196
    size = 9.8
    y = 349
    step = 22.7
    for etiqueta, valor in campos:
        c.setFillColor(NAVY)
        c.setFont('Helvetica-Bold', 8)
        c.drawString(bullet_x, _top(y) - size, '\u2022')
        _draw_text(c, label_x, y, etiqueta, 'Helvetica-BoldOblique', size, NAVY)
        _draw_text(c, colon_x, y, ':', 'Helvetica-Oblique', size, TEXT_DARK)
        _draw_text(c, value_x, y, str(valor), 'Helvetica-Oblique', size, TEXT_DARK)
        y += step


def generar_constancia_pdf(
    contexto: ContextoConstancia,
    url_verificacion: str,
) -> bytes:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)

    _draw_borde(c)

    watermark = _watermark_reader(LOGO_IZQUIERDO, opacidad=0.10)
    if watermark:
        wm_size = 300
        c.drawImage(
            watermark,
            (PAGE_W - wm_size) / 2,
            (PAGE_H - wm_size) / 2 - 40,
            width=wm_size,
            height=wm_size,
            preserveAspectRatio=True,
            mask='auto',
        )

    _draw_encabezado(c)
    _draw_titulo(c)

    _draw_text(
        c, PAGE_W - 40 - c.stringWidth(contexto.fecha_emision, 'Helvetica', 9.6),
        261, contexto.fecha_emision, 'Helvetica', 9.6, TEXT_DARK,
    )

    nombre_intro = f'{contexto.apellidos}, {contexto.nombres}'
    intro = (
        'La Unidad Funcional de Seguimiento al Egresado y Vinculación Laboral de la '
        'UNHEVAL, da la Constancia de Satisfacción y Actualización de Datos personales, '
        f'académicos y laborales del egresado {nombre_intro}. Algunos datos del egresado:'
    )
    _draw_justified(
        c, 40, 285, intro, 'Helvetica-Oblique', 12,
        max_width=PAGE_W - 80, leading=15, color=TEXT_DARK,
    )

    _draw_campos(c, contexto)

    qr = _qr_reader(url_verificacion)
    qr_size = 92
    c.drawImage(
        qr, PAGE_W - 40 - qr_size, _top(760),
        width=qr_size, height=qr_size, mask='auto',
    )

    c.setStrokeColor(BLUE_LINE)
    c.setLineWidth(0.8)
    c.line(40, _top(800), PAGE_W - 40, _top(800))
    c.setFont('Helvetica-Oblique', 8.2)
    c.setFillColor(TEXT_DARK)
    c.drawCentredString(
        PAGE_W / 2, _top(807) - 8.2,
        '"UNIDAD FUNCIONAL DE SEGUIMIENTO AL EGRESADO Y VINCULACIÓN LABORAL - UNHEVAL"',
    )

    c.showPage()
    c.save()
    return buffer.getvalue()
