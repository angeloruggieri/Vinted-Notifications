"""Prices the way people read them: "31,90 €" in Italian, "€31.90" in English."""

SYMBOLS = {"EUR": "€", "GBP": "£", "USD": "$", "PLN": "zł", "CZK": "Kč", "SEK": "kr", "DKK": "kr",
           "RON": "lei", "HUF": "Ft", "CHF": "CHF"}


def format_money(value, currency, lang="en"):
    """Unknown currencies keep their code; a value that is not a number is shown as stored."""
    if value is None or value == "":
        return ""
    symbol = SYMBOLS.get(currency, currency or "")
    try:
        number = f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return f"{value} {symbol}".strip()
    if lang == "en":
        return f"{symbol}{number}" if symbol in ("€", "£", "$") else f"{number} {symbol}".strip()
    number = number.replace(",", " ").replace(".", ",").replace(" ", ".")
    return f"{number} {symbol}".strip()
