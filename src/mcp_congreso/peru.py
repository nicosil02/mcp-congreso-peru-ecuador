"""Proyectos de ley del Congreso del Peru, en vivo desde su API publico."""
from __future__ import annotations

import threading
import time

from mcp_congreso.api_peru import ApiClient, pdf_url, portal_url
from mcp_congreso.texto import plano

PERIODO = 2026  # 2026-2031, Congreso bicameral
_FRESCO = 1800
_listas: dict[tuple[int, str], tuple[float, list[dict]]] = {}
_lock = threading.Lock()


def _lista(periodo: int, camara: str) -> list[dict]:
    """El listado de una camara, guardado 30 minutos para no cargar el API."""
    with _lock:
        cuando, filas = _listas.get((periodo, camara), (0.0, []))
        if not filas or time.time() - cuando > _FRESCO:
            filas = ApiClient(timeout=30, max_retries=2).list_all_proyectos(periodo, cod_tipo_parl=camara)
            _listas[periodo, camara] = (time.time(), filas)
        return filas


def buscar_pe(texto: str, limite: int = 20) -> list[dict]:
    """Proyectos del periodo actual cuyo titulo o sumilla tiene todas las palabras."""
    palabras, out = plano(texto).split(), []
    for camara in ("D", "S"):
        for p in _lista(PERIODO, camara):
            if all(w in plano(f"{p.get('titulo')} {p.get('sumilla')}") for w in palabras):
                n = p["pleyNum"]
                out.append({"numero": n, "camara": camara, "titulo": p.get("titulo"), "estado": p.get("desEstado"),
                            "fecha": (p.get("fecPresentacion") or "")[:10], "proponente": p.get("desProponente"),
                            "url": portal_url(PERIODO, n, camara)})
    return sorted(out, key=lambda x: x["fecha"], reverse=True)[:limite]


def expediente_pe(numero: int, camara: str = "D", periodo: int = PERIODO) -> dict:
    """Expediente EN VIVO del API del Congreso. {} si no existe."""
    e = ApiClient(timeout=30, max_retries=2).get_expediente(periodo, numero, camara.upper())
    g = e.get("general")
    if not g:
        return {}
    return {
        "general": {k: g.get(k) for k in ("proyectoLey", "titulo", "sumilla", "fecPresentacion",
                                          "desProponente", "desLegis", "desEstado") if g.get(k)},
        "seguimientos": [{"fecha": (s.get("fecha") or "")[:10], "estado": s.get("desEstado"),
                          "comisiones": s.get("desComisiones"), "detalle": s.get("detalle") or None,
                          "archivos": [{"nombre": a.get("descripcion") or a.get("nombreArchivo"),
                                        "url": pdf_url(a["proyectoArchivoId"])}
                                       for a in s.get("archivos") or [] if a.get("proyectoArchivoId")]}
                         for s in e.get("seguimientos") or []],
        "firmantes": [{"nombre": f.get("nombre"), "bancada": f.get("desGpar"),
                       "rol": "autor" if f.get("tipoFirmanteId") == 1 else "coautor"}
                      for f in e.get("firmantes") or []],
        "acumulados": e.get("acumulados") or [],
        "documentos_comision": [{"comision": ec.get("comisionNombre"), "tipo": sub.get("ecSubseccionNombre"),
                                 "fecha": (a.get("fecha") or "")[:10], "documento": a.get("descripcion")}
                                for ec in e.get("estudioComisiones") or []
                                for sub in ec.get("subsecciones") or [] for a in sub.get("adjuntos") or []],
    }
