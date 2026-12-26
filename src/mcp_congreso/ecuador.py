"""Proyectos de ley de la Asamblea Nacional del Ecuador, en vivo desde el API publico de su portal."""
from __future__ import annotations

from datetime import date
from urllib.parse import quote

import requests

_API_EC = "https://leyes.asambleanacional.gob.ec/apiconsulta/api"


def _pedir(ruta: str, **params):
    r = requests.get(f"{_API_EC}/{ruta}", params=params, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    return r.json() or []


def _filtrar(**filtro) -> list[dict]:
    todo = dict(parPresentationDateFrom="1979-01-01", parPresentationDateTo=f"{date.today().year + 1}-12-31",
                parProcedure="", parDescription="", parFase="Todas", parCommission=0, parProposer="", parUnified="false")
    return _pedir("getProjectsByFilter", **{**todo, **filtro})


def buscar_ec(texto: str, limite: int = 20) -> list[dict]:
    """Proyectos cuyo titulo tiene la frase, los mas recientes primero."""
    out = [{"numero": str(p.get("procedure")), "titulo": p.get("description"), "fase": p.get("phaseName"),
            "comision": p.get("meetingGroupName"), "proponente": p.get("proposer"),
            "fecha": (p.get("datePresentation") or "")[:10]} for p in _filtrar(parDescription=texto)]
    return sorted(out, key=lambda x: x["fecha"], reverse=True)[:limite]


def expediente_ec(numero: str) -> list[dict]:
    """Expediente EN VIVO del API publico del portal de la Asamblea (los sistemas 1.0 y 2.0).
    Un tramite puede traer varios proyectos (el original y el unificado). [] si no existe."""
    out = []
    for p in _filtrar(parProcedure=numero):
        if str(p.get("procedure")) != str(numero):
            continue
        if p["system"] == "PPLESS_1":
            docs = [{"fase": d.get("estado"), "archivo": d["nombreArchivo"],
                     "url": "https://publico.asambleanacional.gob.ec/alfresco/d/d/workspace/SpacesStore/"
                            f"{d['url']}/{quote(d['nombreArchivo'])}"}
                    for d in _pedir("getFilesListPpless1", parProcessInstanceId=p["idTracking"])]
        else:
            docs = [{"fase": d.get("phaseName"), "tipo": d.get("documentType"),
                     "fecha": (d.get("filePresentationDate") or "")[:10], "archivo": d["fileName"],
                     "url": "https://proyectosdeley.asambleanacional.gob.ec/fileservice/file/download?fileName="
                            f"{quote(d['fileName'])}&system=ppless&subDirectory={d['url'].strip('/').split('/', 1)[-1]}"}
                    for d in _pedir("getFilesListPpless2", parIdProject=p["idProject"])]
        out.append({"numero": str(numero), "titulo": p.get("description"), "fase": p.get("phaseName"), "comision": p.get("meetingGroupName"),
                    "proponente": p.get("proposer"), "fecha": (p.get("datePresentation") or "")[:10],
                    "retirado": bool(p.get("retired")), "documentos": docs})
    return out
