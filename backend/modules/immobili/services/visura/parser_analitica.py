"""
Parser for "Visura attuale per soggetto" (analitica) and its single-unit
sibling "Visura attuale per immobile" (same layout, but the unit header has
no "n.N" line and intestati come under "Intestazione attuale dell'immobile -
totale intestati: K").

Two-column layout: the right column ("Causali di aggiornamento ed
annotazioni") is dropped by keeping, for each line, only the text before
the first gap of 3+ spaces, and only when the line starts near the left
margin (right-column-only lines start far to the right).

Each unit is a block "Immobile di catasto fabbricati - n.N"; intestati come
in "Intestazione attuale degli immobili dal n. A al n. B" (or
"dell'immobile n. N") and apply to that range of units. The compact layout
(no right column) is first rewritten as these lines, see
impaginazione_compatta.py; its land parcels are read by parser_terreni.py
(the two-column layout only counts them: no sample).
"""
import re
from typing import Dict, List, Optional

from .impaginazione_compatta import is_compatta, righe_canoniche
from .models import FabbricatoParsed, FormatoVisura, IntestatoParsed, TerrenoParsed, VisuraFormatError, VisuraParsed
from .parser_terreni import leggi_terreni
from .text import (
    TESTATA_PAGINA,
    assegna_atto,
    build_intestato,
    classifica_ruralita,
    normalize_categoria,
    parse_it_date,
    parse_it_decimal,
    split_indirizzo,
    split_lines,
    unisci_annotazioni,
)
from .totali import NON_IMPORTATI, totali_analitica, totali_terreni

_LEFT_MARGIN = 20

# "- n.1" is on the same line when the column is wide enough, else on the next one.
_UNIT_HDR = re.compile(r"^Immobile di catasto (fabbricati|terreni)\b(?:\s*-\s*n\.\s*(\d+))?")
_UNIT_N = re.compile(r"^n\.\s*(\d+)$")
_COMUNE = re.compile(r"^Comune di (.+?) \((\w{4})\)(?: \((\w{2})\))?")
# Long comune names push "(C310) (GR)" to the next line.
_COMUNE_NOME = re.compile(r"^Comune di (.+?)$")
_COMUNE_CODICE = re.compile(r"^\((\w{4})\)(?: \((\w{2})\))?$")
_IDENT = re.compile(
    r"^(?:Sezione Urbana (?P<sez>\S+) )?Foglio (?P<foglio>\S+) Particella (?P<particella>\S+)"
    r"(?: Subalterno (?P<sub>\S+))?"
)
_RENDITA = re.compile(r"^Rendita: Euro ([\d.]+,\d{2})")
_ZONA = re.compile(r"Zona censuaria (\w+)")
_MICRO = re.compile(r"Micro ?zona (\w+)", re.IGNORECASE)
_CLASSAMENTO = re.compile(
    r"^Categoria (?P<cat>[A-F]/\d{1,2})\w?\)?(?:, Classe (?P<classe>\w+))?"
    r"(?:, Consistenza (?P<cons>\d+(?:,\d+)?) (?P<unit>vani|m2|m²|mq))?"
)
_TOT = re.compile(r"^Totale: (\d+(?:,\d+)?) m")
_ESCL = re.compile(r"^Totale escluse aree scoperte\s*\w?\)?: (\d+(?:,\d+)?) m")
_INTEST_RANGE = re.compile(r"^Intestazione attuale degli immobili dal n\. (\d+) al n\. (\d+)")
_INTEST_ONE = re.compile(r"^Intestazione attuale dell'immobile n\. (\d+)")
_INTEST_TOTALE = re.compile(r"totale (?:righe )?intestati: (\d+)")
_INTEST_SINGLE = re.compile(r"^Intestazione attuale dell.immobile - totale intestati")
_ENTRY = re.compile(r"^(\d+)\.\s+(\S.*)$")
_CF = re.compile(r"^\(CF ([A-Z0-9]{11,16})\)")
_NATO = re.compile(r"^nat[oa] (?:a|in) (.+?) il (\d{2}/\d{2}/\d{4})")
_DIRITTO = re.compile(r"^Diritto di:\s*(.*)$")
_DERIVA = re.compile(r"deriva dall'atto\s*(\d+)")
# "1. Atto del ...", "2. RICONGIUNGIMENTO ...": the numbered deeds of the right-hand column.
_ATTO_N = re.compile(r"(?:^|\s)(\d{1,2})\.\s+(?=[A-Z])")
_CORR_CODICE = re.compile(r"\(\s*(\w{4})\s*\)")  # "(F205 )" in some visure
_ANNOTAZIONI = re.compile(r"^Annotazioni:\s*(.*)$")
# Left-column labels that open a section of the unit: each has its own causali on the right.
_SEZIONE = re.compile(r"^(Dati identificativi|Indirizzo|Dati di classamento|Classamento:|Dati di superficie|"
                      r"Particelle corrispondenti|Informazioni riportate|Ultimo atto|Annotazioni:)")
