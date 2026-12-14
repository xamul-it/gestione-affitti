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


# --- shares from the roles of the beni -------------------------------------------------------------

from datetime import date  # noqa: E402
from decimal import ROUND_HALF_UP, Decimal  # noqa: E402
from typing import List, Tuple  # noqa: E402

CENT = Decimal("0.01")


def soggetti_per_natura(ruoli, natura: str) -> list:
    """Who bears the cost / is entitled to the revenue of one bene, by nature of the voce (spec §2)."""
    if natura in ("IMPOSTA_BENE", "RICAVO_GODIMENTO"):
        return list(ruoli.titolari_godimento)
    if natura in ("ORDINARIA", "PICCOLA_MANUTENZIONE"):
        return list(ruoli.conduttori or ruoli.titolari_godimento)
    if natura == "STRAORDINARIA":
        return list(ruoli.proprietari if ruoli.straordinarie_ai_proprietari else ruoli.titolari_godimento)
    return []


def _importo(importo: Decimal, q: Fraction) -> Decimal:
    return (Decimal(q.numerator) * importo / Decimal(q.denominator)).quantize(CENT, ROUND_HALF_UP)


def ripartisci(importo: Decimal, quote: List[Tuple[int, str, Fraction]]) -> List[Tuple[int, str, Fraction, Decimal]]:
    """Amounts to the cent; the rounding rest goes to the largest share (the first one on a tie).
    Shares that do not sum to 1 get their own part only: no rest is made up."""
    righe = [(sid, ruolo, q, _importo(importo, q)) for sid, ruolo, q in quote]
    if not righe:
        return righe
    atteso = _importo(importo, sum((q for _, _, q in quote), Fraction(0)))
    resto = atteso - sum(r[3] for r in righe)
    if resto:
        i = max(range(len(righe)), key=lambda k: (righe[k][2], -k))
        sid, ruolo, q, imp = righe[i]
        righe[i] = (sid, ruolo, q, imp + resto)
    return righe


def quote_partita(db, natura: str, beni: List[Tuple[int, Decimal]], d: date
                  ) -> Tuple[List[Tuple[int, str, Fraction]], bool]:
    """Shares of a partita: for each bene the soggetti of the nature, weighted by the bene's amount.
    The boolean is quote_da_completare (warnings on a bene, nobody, a share unknown, sum ≠ 1)."""
    from immobili.services.ruoli_bene import ruoli_alla_data

    if not beni:
        return [], True
    totale = sum((Decimal(i) for _, i in beni), Decimal(0))
    somme: dict = {}
    da_completare = False
    for bene_id, importo in beni:
        peso = Fraction(Decimal(importo)) / Fraction(totale) if totale else Fraction(1, len(beni))
        ruoli = ruoli_alla_data(db, bene_id, d)
        soggetti = soggetti_per_natura(ruoli, natura)
        if ruoli.avvisi or not soggetti:
            da_completare = True
        for s in soggetti:
            if s.quota_esatta is None:
                da_completare = True
                continue
            chiave = (s.soggetto_id, s.ruolo)
            somme[chiave] = somme.get(chiave, Fraction(0)) + s.quota_esatta * peso
    quote = [(sid, ruolo, q) for (sid, ruolo), q in somme.items()]
    if sum((q for _, _, q in quote), Fraction(0)) != 1:
        da_completare = True
    return quote, da_completare
