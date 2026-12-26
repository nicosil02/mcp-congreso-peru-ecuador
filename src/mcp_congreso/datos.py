"""Noticias, transcripciones, agenda y cambios: la copia publica que se actualiza cada seis horas
(ver scripts/exportar.py). Se baja a la carpeta de cache y se renueva si tiene mas de seis horas."""
from __future__ import annotations

import gzip
import os
import re
import shutil
import sqlite3
import threading
import time
import urllib.request
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from mcp_congreso.texto import plano

URL = "https://github.com/nicosil02/mcp-congreso-peru-ecuador/releases/download/datos/congreso.db.gz"
CACHE = Path.home() / ".cache" / "mcp_congreso"
_FRESCO = 6 * 3600
_lock = threading.Lock()
_LIMA = timezone(timedelta(hours=-5))
# "informe" o "aprobo" en una noticia posterior al portal es senal de que el tramite avanzo
_RE_TRAMITE = re.compile(r"informe|primer debate|segundo debate|comisi[oó]n|aprob|tramit|avoc|calific|dictamen|pleno", re.I)


def _ruta() -> Path:
    """La copia mas nueva. Cada bajada usa un nombre propio: Windows no deja pisar un archivo abierto."""
    with _lock:
        CACHE.mkdir(parents=True, exist_ok=True)
        copias = sorted(CACHE.glob("congreso.*.db"), key=lambda f: f.stat().st_mtime, reverse=True)
        if copias and time.time() - copias[0].stat().st_mtime < _FRESCO:
            return copias[0]
        gz = CACHE / f"bajando.{os.getpid()}.gz"
        nueva = CACHE / f"congreso.{time.time_ns()}.db"
        try:
            with urllib.request.urlopen(URL, timeout=60) as r, open(gz, "wb") as s:
                shutil.copyfileobj(r, s)
            with gzip.open(gz) as f, open(nueva.with_suffix(".tmp"), "wb") as s:
                shutil.copyfileobj(f, s)
            nueva.with_suffix(".tmp").replace(nueva)
        except (OSError, EOFError):
            nueva.with_suffix(".tmp").unlink(missing_ok=True)
            if copias:  # sin red: sirve la anterior
                return copias[0]
            raise
        finally:
            gz.unlink(missing_ok=True)
        for vieja in copias:
            try:
                vieja.unlink()
            except OSError:
                pass
        return nueva


