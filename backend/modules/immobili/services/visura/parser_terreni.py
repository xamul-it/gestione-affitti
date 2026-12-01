"""
Land parcels (catasto terreni) of the compact analitica.

A parcel that is not divided has its data as running text:

  Immobile di catasto terreni - n.2
  Dati identificativi: Comune di CARPI (B819) (MO)
  Foglio 7 Particella 25
  Dati di classamento: Redditi: dominicale Euro 64,31 Lire 124.523; agrario Euro 54,04 Lire 104.630
  Superficie: 10.463 m2
  Particella con qualità: SEMINATIVO di classe 3
  Il reddito dominicale è stato calcolato tenendo conto delle seguenti deduzioni: CF3c) AFb) AMd)
  Partita: 5001

A divided parcel has the totals, then a table with one column per portion:

  Particella divisa in 2 porzioni
  Totali particella:
  Redditi: dominicale Euro 0,31
            agrario     Euro 0,12
  Superficie: 426 m2
  Porzione       AA          AB
  Reddito        Euro 0,25   Euro 0,06
  dominicale
  ...
                 BOSCO       PASCOLO
  Qualità        CEDUO
  Classe         2           2

The table is read from the raw text, before spaces are compressed: the
columns are where the portion codes stand in the "Porzione" row. A quality
of several words wraps above and below its label; the lines without a label
hold quality words or deduction codes. Amounts in lire are ignored.
"""
import re
from bisect import bisect_right
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from .models import PorzioneParsed, TerrenoParsed
from .text import TESTATA_PAGINA, parse_it_decimal, split_lines

_BLOCCO = re.compile(r"^Immobile di catasto terreni\b(?:\s*-\s*n\.\s*(\d+))?")
_NUMERO = re.compile(r"^n\.\s*(\d+)$")
_FINE_BLOCCO = re.compile(
    r"^(Immobile di catasto|Intestazione attuale|Totale Parziale|Totale generale|Visura telematica|Legenda)"
)
_COMUNE = re.compile(r"Dati identificativi: Comune di (?P<nome>[^()]{1,80}?) \((?P<codice>\w{4})\)(?: \((?P<prov>[A-Z]{2})\))?")
_IDENT = re.compile(
    r"(?:Sezione (?:Censuaria |Urbana )?(?P<sez>\S+) )?Foglio (?P<foglio>\S+) Particella (?P<part>[^\s/]+)"
    r"(?:/(?P<den>\S+))?(?: Subalterno (?P<sub>\S+))?"
)
_IMPORTO = r"([\d.]+,\d{2})"
_REDDITI = re.compile(
    rf"Redditi: dominicale Euro {_IMPORTO}(?: Lire [\d.]+)?;? agrario Euro {_IMPORTO}"
)
_SUPERFICIE = re.compile(r"Superficie: ([\d.]+) m2")
# Quality in capitals (several words); a following sentence starts with a capital and a small letter.
_QUALITA = re.compile(r"Particella con qualit\S*: (?P<q>[A-Z][A-Z'. ]*[A-Z.])(?![A-Za-z])(?: di classe (?P<c>\w+))?")
_DEDUZIONI = re.compile(r"seguenti deduzioni: ((?:[A-Z][A-Z0-9]*[a-z]\) ?)+)")
_DEDUZIONE = re.compile(r"^([A-Z][A-Z0-9]*)[a-z]\)$")
_PARTITA = re.compile(r"Partita: (\S+)")
_DIVISA = re.compile(r"Particella divisa in (\d+) porzioni")

_TABELLA = re.compile(r"^\s*Porzione\s+\S")
# Running text that may follow the portions table: read with the text, not as cells.
_DOPO_TABELLA = re.compile(r"^\s*(Partita:|Annotazion)")
# Column sizes of immo_beni / immo_terreni_porzioni: a longer value is not a cadastral one.
_MAX_LEN = {"porzione": 5, "classe": 10, "qualita": 100, "deduzioni": 100, "comune": 100,
            "sezione": 20, "foglio": 20, "particella": 20, "denominatore": 20, "subalterno": 20, "partita": 20}
_ETICHETTA = re.compile(r"^\s*(Reddito|dominicale|agrario|Deduzioni|Superficie(?: m2)?|Qualit\S*|Classe)(?=\s|$)")
_MAX_PORZIONI = 50
_TOLLERANZA = 2  # a value may start a little left of its portion code


