"""
Compact layout of the analitica: no "Causali di aggiornamento" column, labels
and values on the same line, each intestato as running text.

  Immobile di catasto fabbricati - n.1
  Dati identificativi: Comune di CARPI (B819) (MO)
  Foglio 12 Particella 345
  Indirizzo: VIA DEI CAMPI n. 7 Piano T-1
  Dati di classamento: Rendita: Euro 1.500,00, Categoria D/10a)
  Intestazione attuale dell'immobile n. 1 - totale righe intestati: 1
  1. VERDI Anna (CF ...) Nata a PARMA (PR) il 04/05/1980 Diritto di: Usufrutto
  per 1/1

Text wraps at the page width and can be cut by a page header. Each field is
joined back and rewritten as the lines the two-column layout would give, so
parser_analitica has a single state machine.
"""
import re
from typing import List

from .text import TESTATA_PAGINA, split_lines

_CAMPO = re.compile(
    r"^(?P<nome>Dati identificativi|Indirizzo|Dati di classamento|Dati di superficie|"
    r"Particelle corrispondenti al catasto terreni|Partita|Annotazioni):\s*(?P<valore>.*)$"
)
_ETICHETTA_E_VALORE = re.compile(r"^[ \t]*Dati identificativi:[ \t]+\S", re.M)
_IMMOBILE = re.compile(r"^Immobile di catasto\b")
_INTESTAZIONE = re.compile(r"^Intestazione attuale\b")
_FINE = re.compile(r"^(Totale Parziale|Totale generale|Catasto (Fabbricati|Terreni)|Visura telematica|Legenda)")
_VOCE = re.compile(r"^\d+\.\s+\S")
_CF = re.compile(r"\(CF\s+([A-Z0-9]{11,16})\)")
_NATO = re.compile(r"\b[Nn]at[oa]\s+(?:a|in)\s+.+?\s+il\s+\d{2}/\d{2}/\d{4}")
_FINE_NOMINATIVO = re.compile(r"\s+(?:\(CF\s|[Nn]at[oa]\s+(?:a|in)\s|(?:con )?sede in\s)")

# Where the value of a field has to be cut to give one datum per line.
_TAGLI = {
    "Dati identificativi": r"\s+(?=(?:Sezione Urbana \S+ )?Foglio )",
    "Dati di classamento": r",?\s+(?=Zona censuaria |Categoria |Rendita: (?:Euro|Lire))",
    "Dati di superficie": r"\s+(?=Totale escluse )",
}


def is_compatta(text: str) -> bool:
    return "Causali di aggiornamento" not in text and bool(_ETICHETTA_E_VALORE.search(text))


# The end of the last datum of a field: the text after it is an annotation without a label
# ("Categoria D/10a) RICHIESTA RURALITA' CON DOMANDA ...").
_FINE_DATO = {
    "Dati di classamento": re.compile(
        r"^(Categoria [A-F]/\d{1,2}\w?\)?(?:, Classe \w+)?(?:, Consistenza \d+(?:,\d+)? (?:vani|m2|m²|mq))?"
        r"|Rendita: (?:Euro|Lire) [\d.]+(?:,\d{2})?)\s+(\S.*)$"
    ),
    "Dati di superficie": re.compile(
        r"^((?:Totale escluse aree scoperte\s*\w?\)?|Totale): \d+(?:,\d+)? (?:m2|m²|mq))\s+(\S.*)$"
    ),
}


def _righe_campo(nome: str, valore: str) -> List[str]:
    if nome == "Indirizzo":
        return ["Indirizzo", valore] if valore else []
    if nome == "Dati identificativi":
        # Only the first cut: the section, when present, stays with its foglio.
        return re.split(_TAGLI[nome], valore, maxsplit=1)
    if nome == "Particelle corrispondenti al catasto terreni":
        return [nome, *re.split(r"\s+(?=Foglio |Comune di )", valore)] if valore else []
    if nome == "Annotazioni":
        return [f"Annotazioni: {valore}"] if valore else []
    if nome in _TAGLI:
        righe = re.split(_TAGLI[nome], valore)
        coda = nome in _FINE_DATO and _FINE_DATO[nome].match(righe[-1])
        if coda:
            righe[-1:] = [coda.group(1), f"Annotazioni: {coda.group(2)}"]
        return righe
    return []  # partita: not imported


def _righe_intestato(voce: str) -> List[str]:
    anagrafica, *diritto = re.split(r"\s+Diritto di:\s*", voce, maxsplit=1)
    righe = [_FINE_NOMINATIVO.split(anagrafica, maxsplit=1)[0]]
    cf = _CF.search(anagrafica)
    if cf:
        righe.append(cf.group(0))
    nato = _NATO.search(anagrafica)
    if nato:
        righe.append(nato.group(0)[0].lower() + nato.group(0)[1:])
    return righe + [f"Diritto di: {d}" for d in diritto]


def righe_canoniche(text: str) -> List[str]:
    out: List[str] = []
    aperto = None  # [kind, text]: field, header or intestato being joined
    in_intestazione = False

    def chiudi():
        nonlocal aperto
        if aperto is not None:
            tipo, testo = aperto
            if tipo == "intestazione":
                out.append(testo)
            elif tipo == "voce":
                out.extend(_righe_intestato(testo))
            else:
                out.extend(_righe_campo(tipo, testo))
            aperto = None

    for riga in split_lines(text):
        riga = re.sub(r"\s+", " ", riga).strip()
        if not riga or TESTATA_PAGINA.match(riga):
            continue
        campo = _CAMPO.match(riga)
        if _IMMOBILE.match(riga) or _FINE.match(riga):
            chiudi()
            in_intestazione = False
            out.append(riga)
        elif _INTESTAZIONE.match(riga):
            chiudi()
            in_intestazione = True
            aperto = ["intestazione", riga]
        elif in_intestazione and _VOCE.match(riga):
            chiudi()
            aperto = ["voce", riga]
        elif campo and not in_intestazione:
            chiudi()
            aperto = [campo.group("nome"), campo.group("valore")]
        elif aperto is not None:
            aperto[1] = f"{aperto[1]} {riga}".strip()
    chiudi()
    return out
