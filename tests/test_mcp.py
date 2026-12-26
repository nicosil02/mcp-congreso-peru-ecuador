import sqlite3

import pytest

from mcp_congreso import datos
from mcp_congreso.api_peru import portal_url
from mcp_congreso.documentos import buscar_en_paginas, leer
from mcp_congreso.server import bill_ecuador, bill_peru, search_bills


P = {"numero": "419069", "titulo": "PROYECTO DE LEY ORGÁNICA REFORMATORIA DEL CÓDIGO ORGÁNICO MONETARIO Y FINANCIERO",
     "proponente": "ALAVA MOREIRA MARIA VANESSA", "comision": "Comisión de Régimen Económico y Tributario",
     "fecha": "2026-09-01", "documentos": []}


@pytest.mark.parametrize("texto, esperado", [
    ("Trámite 419069 pasa al Pleno", "seguro"),
    ("Trámite 4190691 pasa al Pleno", None),
    ("Asamblea aprueba reforma al Código Monetario", "posible"),
    ("Vanessa Álava: Ley Orgánica Reformatoria del Código Orgánico Monetario y Financiero", "seguro"),
    ("El Fondo Monetario Internacional visita Quito", None)])
def test_vinculo(texto, esperado):
    assert (datos.vinculo(texto, P) or {}).get("vinculo") == esperado


def test_avisa_si_el_portal_va_atrasado():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE noticias (fecha, titulo, resumen, fuente, oficial, url)")
    c.execute("CREATE TABLE sesiones (video_id, pais, tipo, titulo, fecha, minutos, texto)")
    assert "aviso" not in datos.seguimiento_ec(c, P)
    c.execute("INSERT INTO noticias VALUES ('2026-10-05', 'Pleno aprobó en primer debate el trámite 419069', '', 'Asamblea', 1, 'u')")
    s = datos.seguimiento_ec(c, P)
    assert "está atrasado" in s["aviso"] and s["noticias"][0]["vinculo"] == "seguro"


def test_buscar_en_paginas():
    pags = ["La biometría no será", "prueba suficiente", "x"]
    r = buscar_en_paginas(pags, "sera PRUEBA", ancho=3)
    assert r[0]["pagina"] == 1 and "será prueba" in r[0]["texto"]
    assert buscar_en_paginas(pags, "suficiente")[0]["pagina"] == 2
    assert buscar_en_paginas(pags, "nada") == []


@pytest.mark.parametrize("url", ["https://example.com/a.pdf", "http://www.congreso.gob.pe/a.pdf",
                                 "https://malasambleanacional.gob.ec/a.pdf"])
def test_solo_sitios_oficiales(url):
    assert "error" in leer(url)


def test_enlace_por_camara():
    assert "/senado/expediente/2026/5" in portal_url(2026, 5, "S")


@pytest.mark.live
def test_peru_en_vivo():
    r = search_bills("inteligencia artificial")
    assert r and "inteligencia" in str(r).lower()
    f = bill_peru(r[0]["numero"], r[0]["camara"])
    assert f["general"]["titulo"] and f["seguimientos"]


@pytest.mark.live
def test_ecuador_en_vivo():
    r = search_bills("inteligencia artificial", "EC")
    assert r
    assert bill_ecuador(r[0]["numero"])[0]["titulo"]
