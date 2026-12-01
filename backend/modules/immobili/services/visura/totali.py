"""
Check of what was read against the totals the visura declares.

An incomplete reading of fabbricati is an error: importing it would silently
lose units or rights. Terreni are all or none: a wrong count, incomes or
surface leaves them out with a warning, the fabbricati are still imported.
"""
import re
from decimal import Decimal
from typing import Optional, Tuple

from .models import VisuraFormatError, VisuraParsed
from .text import TESTATA_PAGINA, parse_it_decimal, split_lines

_TOTALI_TESTATA = re.compile(r"Totali immobili:((?:,? ?di catasto (?:fabbricati|terreni) \d+)+)")
_TOTALE_FABBRICATI = re.compile(
    r"Totale generale Catasto Fabbricati Totale immobili: (\d+)(?: Rendita: euro ([\d.]+,\d{2}))?"
)
_RENDITA_SINTETICA = re.compile(r"^\s*Totale Generale:.*?Rendita: Euro ([\d.]+,\d{2})", re.M)
_TOTALE_TERRENI = re.compile(
    r"Catasto Terreni Totale immobili: \d+ Reddito dominicale: euro ([\d.]+,\d{2}) "
    r"Reddito agrario: euro ([\d.]+,\d{2}) Superficie: ([\d.]+) m2"
)
_UNITA = re.compile(r"Unità immobiliari n\.\s*(\d+)")


NON_IMPORTATI = "I terreni di questa visura non vengono importati"


def _piano(text: str) -> str:
    righe = (re.sub(r"\s+", " ", riga).strip() for riga in split_lines(text))
    return " ".join(r for r in righe if r and not TESTATA_PAGINA.match(r))


def totali_terreni(text: str) -> Tuple[Optional[Decimal], Optional[Decimal], Optional[int]]:
    """(reddito dominicale, reddito agrario, surface in m²) of all the terreni, from "Totale generale"."""
    piano = _piano(text)
    inizio = piano.rfind("Totale generale")
    m = _TOTALE_TERRENI.search(piano, inizio) if inizio >= 0 else None
    if not m:
        return None, None, None
    return parse_it_decimal(m.group(1)), parse_it_decimal(m.group(2)), int(m.group(3).replace(".", ""))


def totali_analitica(text: str) -> Tuple[Optional[int], Optional[int], Optional[Decimal]]:
    """(fabbricati, terreni, total rendita) declared; None when not declared."""
    piano = _piano(text)
    fabbricati = terreni = rendita = None
    m = _TOTALI_TESTATA.search(piano)
    if m:
        # A catasto left out of the list has no immobili.
        conteggi = dict(re.findall(r"di catasto (\w+) (\d+)", m.group(1)))
        fabbricati, terreni = int(conteggi.get("fabbricati", 0)), int(conteggi.get("terreni", 0))
    m = _TOTALE_FABBRICATI.search(piano)
    if m:
        if fabbricati is None:
            fabbricati = int(m.group(1))
        rendita = parse_it_decimal(m.group(2)) if m.group(2) else None
    return fabbricati, terreni, rendita


def totali_tabellare(text: str) -> Tuple[Optional[int], Optional[Decimal]]:
    """(fabbricati + terreni, total rendita) declared; None when not declared."""
    unita, rendita = _UNITA.search(text), _RENDITA_SINTETICA.search(text)
    return int(unita.group(1)) if unita else None, parse_it_decimal(rendita.group(1)) if rendita else None


def _euro(value: Decimal) -> str:
    return f"{value:,.2f}".translate(str.maketrans(",.", ".,"))


def verifica_totali(v: VisuraParsed) -> VisuraParsed:
    letti = len(v.fabbricati)
    errori = []
    avvisi = []
    if v.fabbricati_dichiarati is not None and v.fabbricati_dichiarati != letti:
        errori.append(f"la visura dichiara {v.fabbricati_dichiarati} fabbricati, letti {letti}")
    if v.immobili_dichiarati is not None and v.immobili_dichiarati != letti + v.terreni_count:
        if v.terreni_presenti or v.terreni_count:
            avvisi.append(f"La visura dichiara {v.immobili_dichiarati} immobili in tutto, "
                          f"riconosciuti {letti} fabbricati e {v.terreni_count} terreni")
        else:
            errori.append(f"la visura dichiara {v.immobili_dichiarati} immobili, letti {letti}")
    rendita = sum((f.rendita for f in v.fabbricati if f.rendita is not None), Decimal(0))
    if not errori and v.rendita_dichiarata is not None and v.rendita_dichiarata != rendita:
        errori.append(f"la visura dichiara una rendita totale di {_euro(v.rendita_dichiarata)} euro, "
                      f"letta {_euro(rendita)}")
    errori.extend(v.errori)
    if v.terreni_dichiarati is not None and v.terreni_dichiarati != v.terreni_count:
        avvisi.append(f"La visura dichiara {v.terreni_dichiarati} terreni, riconosciuti {v.terreni_count}")
    if v.terreni:
        problemi = _verifica_terreni(v)
        if problemi or (v.terreni_dichiarati is not None and v.terreni_dichiarati != v.terreni_count):
            avvisi.extend([*problemi, NON_IMPORTATI])
            v.terreni = []

    if errori:
        raise VisuraFormatError(
            "Lettura incompleta, niente è stato importato: " + "; ".join([*errori, *v.warnings])
        )
    if not v.fabbricati and not v.terreni:
        terreni = v.terreni_count or v.terreni_dichiarati
        if terreni:
            raise VisuraFormatError("; ".join([
                f"La visura contiene solo terreni ({terreni}) e non si possono importare", *v.warnings, *avvisi,
            ]))
        raise VisuraFormatError("; ".join(["Nessun immobile trovato nella visura", *v.warnings]))
    v.warnings.extend(avvisi)
    return v


def _verifica_terreni(v: VisuraParsed) -> list:
    """Terreni read against the incomes and surface of "Totale generale" (the count is checked above)."""
    problemi = []
    porzioni = [p for t in v.terreni for p in t.porzioni]
    letti = {
        "reddito dominicale": sum((p.reddito_dominicale or Decimal(0) for p in porzioni), Decimal(0)),
        "reddito agrario": sum((p.reddito_agrario or Decimal(0) for p in porzioni), Decimal(0)),
    }
    for nome, dichiarato in (("reddito dominicale", v.terreni_reddito_dominicale_dichiarato),
                             ("reddito agrario", v.terreni_reddito_agrario_dichiarato)):
        if dichiarato is not None and dichiarato != letti[nome]:
            problemi.append(f"La visura dichiara un {nome} dei terreni di {_euro(dichiarato)} euro, "
                            f"letto {_euro(letti[nome])}")
    superficie = sum(p.superficie_mq for p in porzioni)
    if v.terreni_superficie_dichiarata is not None and v.terreni_superficie_dichiarata != superficie:
        problemi.append(f"La visura dichiara una superficie dei terreni di {v.terreni_superficie_dichiarata} m², "
                        f"letta {superficie} m²")
    return problemi