_END_INTEST = re.compile(r"^(Totale Parziale|Totale generale|Immobile di catasto|Catasto Fabbricati|Visura telematica)")


def _left(line: str) -> str:
    stripped = line.lstrip()
    if not stripped or len(line) - len(stripped) > _LEFT_MARGIN:
        return ""
    left = re.split(r"\s{3,}", stripped, maxsplit=1)[0].strip()
    # Some visure bullet the identificativi line: "• Foglio 483 Particella 65 ..."
    return re.sub(r"^[•·\-*]\s+", "", left)


def _clean_diritto(text: str) -> str:
    text = re.sub(r"\s*\(deriva dall'atto.*$", "", text)
    text = re.sub(r"\s+per\s+(?=\d+\s*/\s*\d+)", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _finish_entry(entry: Optional[dict], out: List[IntestatoParsed], atto_n: Optional[Dict[int, int]] = None) -> None:
    if not entry or not entry.get("diritto"):
        return
    diritto = " ".join(entry["diritto"])
    intestato = build_intestato(
        entry["nominativo"],
        entry.get("cf"),
        entry.get("data_nascita"),
        entry.get("luogo"),
        _clean_diritto(diritto),
    )
    out.append(intestato)
    m = _DERIVA.search(diritto)
    if m and atto_n is not None:
        atto_n[id(intestato)] = int(m.group(1))


def _right(raw: str, col: Optional[int]) -> str:
    """Right-hand column ("Causali", the deeds) of a raw line of an intestati block. `col` is where the
    column starts, from the first entry line: a left text that runs past it has no right part."""
    stripped = raw.lstrip()
    if not stripped or TESTATA_PAGINA.match(stripped):
        return ""
    if len(raw) - len(stripped) > _LEFT_MARGIN:
        return stripped.strip()
    for gap in re.compile(r"\s{2,}").finditer(raw.rstrip(), len(raw) - len(stripped)):
        if col is None or gap.end() >= col - 2:
            return raw[gap.end():].strip()
    return ""


def _atti(testi: List[str]) -> Dict[int, str]:
    joined = " ".join(t for t in testi if t)
    marks = list(_ATTO_N.finditer(joined))
    return {
        int(m.group(1)): joined[m.end():marks[k + 1].start() if k + 1 < len(marks) else len(joined)].strip()
        for k, m in enumerate(marks)
    }


def _annotazioni_a_destra(segmenti: List[List[str]]) -> List[str]:
    """Annotations in the right-hand column: from "Annotazioni:" to the end of its section."""
    out = []
    for segmento in segmenti:
        m = re.search(r"\bAnnotazioni:\s*(.*)$", " ".join(t for t in segmento if t))
        if m:
            out.append(m.group(1))
    return out


def parse_analitica(text: str, per_immobile: bool = False) -> VisuraParsed:
    numero_m = re.search(r"Numero Pratica:\s*(\S+)", text)
    data_m = re.search(r"Data:\s*(\d{2}/\d{2}/\d{4})", text)
    if not numero_m or not data_m:
        raise VisuraFormatError("Visura analitica non riconosciuta: numero o data mancanti")
    cf_m = re.search(r"\(CF:\s*([A-Z0-9]{11,16})\)", text)

    compatta = is_compatta(text)
    raw_lines = None if compatta else split_lines(text)
    lines = righe_canoniche(text) if compatta else [_left(l) for l in raw_lines]
    # Deeds of each intestati block (right-hand column; the compact layout has none).
    atti_testi: Dict[int, List[str]] = {}
    atto_n: Dict[int, int] = {}
    atti_col: Optional[int] = None

    units: Dict[int, dict] = {}
    intestati_ranges: List[tuple] = []  # (from, to, [IntestatoParsed], declared rows or None)
    terreni_count = 0
    warnings: List[str] = []

    current: Optional[dict] = None
    mode = None  # "unit" | "indirizzo" | "intest"
    intest_list: Optional[List[IntestatoParsed]] = None
    entry: Optional[dict] = None
    in_diritto = False
    expect_unit_n = None

    for idx, line in enumerate(lines):
        if current is not None and mode != "intest" and raw_lines is not None:
            if _SEZIONE.match(line):
                current.setdefault("destra", []).append([])
            current.setdefault("destra", [[]])[-1].append(_right(raw_lines[idx], None))
        if mode == "intest" and raw_lines is not None:
            raw = raw_lines[idx]
            if atti_col is None and _ENTRY.match(line):
                m = re.search(r"\S\s{2,}(\d{1,2}\.\s)", raw)
                atti_col = m.start(1) if m else None
            atti_testi.setdefault(id(intest_list), []).append(_right(raw, atti_col))
        if not line:
            in_diritto = False
            if current is not None:
                current.pop("annotazione_aperta", None)
            continue

        hdr = _UNIT_HDR.match(line)
        if hdr:
            if mode == "intest":
                _finish_entry(entry, intest_list, atto_n)
                entry = None
            if per_immobile and hdr.group(1) == "fabbricati" and not units:
                current = {"n": 1}
                units[1] = current
                mode = "unit"
                continue
            expect_unit_n = hdr.group(1)
            mode = None
            current = None
        if expect_unit_n:
            n_m = _UNIT_N.match(line)
            n = hdr.group(2) if hdr else n_m and n_m.group(1)
            if n:
                if expect_unit_n == "terreni":
                    terreni_count += 1
                    current = None
                else:
                    current = {"n": int(n)}
                    units[current["n"]] = current
                mode = "unit"
                expect_unit_n = None
                continue
            if hdr:
                continue

        r = _INTEST_RANGE.match(line)
        o = _INTEST_ONE.match(line)
        single = per_immobile and _INTEST_SINGLE.match(line)
        if r or o or single:
            if r:
                start, end = int(r.group(1)), int(r.group(2))
            elif o:
                start = end = int(o.group(1))
            else:
                start = end = 1
            intest_list = []
            atti_col = None
            totale = _INTEST_TOTALE.search(line)
            intestati_ranges.append((start, end, intest_list, int(totale.group(1)) if totale else None))
            mode = "intest"
            entry = None
            in_diritto = False
            current = None
            continue

        if mode == "intest":
            if _END_INTEST.match(line):
                _finish_entry(entry, intest_list, atto_n)
                entry = None
                mode = None
                continue
            e = _ENTRY.match(line)
            if e:
                _finish_entry(entry, intest_list, atto_n)
                entry = {"nominativo": e.group(2), "diritto": []}
                in_diritto = False
                continue
            if entry is None:
                continue
            m = _CF.match(line)
            if m:
                entry["cf"] = m.group(1)
                continue
            m = _NATO.match(line)
            if m:
                entry["luogo"] = re.sub(r"\s*\([A-Z]{2}\)\s*$", "", m.group(1)).strip()
                entry["data_nascita"] = parse_it_date(m.group(2))
                continue
            m = _DIRITTO.match(line)
            if m:
                entry["diritto"] = [m.group(1)]
                in_diritto = True
                continue
            if in_diritto:
                entry["diritto"].append(line)
            continue

        if current is None:
            continue

        m = _ANNOTAZIONI.match(line)
        if m:
            current.setdefault("annotazioni", []).append(m.group(1))
            # The compact layout gives the annotation already joined on one line.
            current["annotazione_aperta"] = not compatta
            continue
        if current.get("annotazione_aperta"):
            if not (_SEZIONE.match(line) or line == "Indirizzo"):
                current["annotazioni"][-1] += " " + line
                continue
            current.pop("annotazione_aperta")
        if mode == "indirizzo":
            current["indirizzo"], current["piano"] = split_indirizzo(line)
            mode = "unit"
            continue
        if line == "Indirizzo":
            mode = "indirizzo"
            continue
        # The catasto terreni counterpart repeats Comune/Foglio/Particella
        # without subalterno: never take identificativi from it.
        if line.startswith("Particelle corrispondenti al catasto terreni"):
            mode = "terreni_corr"
            continue
        if mode == "terreni_corr":
            codice = _CORR_CODICE.search(line) if (_COMUNE_NOME.match(line) or line.startswith("(")) else None
            ident = _IDENT.match(line)
            if codice:
                current["corr_codice"] = codice.group(1)
                continue
            if ident:
                current.setdefault("particelle", []).append(
                    (current.get("corr_codice") or current.get("codice", ""), ident.group("foglio"),
                     ident.group("particella")))
                continue
            if _COMUNE_NOME.match(line):
                continue
            mode = "unit"
        if current.pop("codice_a_capo", False):
            m = _COMUNE_CODICE.match(line)
            if m:
                current["codice"], current["provincia"] = m.group(1), m.group(2)
                continue
        m = _COMUNE.match(line)
        if m and "comune" not in current:
            current["comune"], current["codice"], current["provincia"] = m.group(1), m.group(2), m.group(3)
            continue
        m = _COMUNE_NOME.match(line)
        if m and "comune" not in current:
            current["comune"], current["codice_a_capo"] = m.group(1).strip(), True
            continue
        m = _IDENT.match(line)
        if m and "foglio" not in current:
            current.update(sez=m.group("sez"), foglio=m.group("foglio"),
                           particella=m.group("particella"), sub=m.group("sub"))
            continue
        m = _RENDITA.match(line)
        if m:
            current["rendita"] = parse_it_decimal(m.group(1))
            continue
        m = _ZONA.search(line)
        if m:
            current["zona"] = m.group(1)
            mm = _MICRO.search(line)
            if mm:
                current["micro"] = mm.group(1)
            continue
        m = _CLASSAMENTO.match(line)
        if m:
            current["categoria"] = normalize_categoria(m.group("cat"))
            current["classe"] = m.group("classe")
            if m.group("cons"):
                is_vani = m.group("unit") == "vani"
                current["consistenza"] = f"{m.group('cons')} {'vani' if is_vani else 'm2'}"
                if is_vani:
                    current["vani"] = parse_it_decimal(m.group("cons"))
            continue
        m = _ESCL.match(line)
        if m:
            current["escluse"] = parse_it_decimal(m.group(1))
            continue
        m = _TOT.match(line)
        if m and "totale" not in current:
            current["totale"] = parse_it_decimal(m.group(1))
            continue

    if mode == "intest":
        _finish_entry(entry, intest_list, atto_n)

    for _, _, lst, _ in intestati_ranges:
        atti = _atti(atti_testi.get(id(lst), []))
        for intestato in lst:
            n = atto_n.get(id(intestato))
            if n in atti:
                assegna_atto([intestato], atti[n])

    fabbricati: List[FabbricatoParsed] = []
    for n in sorted(units):
        u = units[n]
        if "foglio" not in u or "categoria" not in u:
            warnings.append(f"Immobile n.{n} non interpretabile: dati identificativi o classamento mancanti")
            continue
        annotazione = unisci_annotazioni([*u.get("annotazioni", []), *_annotazioni_a_destra(u.get("destra", []))])
        intestati: List[IntestatoParsed] = []
        for start, end, lst, _ in intestati_ranges:
            if start <= n <= end:
                intestati = list(lst)
        if not intestati:
            warnings.append(f"Nessun intestato trovato per l'immobile n.{n}")
        fabbricati.append(FabbricatoParsed(
            comune=u.get("comune", ""),
            codice_catastale_comune=u.get("codice", ""),
            provincia=u.get("provincia"),
            sezione_urbana=u.get("sez"),
            foglio=u["foglio"],
            particella=u["particella"],
            subalterno=u.get("sub"),
            zona_censuaria=u.get("zona"),
            micro_zona=u.get("micro"),
            categoria=u["categoria"],
            classe=u.get("classe"),
            consistenza=u.get("consistenza"),
            vani=u.get("vani"),
            superficie_totale=u.get("totale"),
            superficie_escluse_aree=u.get("escluse"),
            rendita=u.get("rendita"),
            indirizzo=u.get("indirizzo"),
            piano=u.get("piano"),
            intestati=intestati,
            annotazione_testo=annotazione,
            annotazione_ruralita=classifica_ruralita(annotazione),
            particelle_terreni=u.get("particelle", []),
        ))

    errori = [
        f"per gli immobili dal n.{start} al n.{end} la visura dichiara {dichiarati} intestati, letti {len(lst)}"
        for start, end, lst, dichiarati in intestati_ranges
        if dichiarati is not None and dichiarati != len(lst) and any(start <= n <= end for n in units)
    ]
    n_fabbricati, n_terreni, rendita = totali_analitica(text)
    terreni = _terreni(text, intestati_ranges, terreni_count, warnings) if compatta else []
    dominicale, agrario, superficie = totali_terreni(text)

    return VisuraParsed(
        formato=FormatoVisura.ANALITICA,
        numero=numero_m.group(1),
        data=parse_it_date(data_m.group(1)),
        soggetto_cf=cf_m.group(1) if cf_m else None,
        fabbricati=fabbricati,
        terreni_count=terreni_count,
        warnings=warnings,
        fabbricati_dichiarati=n_fabbricati,
        terreni_dichiarati=n_terreni,
        rendita_dichiarata=rendita,
        errori=errori,
        terreni=terreni,
        terreni_reddito_dominicale_dichiarato=dominicale,
        terreni_reddito_agrario_dichiarato=agrario,
        terreni_superficie_dichiarata=superficie,
    )


def _terreni(text: str, intestati_ranges: List[tuple], blocchi: int, warnings: List[str]) -> List[TerrenoParsed]:
    """The land parcels with their intestati: all of them or none (one unreadable parcel, or one
    without intestati, leaves the whole list empty with a warning; the fabbricati are still imported)."""
    letti, problemi = leggi_terreni(text)
    for n in sorted(letti):
        for start, end, lst, dichiarati in intestati_ranges:
            if start <= n <= end:
                letti[n].intestati = list(lst)
                if dichiarati is not None and dichiarati != len(lst):
                    problemi.append(f"per il terreno n.{n} la visura dichiara {dichiarati} intestati, letti {len(lst)}")
        if not letti[n].intestati:
            problemi.append(f"Nessun intestato trovato per il terreno n.{n}")
    if problemi or len(letti) != blocchi:
        warnings.extend(problemi)
        if letti or blocchi:
            warnings.append(NON_IMPORTATI)
        return []
    return [letti[n] for n in sorted(letti)]
