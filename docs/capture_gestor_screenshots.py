"""Captura pantallas del portal gestor para docs/manual-gestor.md."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'egresados.settings')

import django

django.setup()

from maestro.models import Encuesta, EventoAuditoriaEncuesta  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

BASE = 'http://127.0.0.1:8000'
OUT = ROOT / 'docs' / 'img' / 'gestor'
USERNAME = 'gestor'
PASSWORD = 'Gestor123!'


def main() -> None:
    pub = Encuesta.objects.filter(estado=Encuesta.ESTADO_PUBLICADA).order_by('-pk').first()
    bor = Encuesta.objects.filter(estado=Encuesta.ESTADO_BORRADOR).order_by('-pk').first()
    evento = EventoAuditoriaEncuesta.objects.select_related('egresado').order_by('-pk').first()
    if not pub or not bor or not evento:
        raise SystemExit('Faltan datos demo: encuesta publicada, borrador y evento de auditoría.')

    dni = evento.egresado.dni
    OUT.mkdir(parents=True, exist_ok=True)

    authenticated_pages = [
        ('02-panel-inicio.png', f'{BASE}/gestores/panel/'),
        ('03-consulta-alumnos.png', f'{BASE}/gestores/alumnos/?dni={dni}'),
        ('04-encuestas-lista.png', f'{BASE}/gestores/encuestas/'),
        ('05-encuesta-detalle.png', f'{BASE}/gestores/encuestas/{pub.pk}/'),
        ('06-encuesta-editar.png', f'{BASE}/gestores/encuestas/{bor.pk}/editar/'),
        ('07-encuesta-publicar.png', f'{BASE}/gestores/encuestas/{bor.pk}/publicar/'),
        ('08-reporte-pregunta.png', f'{BASE}/gestores/encuestas/{pub.pk}/reporte/'),
        ('09-reporte-completados.png', f'{BASE}/gestores/encuestas/{pub.pk}/reporte/completados/'),
        ('10-auditoria.png', f'{BASE}/gestores/auditoria/?dni={dni}'),
        ('11-auditoria-detalle.png', f'{BASE}/gestores/auditoria/{evento.pk}/'),
        ('12-bolsa-lista.png', f'{BASE}/gestores/bolsa-laboral/'),
        ('13-bolsa-form.png', f'{BASE}/gestores/bolsa-laboral/nueva/'),
        ('14-usuarios-egresados.png', f'{BASE}/gestores/usuarios-egresados/'),
        ('15-config-login.png', f'{BASE}/gestores/configuracion/login-egresado/'),
        ('16-escuelas-sync.png', f'{BASE}/gestores/configuracion/escuelas/'),
        ('17-reenvio.png', f'{BASE}/gestores/encuestas/{pub.pk}/reenvio/'),
    ]

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={'width': 1440, 'height': 900})

        page.goto(f'{BASE}/acceso/gestores/', wait_until='networkidle')
        page.screenshot(path=OUT / '01-login.png', full_page=True)

        page.fill('input[name="username"]', USERNAME)
        page.fill('input[name="password"]', PASSWORD)
        page.click('button[type="submit"]')
        page.wait_for_url('**/gestores/panel/**', timeout=15000)

        for filename, url in authenticated_pages:
            page.goto(url, wait_until='networkidle')
            page.wait_for_timeout(400)
            page.screenshot(path=OUT / filename, full_page=True)
            print(f'OK {filename}')

        browser.close()

    print(f'Capturas guardadas en {OUT}')


if __name__ == '__main__':
    main()
