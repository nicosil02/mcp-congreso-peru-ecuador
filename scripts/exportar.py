"""Arma congreso.db.gz, la copia publica que usa el servidor.

    python scripts/exportar.py <carpeta con las bases de origen> <salida.db.gz>

Solo copia lo que se nombra aca: datos de sesiones, proyectos y noticias que ya son publicos.
De la prensa van el titulo y el enlace; el resumen, solo de los canales de la propia Asamblea."""
from __future__ import annotations

import gzip
import html
import re
import shutil
import sqlite3
import sys
from pathlib import Path

DESDE = "2026-07-01"
OFICIALES = ("Portal de la Asamblea Nacional", "Agenda de la Asamblea Nacional", "X - Asamblea Nacional",
             "X - Mishel Mancheno (Pdta. Asamblea)")
ANCLA = re.compile(r"asamblea|legislativ|asamble[ií]sta|proyecto de ley|\bpleno\b", re.I)
ESQUEMA = """
CREATE TABLE noticias (fecha TEXT, titulo TEXT, resumen TEXT, fuente TEXT, oficial INTEGER, url TEXT);
CREATE TABLE sesiones (video_id TEXT PRIMARY KEY, pais TEXT, tipo TEXT, titulo TEXT, fecha TEXT, minutos INTEGER, texto TEXT);
CREATE TABLE agenda (pais TEXT, fecha TEXT, hora TEXT, nombre TEXT, texto TEXT);
CREATE TABLE cambios (pais TEXT, numero TEXT, camara TEXT, titulo TEXT, fecha TEXT, campo TEXT, valor TEXT, url TEXT);
CREATE INDEX i_sesiones ON sesiones (fecha); CREATE INDEX i_agenda ON agenda (fecha); CREATE INDEX i_cambios ON cambios (fecha);
"""


def _limpio(t: str | None) -> str:
    # el resumen de origen puede terminar a mitad de una etiqueta
    return " ".join(html.unescape(re.sub(r"<[^>]*(?:>|$)", " ", t or "")).split())


def _agenda_pleno(texto: str) -> str:
    """Sin portada, indice ni el encabezado que se repite en cada pagina."""
    titulo = r"AGENDA DE LA SESI[OÓ]N DEL PLENO"
    paginas = re.split(titulo, texto, flags=re.I)
    cuerpo = " ".join(paginas[2:] if len(paginas) > 2 else paginas[-1:])
    return " ".join(re.sub(r"\d{1,2} de \w+ de \d{4}|C[AÁ]MARA DE DIPUTADOS[^\n]*|SENADO DE LA REP[UÚ]BLICA[^\n]*|"
                           r"^\s*(\d+|[IVX]+\.)\s*$", " ", cuerpo, flags=re.I | re.M).split())