@contextmanager
def conexion():
    c = sqlite3.connect(f"file:{_ruta().as_posix()}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    try:
        yield c
    finally:
        c.close()


def hoy() -> date:
    return datetime.now(_LIMA).date()


def extractos(texto: str | None, frase: str, maximo: int, ancho: int = 400) -> list[str]:
    """Hasta `maximo` tramos de `texto` alrededor de `frase` (sin importar tildes ni mayusculas)."""
    t, p, q = texto or "", plano(texto), plano(frase)
    out, i = [], p.find(q) if q else -1
    while i >= 0 and len(out) < maximo:
        out.append("..." + t[max(0, i - ancho):i + len(q) + ancho] + "...")
        i = p.find(q, i + len(q) + ancho)
    return out


# palabras de cualquier titulo de ley: no distinguen un proyecto de otro
_GENERICAS = set("proyecto proyectos organica organico reformatoria reformatorio reforma reformas codigo ecuador "
                 "ecuatoriano ecuatoriana republica nacional para sobre entre desde general libro integral derecho "
                 "derechos proteccion fortalecer fortalecimiento garantizar regular establecer personas mediante "
                 "ley leyes".split())




def url_video(video_id: str) -> str:
    return (f"https://www.facebook.com/watch/?v={video_id[3:]}" if video_id.startswith("fb_")
            else f"https://www.youtube.com/watch?v={video_id}")


def noticias_ec(conn: sqlite3.Connection, texto: str = "", desde: str | None = None, hasta: str | None = None,
                limite: int = 20) -> list[dict]:
    """Noticias sobre la Asamblea con todas las palabras de `texto`, las mas recientes primero."""
    palabras, out = plano(texto).split(), []
    for r in conn.execute("SELECT * FROM noticias WHERE substr(fecha, 1, 10) BETWEEN ? AND ? ORDER BY fecha DESC",
                          (desde or "0000", hasta or "9999")):
        if all(p in plano(f"{r['titulo']} {r['resumen']}") for p in palabras):
            out.append({**dict(r), "oficial": bool(r["oficial"])})
            if len(out) >= limite:
                break
    return out


def _claves(titulo: str) -> list[str]:
    return list(dict.fromkeys(w for w in re.findall(r"[a-zñ]{5,}", plano(titulo)) if w not in _GENERICAS))


def vinculo(texto: str, p: dict) -> dict | None:
    """Relacion de `texto` con el proyecto `p` (numero, titulo, proponente, comision). "seguro" solo
    si nombra el tramite, o si trae el titulo entero y a su proponente. Las reformas a un mismo
    codigo se llaman casi igual, asi que por parecido nunca pasa de "posible"."""
    t = " ".join(plano(texto).split())
    if re.search(rf"\b{re.escape(plano(p['numero']))}\b", t):
        return {"vinculo": "seguro", "por": ["número de trámite"]}
    titulo = " ".join(plano(p["titulo"]).split())
    por, claves = [], _claves(titulo)
    entero = len(titulo.split()) >= 8 and titulo.removeprefix("proyecto de ") in t
    codigo = re.search(r"codigo (?:organico )?(?:de (?:la |el )?)?([a-zñ]{5,})", titulo)
    hay = [c for c in claves if c in t]
    if entero:
        por.append("título completo")
    elif len(claves) >= 2 and len(hay) >= max(2, 0.6 * len(claves)):
        por.append("palabras del título: " + ", ".join(hay[:6]))
    elif codigo and re.search(rf"codigo (?:organico )?(?:de (?:la |el )?)?{codigo[1]}\b", t):
        por.append(f"nombra el código ({codigo[1]})")
    else:
        return None
    nombre = plano(p.get("proponente")).split()  # "APELLIDO APELLIDO NOMBRE NOMBRE"
    autor = len(nombre) >= 3 and nombre[0] in t and any(re.search(rf"\b{re.escape(n)}\b", t) for n in nombre[2:])
    if autor:
        por.append("proponente")
    com = _claves((p.get("comision") or "").replace("No Asignada", ""))
    if com and sum(c in t for c in com) >= min(2, len(com)):
        por.append("comisión")
    return {"vinculo": "seguro" if entero and autor else "posible", "por": por}


def seguimiento_ec(conn: sqlite3.Connection, p: dict, limite: int = 8) -> dict:
    """Noticias y sesiones transcritas ligadas a un proyecto de expediente_ec, y un aviso si son
    posteriores a lo ultimo que muestra el portal. No cambia la fase."""
    noticias = []
    for n in noticias_ec(conn, desde=p["fecha"], limite=10**6):
        v = vinculo(f"{n['titulo']} {n['resumen']}", p)
        if v:
            noticias.append({**v, **{k: n[k] for k in ("fecha", "titulo", "fuente", "oficial", "url")}})
    noticias.sort(key=lambda n: (n["vinculo"] == "seguro", n["fecha"]), reverse=True)

    sesiones, claves = [], sorted(_claves(p["titulo"]), key=len, reverse=True)
    if claves:
        # LIKE descarta rapido (son 70 MB de texto); "_" en las vocales cubre las tildes
        como = "%" + re.sub(r"[aeioun]", "_", claves[0]) + "%"
        for r in conn.execute(
                "SELECT video_id, tipo, titulo, fecha, texto FROM sesiones WHERE pais = 'EC' "
                "AND fecha >= ? AND texto LIKE ? ORDER BY fecha DESC", (p["fecha"], como)):
            mejor, puntos = None, 0
            for e in extractos(r["texto"], claves[0], 200, ancho=250):
                v = vinculo(e, p)
                if v:
                    puntaje = 10 * (v["vinculo"] == "seguro") + len(v["por"])
                    if puntaje > puntos:
                        mejor, puntos = {**v, "extracto": " ".join(e.split())}, puntaje
            if mejor:
                sesiones.append({**mejor, "fecha": r["fecha"], "sesion": r["tipo"], "titulo": r["titulo"],
                                 "video_id": r["video_id"], "url": url_video(r["video_id"])})
    sesiones.sort(key=lambda s: (s["vinculo"] == "seguro", s["fecha"]), reverse=True)

    ultimo = max([p["fecha"]] + [d.get("fecha") or "" for d in p["documentos"]])
    despues = ([n for n in noticias if n["fecha"][:10] > ultimo and _RE_TRAMITE.search(n["titulo"])]
               + [s for s in sesiones if s["fecha"] > ultimo])
    out = {"ultimo_movimiento_portal": ultimo, "noticias": noticias[:limite], "sesiones": sesiones[:limite],
           "total_noticias": len(noticias), "total_sesiones": len(sesiones)}
    if despues:
        seguro = any(x["vinculo"] == "seguro" for x in despues)
        out["aviso"] = (f"El portal {'está' if seguro else 'puede estar'} atrasado: su último movimiento es del {ultimo} "
                        f"y hay {len(despues)} noticias o sesiones posteriores"
                        f"{'' if seguro else ', con vínculo solo posible'}. La fase mostrada es la del portal; "
                        "confirma la etapa en esas fuentes.")
    return out


def sesiones(conn: sqlite3.Connection, desde: str, hasta: str, buscar: str | None = None, pais: str | None = None,
             limite: int = 30) -> list[dict]:
    """Sesiones transcritas entre dos fechas. Con `buscar`, solo las que dicen esa frase, con extractos."""
    out = []
    for r in conn.execute("SELECT * FROM sesiones WHERE fecha BETWEEN ? AND ? AND (? IS NULL OR pais = ?) "
                          "ORDER BY fecha DESC, tipo", (desde, hasta, pais, pais)):
        item = {k: r[k] for k in ("video_id", "pais", "tipo", "titulo", "fecha", "minutos")}
        item["url"] = url_video(r["video_id"])
        if buscar:
            item["extractos"] = extractos(r["texto"], buscar, 3)
            if not item["extractos"]:
                continue
        out.append(item)
        if len(out) >= limite:
            break
    return out


def transcripcion(conn: sqlite3.Connection, video_id: str, buscar: str | None = None, desde: int = 0,
                  largo: int = 20000) -> dict:
    r = conn.execute("SELECT titulo, fecha, texto FROM sesiones WHERE video_id = ?", (video_id,)).fetchone()
    if not r:
        return {}
    texto = r["texto"] or ""
    base = {"titulo": r["titulo"], "fecha": r["fecha"], "url": url_video(video_id), "caracteres": len(texto)}
    if buscar:
        return {**base, "extractos": extractos(texto, buscar, 10)}
    fin = desde + largo
    return {**base, "texto": texto[desde:fin], "siguiente": fin if fin < len(texto) else None}


def agenda(conn: sqlite3.Connection, pais: str, desde: str, hasta: str) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM agenda WHERE pais = ? AND fecha BETWEEN ? AND ? ORDER BY fecha, hora",
                                          (pais, desde, hasta))]


def cambios(conn: sqlite3.Connection, pais: str, desde: str, limite: int = 100) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM cambios WHERE pais = ? AND fecha >= ? ORDER BY fecha DESC LIMIT ?",
                                          (pais, desde, limite))]
