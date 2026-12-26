import unicodedata


def plano(t: str | None) -> str:
    """Minusculas y sin tildes."""
    return "".join(c for c in unicodedata.normalize("NFD", (t or "").lower()) if unicodedata.category(c) != "Mn")