def exportar(origen: Path, salida: Path) -> dict[str, int]:
    def abrir(nombre: str) -> sqlite3.Connection:
        c = sqlite3.connect(f"file:{(origen / nombre).as_posix()}?mode=ro", uri=True)
        c.row_factory = sqlite3.Row
        return c

    pe, tx, ec = abrir("proyectos.base.db"), abrir("proyectos.transcripciones.db"), abrir("proyectos_ec.db")
    db = salida.with_suffix("")
    db.unlink(missing_ok=True)
    out = sqlite3.connect(db)
    out.executescript(ESQUEMA)

    vistas = set()
    for r in pe.execute("SELECT n.titulo, n.resumen, COALESCE(n.fecha_pub, n.first_seen_at) AS fecha, n.url, f.nombre AS fuente "
                        "FROM noticias n JOIN noticias_fuentes f ON f.id = n.fuente_id WHERE f.pais = 'EC' ORDER BY fecha DESC"):
        resumen, oficial = _limpio(r["resumen"]), r["fuente"] in OFICIALES
        clave = r["titulo"].lower().rsplit(" - ", 1)[0].strip()  # el mismo titular llega por el medio y por Google News
        if clave in vistas or not (oficial or ANCLA.search(f"{r['titulo']} {resumen}")):
            continue
        vistas.add(clave)
        out.execute("INSERT INTO noticias VALUES (?,?,?,?,?,?)",
                    (r["fecha"], r["titulo"], resumen if oficial else "", r["fuente"], oficial, r["url"]))

    for r in tx.execute("SELECT * FROM sesiones_transcripciones WHERE tipo LIKE 'Pleno:%' "
                        "OR (tipo LIKE 'Comision:%' AND tipo NOT LIKE '%Mesa de trabajo%')"):
        out.execute("INSERT INTO sesiones VALUES (?,?,?,?,?,?,?)",
                    (r["video_id"], "EC" if r["tipo"].endswith("(EC)") else "PE", r["tipo"].replace(" (EC)", ""),
                     r["titulo"], r["fecha"], round((r["duracion_seg"] or 0) / 60), r["texto"]))

    for r in pe.execute("SELECT s.fecha, s.hora_inicio, s.nombre_comision, s.camara, group_concat(p.descripcion_texto, char(10)) AS texto "
                        "FROM sesiones s JOIN (SELECT * FROM sesion_agenda_punto ORDER BY orden) p USING (id_sesion) "
                        "WHERE s.fecha >= ? AND upper(coalesce(s.estado, '')) != 'CANCELADA' GROUP BY s.id_sesion", (DESDE,)):
        out.execute("INSERT INTO agenda VALUES ('PE',?,?,?,?)", (r["fecha"], r["hora_inicio"],
                    r["nombre_comision"] + (f" ({r['camara']})" if r["camara"] else ""), r["texto"]))
    for r in pe.execute("SELECT camara, fecha, texto, max(length(texto)) FROM pleno_agenda_pdf "
                        "WHERE upper(pdf_url) LIKE '%AGENDA%' GROUP BY camara, fecha"):
        out.execute("INSERT INTO agenda VALUES ('PE',?,NULL,?,?)",
                    (r["fecha"], f"Pleno ({r['camara'].capitalize()})", _agenda_pleno(r["texto"] or "")))
    for r in ec.execute("SELECT fecha, hora_inicio, nombre_comision, descripcion FROM sesiones_ec "
                        "WHERE fecha >= ? AND coalesce(status, '') != 'CANCELLED' AND trim(coalesce(descripcion, '')) != ''", (DESDE,)):
        out.execute("INSERT INTO agenda VALUES ('EC',?,?,?,?)", (r["fecha"], r["hora_inicio"], r["nombre_comision"], _limpio(r["descripcion"])))

    for r in pe.execute("SELECT p.pley_num, p.cod_tipo_parl, p.titulo, p.url_portal, s.fecha, s.estado, s.comisiones FROM seguimientos s "
                        "JOIN proyectos p USING (per_par_id, cod_tipo_parl, pley_num) WHERE p.per_par_id = 2026"):
        out.execute("INSERT INTO cambios VALUES ('PE',?,?,?,?,'estado',?,?)", (r["pley_num"], r["cod_tipo_parl"], r["titulo"],
                    (r["fecha"] or "")[:10], f"{r['estado']} {r['comisiones'] or ''}".strip(), r["url_portal"]))
    for r in ec.execute("SELECT h.n_tramite, p.titulo, p.url_portal, h.campo, h.valor_despues, h.changed_at FROM historial_cambios h "
                        "JOIN proyectos p USING (n_tramite) WHERE h.campo IN ('estado', 'comision_asignada')"):
        out.execute("INSERT INTO cambios VALUES ('EC',?,NULL,?,?,?,?,?)", (r["n_tramite"], r["titulo"], (r["changed_at"] or "")[:10],
                    "comision" if r["campo"] == "comision_asignada" else "estado", r["valor_despues"], r["url_portal"]))
    out.commit()
    out.execute("VACUUM")
    n = {t: out.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("noticias", "sesiones", "agenda", "cambios")}
    out.close()
    if not all(n.values()):
        raise SystemExit(f"Una tabla salio vacia, no se publica: {n}")
    with open(db, "rb") as f, gzip.open(salida, "wb", 6) as g:
        shutil.copyfileobj(f, g)
    return n


if __name__ == "__main__":
    print(exportar(Path(sys.argv[1]), Path(sys.argv[2])))