class TerrenoIllegibile(ValueError):
    pass


def _deduzioni(codici: List[str]) -> Optional[str]:
    """'CF3c) AFb) AMd)' -> 'AF, AM, CF3': legend letter dropped, sorted (the order in visura varies)."""
    letti = []
    for codice in codici:
        m = _DEDUZIONE.match(codice)
        if not m:
            raise TerrenoIllegibile(f"deduzione {codice} non riconosciuta")
        letti.append(m.group(1))
    return ", ".join(sorted(set(letti))) or None


def _superficie(testo: str) -> int:
    return int(testo.replace(".", ""))


def _euro(testo: str) -> Optional[Decimal]:
    m = re.search(rf"Euro {_IMPORTO}", testo)
    return parse_it_decimal(m.group(1)) if m else None


def _porzioni(righe: List[str]) -> List[PorzioneParsed]:
    intestazione = list(re.finditer(r"\S+", righe[0]))[1:]
    if not intestazione:
        raise TerrenoIllegibile("tabella delle porzioni senza porzioni")
    if len(intestazione) > _MAX_PORZIONI:
        raise TerrenoIllegibile(f"più di {_MAX_PORZIONI} porzioni")
    inizi = [t.start() for t in intestazione]
    celle: List[Dict[str, List[str]]] = [{} for _ in inizi]
    campo = None
    redditi = 0
    for riga in righe[1:]:
        etichetta = _ETICHETTA.match(riga)
        inizio = 0
        target = None
        if etichetta:
            nome, inizio = etichetta.group(1), etichetta.end()
            if nome == "Reddito":
                redditi += 1
                campo = "reddito_dominicale" if redditi == 1 else "reddito_agrario"
            elif nome not in ("dominicale", "agrario"):
                campo = {"Deduzioni": "deduzioni", "Classe": "classe"}.get(nome) or (
                    "superficie" if nome.startswith("Superficie") else "qualita")
            target = campo
        for token in re.finditer(r"\S+", riga[inizio:]):
            pos = token.start() + inizio
            col = bisect_right(inizi, pos + _TOLLERANZA) - 1
            if col < 0:
                raise TerrenoIllegibile(f"valore {token.group()} fuori dalle colonne delle porzioni")
            # Lines without a label: words of a quality that wraps, or deduction codes.
            chiave = target or ("deduzioni" if _DEDUZIONE.match(token.group()) else "qualita")
            celle[col].setdefault(chiave, []).append(token.group())

    porzioni = []
    for codice, cella in zip(intestazione, celle):
        superficie = " ".join(cella.get("superficie", []))
        qualita = " ".join(cella.get("qualita", []))
        if not re.fullmatch(r"[\d.]+", superficie) or not qualita:
            raise TerrenoIllegibile(f"porzione {codice.group()} senza superficie o qualità")
        porzioni.append(PorzioneParsed(
            porzione=codice.group(),
            qualita=qualita,
            classe=" ".join(cella.get("classe", [])) or None,
            superficie_mq=_superficie(superficie),
            reddito_dominicale=_euro(" ".join(cella.get("reddito_dominicale", []))),
            reddito_agrario=_euro(" ".join(cella.get("reddito_agrario", []))),
            deduzioni=_deduzioni(cella.get("deduzioni", [])),
        ))
    return porzioni


def _somma(valori) -> Optional[Decimal]:
    valori = list(valori)
    return None if any(v is None for v in valori) else sum(valori, Decimal(0))


def _lunghezze(**valori) -> None:
    for campo, valore in valori.items():
        if valore is not None and len(valore) > _MAX_LEN[campo]:
            raise TerrenoIllegibile(f"{campo} troppo lungo")


