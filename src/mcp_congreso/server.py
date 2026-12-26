"""MCP server with legislative data from Peru and Ecuador. Read only, no keys needed."""
from __future__ import annotations

from datetime import timedelta

from mcp.server.mcpserver import MCPServer

from mcp_congreso import datos, documentos, ecuador, peru

mcp = MCPServer("congreso")


@mcp.tool()
def search_bills(text: str, country: str = "PE", limit: int = 20) -> list[dict]:
    """Search bills, most recent first. country: PE (Peru, current 2026-2031 term, all the words must
    appear in the title or summary) or EC (Ecuador, the title must contain the phrase). Write `text`
    in Spanish, as the bills are."""
    return ecuador.buscar_ec(text, limit) if country.upper() == "EC" else peru.buscar_pe(text, limit)


@mcp.tool()
def bill_peru(number: int, chamber: str = "D", term: int = peru.PERIODO) -> dict:
    """Live file of a Peruvian bill: summary, status history with PDF links, sponsors with their party,
    merged bills and committee documents. chamber: D (Deputies), S (Senate) or C (single chamber,
    terms before 2026, for example term=2021)."""
    return peru.expediente_pe(number, chamber, term) or {"error": f"Bill {number} ({chamber}) not found in term {term}"}


@mcp.tool()
def bill_ecuador(number: str) -> list[dict] | dict:
    """Live file of an Ecuadorian bill by its procedure number (tramite): stage, committee, sponsor and
    documents. One number can hold several bills, such as the original and the unified text.
    The Assembly portal is often behind the real stage, so `seguimiento` adds the news and transcribed
    sessions that mention the bill. Each link is "seguro" (certain) or "posible" (possible, check it before
    relying on it), and `aviso` appears when they are later than the last movement on the portal."""
    bills = ecuador.expediente_ec(number.strip()) if number.strip() else []
    if not bills:
        return {"error": f"Procedure {number} not found"}
    with datos.conexion() as c:
        for b in bills:
            b["seguimiento"] = datos.seguimiento_ec(c, b)
    return bills


@mcp.tool()
def news_ecuador(text: str = "", since: str | None = None, until: str | None = None, limit: int = 20) -> list[dict]:
    """News about Ecuador's Assembly: its own bulletins and posts (oficial=true) and press headlines. All the
    words in `text` must appear. Dates are YYYY-MM-DD. Not every bulletin is captured, so finding none does
    not prove there is none."""
    with datos.conexion() as c:
        return datos.noticias_ec(c, text, since, until, limit)


@mcp.tool()
def sessions(search: str | None = None, country: str | None = None, since: str | None = None,
             until: str | None = None, limit: int = 30) -> list[dict]:
    """Transcribed floor and committee sessions (from July 2026) of PE or EC, last 30 days by default. With `search`,
    only those where that phrase was said, with excerpts. Transcripts are automatic and may have errors:
    check a quote against the video."""
    with datos.conexion() as c:
        return datos.sesiones(c, since or (datos.hoy() - timedelta(days=30)).isoformat(), until or datos.hoy().isoformat(),
                              search, country and country.upper(), limit)


@mcp.tool()
def transcript(video_id: str, search: str | None = None, start: int = 0, length: int = 20000) -> dict:
    """Text of one session (video_id from `sessions`), or up to 10 excerpts around `search`."""
    with datos.conexion() as c:
        return datos.transcripcion(c, video_id, search, start, length) or {"error": f"No transcript for {video_id}"}


@mcp.tool()
def agenda(country: str = "PE", since: str | None = None, until: str | None = None) -> list[dict]:
    """Agendas of floor and committee sessions between two dates (YYYY-MM-DD, today by default)."""
    day = since or datos.hoy().isoformat()
    with datos.conexion() as c:
        return datos.agenda(c, country.upper(), day, until or day)


@mcp.tool()
def recent_changes(country: str = "PE", since: str | None = None, limit: int = 100) -> list[dict]:
    """Bills that changed stage or committee since a date (YYYY-MM-DD, last 7 days by default)."""
    with datos.conexion() as c:
        return datos.cambios(c, country.upper(), since or (datos.hoy() - timedelta(days=7)).isoformat(), limit)


@mcp.tool()
def read_document(url: str, search: str | None = None, file: str | None = None,
                  start: int = 0, length: int = 20000) -> dict:
    """Text of an official PDF or ZIP from congreso.gob.pe or asambleanacional.gob.ec. With `search`,
    returns excerpts and their page numbers. For a ZIP, `file` picks one PDF. If `paginas_pendientes`
    appears, those scanned pages have not been read yet."""
    return documentos.leer(url, search, file, start, length)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
