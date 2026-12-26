# MCP server for Peru's Congress and Ecuador's National Assembly

Connects AI assistants that support MCP to legislative information from Peru and Ecuador: bills, official documents, session transcripts, agendas and news. It is read only and needs no account or API key.

It addresses two practical problems. Many official documents are scans that cannot be searched, so the server reads them with OCR. Ecuador's portal is often behind the real stage of a bill, so the server compares it with the Assembly's own bulletins, the press and what was said in session, and warns when the portal looks out of date.

## Tools

| Tool | What it does | Source |
|---|---|---|
| `search_bills` | Searches bills by words in the title, in Peru (2026-2031 term) or Ecuador | Live |
| `bill_peru` | Status history, sponsors and parties, merged bills and PDF links | Live |
| `bill_ecuador` | Stage, committee, sponsor and documents, plus related news and sessions and a warning if the portal is behind | Live and data copy |
| `read_document` | Reads an official PDF or ZIP, scans included, and finds a phrase with its page number | Live, PaddleOCR |
| `sessions` | Finds floor and committee sessions where a phrase was said, with excerpts and a link to the video | Data copy |
| `transcript` | Returns the text of a session | Data copy |
| `news_ecuador` | Bulletins of the Assembly and press headlines about it | Data copy |
| `agenda` | Agendas of floor and committee sessions | Data copy |
| `recent_changes` | Bills that changed stage or committee since a date | Data copy |

## Install

It needs [uv](https://docs.astral.sh/uv/). The first installation downloads PaddleOCR and takes a few minutes.

```bash
uv tool install --python 3.12 git+https://github.com/nicosil02/mcp-congreso-peru-ecuador
```

Then register the command `mcp-congreso` in the client. In Claude Code:

```bash
claude mcp add congreso -- mcp-congreso
```

In clients configured with a JSON file:

```json
{ "mcpServers": { "congreso": { "command": "mcp-congreso" } } }
```

## Example questions

- Which bills on artificial intelligence are in Peru's Congress, and what stage is each one at?
- What has been said about artificial intelligence in committee this month?
- Is Ecuador's portal up to date on bill 485405?

## How links to a bill are made

News and sessions are linked to an Ecuadorian bill only when there is evidence. A link is `seguro` (certain) if the text gives the procedure number, or the full title together with the sponsor. Anything else that resembles the bill is `posible` (possible) and must be checked, because reforms to the same code have almost identical titles.

## Data copy

A [workflow](.github/workflows/datos.yml) publishes the copy every six hours as a [release](https://github.com/nicosil02/mcp-congreso-peru-ecuador/releases/tag/datos). The server downloads it, about 17 MB, and renews it when it is more than six hours old. It contains public information only. For the press it keeps the headline and the link, not the article.

## Limits

- Searches need Spanish words.
- Transcripts start in July 2026, cover the sessions that could be captured, and are automatic. Quotes must be checked against the video.
- OCR of a long document can take minutes. Unread pages are always listed, and the reading continues in the background.
- This is not an official product of either legislature.

## Tests

```bash
pip install -e ".[test]"
pytest                  # includes live calls to both portals
pytest -m "not live"    # offline
```

## License

MIT