def _leggi_blocco(righe: List[str]) -> TerrenoParsed:
    tabella = next((k for k, r in enumerate(righe) if _TABELLA.match(r)), len(righe))
    dopo = [r for r in righe[tabella:] if _DOPO_TABELLA.match(r)]
    righe = [r for r in righe if r not in dopo] if dopo else righe
    testo = " ".join(re.sub(r"\s+", " ", r).strip() for r in [*righe[:tabella], *dopo])

    comune, ident = _COMUNE.search(testo), _IDENT.search(testo)
    if not comune or not ident:
        raise TerrenoIllegibile("dati identificativi mancanti")
    redditi, superficie = _REDDITI.search(testo), _SUPERFICIE.search(testo)
    qualita = _QUALITA.search(testo)
    # An ente urbano has no incomes: read anyway, it is left out by the import.
    ente_urbano = qualita is not None and qualita.group("q").startswith(("ENTE URBANO", "ENTI URBANI"))
    if not superficie or (not redditi and not ente_urbano):
        raise TerrenoIllegibile("redditi o superficie mancanti")
    dominicale = parse_it_decimal(redditi.group(1)) if redditi else None
    agrario = parse_it_decimal(redditi.group(2)) if redditi else None
    totale_mq = _superficie(superficie.group(1))

    divisa = _DIVISA.search(testo)
    if divisa:
        if tabella == len(righe):
            raise TerrenoIllegibile("tabella delle porzioni mancante")
        porzioni = _porzioni(righe[tabella:])
        if len(porzioni) != int(divisa.group(1)):
            raise TerrenoIllegibile(f"dichiarate {divisa.group(1)} porzioni, lette {len(porzioni)}")
        if sum(p.superficie_mq for p in porzioni) != totale_mq:
            raise TerrenoIllegibile("superficie delle porzioni diversa dal totale della particella")
        if (_somma(p.reddito_dominicale for p in porzioni), _somma(p.reddito_agrario for p in porzioni)) != \
                (dominicale, agrario):
            raise TerrenoIllegibile("redditi delle porzioni diversi dal totale della particella")
    else:
        if not qualita:
            raise TerrenoIllegibile("qualità mancante")
        deduzioni = _DEDUZIONI.search(testo)
        porzioni = [PorzioneParsed(
            porzione=None,
            qualita=qualita.group("q").strip(),
            classe=qualita.group("c"),
            superficie_mq=totale_mq,
            reddito_dominicale=dominicale,
            reddito_agrario=agrario,
            deduzioni=_deduzioni(deduzioni.group(1).split()) if deduzioni else None,
        )]

    partita = _PARTITA.search(testo)
    _lunghezze(comune=comune.group("nome").strip(), sezione=ident.group("sez"), foglio=ident.group("foglio"),
               particella=ident.group("part"), denominatore=ident.group("den"), subalterno=ident.group("sub"),
               partita=partita.group(1) if partita else None)
    for p in porzioni:
        _lunghezze(porzione=p.porzione, classe=p.classe, qualita=p.qualita, deduzioni=p.deduzioni)
    return TerrenoParsed(
        comune=comune.group("nome").strip(),
        codice_catastale_comune=comune.group("codice"),
        provincia=comune.group("prov"),
        sezione=ident.group("sez"),
        foglio=ident.group("foglio"),
        particella=ident.group("part"),
        denominatore=ident.group("den"),
        subalterno=ident.group("sub"),
        partita=partita.group(1) if partita else None,
        porzioni=porzioni,
    )


def leggi_terreni(text: str) -> Tuple[Dict[int, TerrenoParsed], List[str]]:
    """Parcels by their number in the visura, and the problems of those that cannot be read."""
    blocchi: Dict[int, List[str]] = {}
    corrente: Optional[List[str]] = None
    attesa_numero = False
    for riga in split_lines(text):
        pulita = riga.strip()
        if not pulita or TESTATA_PAGINA.match(pulita):
            continue
        if attesa_numero:
            m = _NUMERO.match(pulita)
            attesa_numero = False
            if m:
                corrente = blocchi.setdefault(int(m.group(1)), [])
                continue
        m = _BLOCCO.match(pulita)
        if m:
            corrente = None
            if m.group(1):
                corrente = blocchi.setdefault(int(m.group(1)), [])
            else:
                attesa_numero = True
            continue
        if _FINE_BLOCCO.match(pulita):
            corrente = None
            continue
        if corrente is not None:
            corrente.append(riga)

    terreni: Dict[int, TerrenoParsed] = {}
    problemi: List[str] = []
    for n, righe in blocchi.items():
        try:
            terreni[n] = _leggi_blocco(righe)
        except TerrenoIllegibile as exc:
            problemi.append(f"Terreno n.{n} non interpretabile: {exc}")
    return terreni, problemi
