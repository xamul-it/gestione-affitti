"""Shares as exact fractions (spec §2): parsing, formatting, splitting of amounts."""
from fractions import Fraction


def leggi_frazione(testo: str) -> Fraction:
    """'1/2' → Fraction(1, 2); ValueError on anything else (or a share outside (0, 1])."""
    num, _, den = str(testo).partition("/")
    f = Fraction(int(num), int(den or 1))
    if f <= 0 or f > 1:
        raise ValueError(f"Quota non valida: {testo}")
    return f


def scrivi_frazione(numeratore: int, denominatore: int) -> str:
    return f"{numeratore}/{denominatore}"
