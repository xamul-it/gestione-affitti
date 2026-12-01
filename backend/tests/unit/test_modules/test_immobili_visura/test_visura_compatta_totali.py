"""
Compact analitica layout (labels and values on the same line, no "Causali"
column) and check of the totals declared by the visura.

Texts reproduce the layout `pdftotext -layout` gives on real visure; people,
places and numbers are invented.
"""
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from immobili.models.tipo_diritto import TipoDiritto
from immobili.services.visura import VisuraFormatError
from immobili.services.visura.parser import parse_testo


FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "visure"


@pytest.fixture(autouse=True)
def override_get_db():
    """Shadow conftest.py's autouse override_get_db(db_session): pure parser tests need no DB."""
    yield


def _testata(pag: int) -> str:
    return f"""\
                                                                              Data: 02/03/2025
Direzione Provinciale di Modena                                               Ora: 10:00:00
Ufficio Provinciale - Territorio                                              Numero Pratica: T100/2025
Servizi Catastali                                                             Pag: {pag} - Segue


"""


_COMPATTA = (FIXTURES / "compatta.txt").read_text()


@pytest.fixture
def compatta():
    return parse_testo(_COMPATTA)


def _scambia(vecchio: str, nuovo: str, testo: str = _COMPATTA) -> str:
    assert vecchio in testo
    return testo.replace(vecchio, nuovo)


def test_compatta_header(compatta):
    assert (compatta.numero, compatta.data) == ("T100/2025", date(2025, 3, 2))
    assert compatta.soggetto_cf == "VRDNNA80E44G337X"
    assert len(compatta.fabbricati) == 2
    assert compatta.terreni_count == 2
    assert compatta.warnings == []


def test_compatta_fabbricato_senza_subalterno(compatta):
    f = compatta.fabbricati[0]
    assert (f.comune, f.codice_catastale_comune, f.provincia) == ("CARPI", "B819", "MO")
    assert (f.foglio, f.particella, f.subalterno) == ("12", "345", None)
    assert (f.indirizzo, f.piano) == ("VIA DEI CAMPI n. 7", "T-1")
    assert (f.categoria, f.classe, f.consistenza) == ("D/10", None, None)
    assert f.rendita == Decimal("1500.00")


def test_compatta_classamento_e_superficie_su_una_riga(compatta):
    f = compatta.fabbricati[1]
    assert (f.foglio, f.particella, f.subalterno) == ("12", "345", "4")
    assert (f.categoria, f.classe, f.zona_censuaria) == ("A/3", "1", "2")
    assert (f.consistenza, f.vani) == ("4,5 vani", Decimal("4.5"))
    assert f.rendita == Decimal("200.50")
    assert (f.superficie_totale, f.superficie_escluse_aree) == (Decimal("90"), Decimal("85"))


def test_compatta_intestati_su_una_riga_anche_a_cavallo_di_pagina(compatta):
    usufrutto, nuda = compatta.fabbricati[0].intestati
    assert (usufrutto.cognome, usufrutto.nome) == ("VERDI", "Carlo")
    assert usufrutto.codice_fiscale == "VRDCRL50A01G337X"
    assert (usufrutto.luogo_nascita, usufrutto.data_nascita) == ("PARMA", date(1950, 1, 1))
    assert (usufrutto.tipo_diritto, usufrutto.quota) == (TipoDiritto.USUFRUTTUARIO, (1, 1))
    assert usufrutto.diritto_testo == "Usufrutto 1/1"
    assert (nuda.cognome, nuda.nome) == ("VERDI", "Anna")
    assert (nuda.tipo_diritto, nuda.quota) == (TipoDiritto.NUDA_PROPRIETA, (1, 1))
    assert nuda.diritto_testo == "Nuda proprieta' 1/1 in regime di separazione dei beni"


@pytest.mark.parametrize("riga, nominativo, cf, persona_giuridica", [
    ("SOCIETA' ESEMPIO S.R.L. (CF 01234567890) sede in CARPI (MO)", "SOCIETA' ESEMPIO S.R.L.", "01234567890", True),
    ("ENTE ESEMPIO sede in ROMA (RM)", "ENTE ESEMPIO", None, True),
    ("ENTE ESEMPIO", "ENTE ESEMPIO", None, True),
    ("MULLER Hans (CF MLLHNS50A01Z112X) Nato in GERMANIA il 01/01/1950", "MULLER Hans", "MLLHNS50A01Z112X", False),
])
def test_compatta_intestato_ente_o_estero(riga, nominativo, cf, persona_giuridica):
    testo = _scambia("VERDI Carlo (CF VRDCRL50A01G337X) Nato a PARMA (PR) il 01/01/1950", riga)
    i = parse_testo(testo).fabbricati[0].intestati[0]
    assert (i.nominativo, i.codice_fiscale, i.persona_giuridica) == (nominativo, cf, persona_giuridica)
    assert (i.tipo_diritto, i.quota) == (TipoDiritto.USUFRUTTUARIO, (1, 1))


def test_compatta_intestato_nome_a_capo():
    testo = _scambia("  1. VERDI Carlo (CF VRDCRL50A01G337X) Nato a PARMA",
                     "  1. VERDI Carlo (CF\n  VRDCRL50A01G337X) Nato a PARMA")
    i = parse_testo(testo).fabbricati[0].intestati[0]
    assert (i.nominativo, i.codice_fiscale) == ("VERDI Carlo", "VRDCRL50A01G337X")


def test_compatta_classamento_a_capo():
    testo = _scambia("Classe 1, Consistenza 4,5 vani", "Classe 1,\n  Consistenza 4,5 vani")
    f = parse_testo(testo).fabbricati[1]
    assert (f.classe, f.consistenza, f.rendita) == ("1", "4,5 vani", Decimal("200.50"))


def test_compatta_sezione_urbana():
    testo = _scambia("Foglio 12 Particella 345 Subalterno 4", "Sezione Urbana B Foglio 12 Particella 345 Subalterno 4")
    f = parse_testo(testo).fabbricati[1]
    assert (f.sezione_urbana, f.foglio, f.particella, f.subalterno) == ("B", "12", "345", "4")


def test_compatta_indirizzo_a_capo():
    testo = _scambia("VIA DEI CAMPI n. 9 Piano 1", "VIA DEI CAMPI n. 9\n  Piano 1")
    f = parse_testo(testo).fabbricati[1]
    assert (f.indirizzo, f.piano) == ("VIA DEI CAMPI n. 9", "1")


def test_due_colonne_numero_immobile_sulla_stessa_riga():
    testo = _DUE_COLONNE.replace("fabbricati -                       Causali di aggiornamento ed annotazioni\n"
                                 "          n.1", "fabbricati - n.1                   Causali di aggiornamento ed annotazioni")
    assert "n.1                   Causali" in testo
    [f] = parse_testo(testo).fabbricati
    assert (f.foglio, f.rendita) == ("10", Decimal("650.74"))


# --- Declared totals ----------------------------------------------------------

_DUE_COLONNE = _testata(1) + """\
                                Visura attuale per soggetto

          Soggetto richiesto:
          VERDI Anna nata a PARMA (PR) il 04/05/1980 (CF: VRDNNA80E44G337X)
          Totali immobili: di catasto fabbricati 1

          Immobile di catasto fabbricati -                       Causali di aggiornamento ed annotazioni
          n.1

  Dati identificativi
  Comune di CARPI (B819) (MO)                            VARIAZIONE del 25/06/2013
  Foglio 10 Particella 11 Subalterno 7

  Indirizzo
  VIA DEL MARE n. 5 Piano 2                              VARIAZIONE del 25/06/2013

  Dati di classamento
  Rendita: Euro 650,74                                   VARIAZIONE NEL CLASSAMENTO
  Categoria A/2a), Classe 5, Consistenza 3,5 vani

  Intestazione attuale dell'immobile n. 1 - totale righe intestati: 1

  1. VERDI Anna                                          1. Atto del 17/06/2022
  (CF VRDNNA80E44G337X)
  nata a PARMA (PR) il 04/05/1980
  Diritto di: Proprieta' per 1/1

  Totale generale

  Catasto Fabbricati
  Totale immobili: 1 Rendita: euro 650,74 Vani: 3,5

  Catasto Terreni
  Totale immobili: 0
"""


def test_fabbricati_letti_meno_dei_dichiarati():
    with pytest.raises(VisuraFormatError, match="dichiara 3 fabbricati.*letti 2"):
        parse_testo(_scambia("di catasto fabbricati 2", "di catasto fabbricati 3"))


def test_fabbricato_non_interpretabile_blocca_e_dice_quale():
    with pytest.raises(VisuraFormatError, match="Immobile n.2 non interpretabile"):
        parse_testo(_scambia("Categoria A/3b)", "Classamento sconosciuto"))


def test_rendita_diversa_dal_totale():
    with pytest.raises(VisuraFormatError, match=r"rendita.*1\.800,50.*1\.700,50"):
        parse_testo(_scambia("Totale immobili: 2 Rendita: euro 1.700,50", "Totale immobili: 2 Rendita: euro 1.800,50"))


def test_intestati_letti_meno_dei_dichiarati():
    testo = _scambia("dal n. 1 al n. 2 - totale righe intestati: 2", "dal n. 1 al n. 2 - totale righe intestati: 3")
    with pytest.raises(VisuraFormatError, match="3 intestati.*letti 2"):
        parse_testo(testo)


def test_terreni_diversi_dal_totale_solo_avviso():
    visura = parse_testo(_scambia("di catasto terreni 2", "di catasto terreni 5"))
    assert (len(visura.fabbricati), visura.terreni) == (2, [])
    assert visura.warnings == ["La visura dichiara 5 terreni, riconosciuti 2",
                               "I terreni di questa visura non vengono importati"]


def test_intestati_dei_terreni_non_bloccano():
    testo = _scambia("dal n. 3 al n. 4 - totale righe intestati: 2", "dal n. 3 al n. 4 - totale righe intestati: 9")
    assert len(parse_testo(testo).fabbricati) == 2


def test_impaginazione_sconosciuta_non_da_esito_vuoto():
    testo = _scambia("Immobile di catasto", "Bene del catasto")
    with pytest.raises(VisuraFormatError, match="dichiara 2 fabbricati.*letti 0"):
        parse_testo(testo)


def test_nessun_immobile_e_nessun_totale():
    testo = _testata(1) + "           Visura attuale per soggetto\n\n  niente di leggibile\n"
    with pytest.raises(VisuraFormatError, match="Nessun immobile"):
        parse_testo(testo)


def test_solo_terreni_si_importano():
    inizio = _COMPATTA.index("           Immobile di catasto fabbricati - n.1")
    fine = _COMPATTA.index("             Immobile di catasto terreni - n.3")
    testo = _COMPATTA[:inizio] + _COMPATTA[fine:]
    testo = _scambia("di catasto fabbricati 2, di catasto terreni 2", "di catasto terreni 2", testo)
    testo = _scambia("Totale immobili: 2 Rendita: euro 1.700,50", "Totale immobili: 0", testo)
    visura = parse_testo(testo)
    assert (len(visura.fabbricati), [t.particella for t in visura.terreni]) == (0, ["20", "21"])


def test_due_colonne_totali_corretti():
    assert len(parse_testo(_DUE_COLONNE).fabbricati) == 1


def test_visura_per_immobile_di_catasto_terreni_errore_chiaro():
    testo = """\
                                                              Data: 02/03/2016 - Ora: 10.00.00          Fine
                                  Visura per immobile         Visura n.: T100 Pag: 1
Dati della richiesta                           Comune di CARPI ( Codice: B819)
Catasto Terreni                                Foglio: 12 Particella: 27
Area di enti urbani e promiscui
   N.          DATI IDENTIFICATIVI                           DATI CLASSAMENTO
             Foglio       Particella     Sub   Porz          Qualità Classe       Superficie(m²)
   1          12             27                 -     ENTE                        27    08
Unità immobiliari n. 1                                           Tributi erariali: Euro 0,90
"""
    with pytest.raises(VisuraFormatError, match="catasto terreni"):
        parse_testo(testo)


_SINTETICA = """\
                                                                             Data: 02/03/2025 Ora: 10.00.00 pag: 1 Fine
                                                                             Visura n.: T100/2025
Direzione Provinciale di Modena            Visura attuale sintetica per soggetto

Soggetto richiesto:  VERDI Anna nata a PARMA il 04/05/1980 (CF: VRDNNA80E44G337X)

1. Immobili siti nel Comune di CARPI (Codice B819) Catasto dei Fabbricati
 N.  Sez.               DATI IDENTIFICATIVI      Zona   Micro  Categoria  Classe  Consistenza
     Urbana  Foglio     Numero      Sub          Cens.  Zona
  1          12         345         4            2             A/3        1       4,5 vani      Euro 200,50
Totale: vani 4,50 Rendita: Euro 200,50

Intestazione degli immobili indicati al n.1
 N.       DATI ANAGRAFICI                                   CODICE FISCALE            DIRITTI E ONERI REALI
  1   VERDI Anna nata a PARMA il 04/05/1980                 VRDNNA80E44G337X*         (1) Proprieta' 1/1

Totale Generale: vani 4,50 Rendita: Euro 200,50

Unità immobiliari n. 1
"""


def test_sintetica_totali_corretti():
    assert len(parse_testo(_SINTETICA).fabbricati) == 1


def test_sintetica_numero_immobili_diverso():
    with pytest.raises(VisuraFormatError, match="dichiara 2 immobili.*letti 1"):
        parse_testo(_scambia("Unità immobiliari n. 1", "Unità immobiliari n. 2", _SINTETICA))


def test_sintetica_rendita_diversa():
    testo = _scambia("Totale Generale: vani 4,50 Rendita: Euro 200,50",
                     "Totale Generale: vani 4,50 Rendita: Euro 900,50", _SINTETICA)
    with pytest.raises(VisuraFormatError, match="rendita"):
        parse_testo(testo)


def test_sintetica_con_terreni_numero_diverso_solo_avviso():
    testo = _scambia("Unità immobiliari n. 1", """\
2. Immobili siti nel Comune di CARPI (Codice B819) Catasto dei Terreni
 N.  Sez.  Foglio  Particella
  1        12      20          SEMINATIVO
Unità immobiliari n. 4""", _SINTETICA)
    visura = parse_testo(testo)
    assert (len(visura.fabbricati), visura.terreni_count) == (1, 1)
    assert visura.warnings == ["La visura dichiara 4 immobili in tutto, riconosciuti 1 fabbricati e 1 terreni"]


# --- Review fixes -------------------------------------------------------------

def test_due_colonne_senza_titolo_della_colonna_destra():
    testo = _scambia("Causali di aggiornamento ed annotazioni", "Causali di", _DUE_COLONNE)
    [f] = parse_testo(testo).fabbricati
    assert (f.indirizzo, f.piano, f.rendita) == ("VIA DEL MARE n. 5", "2", Decimal("650.74"))


def test_totali_in_ordine_inverso():
    testo = _scambia("di catasto fabbricati 2, di catasto terreni 2", "di catasto terreni 2, di catasto fabbricati 2")
    assert len(parse_testo(testo).fabbricati) == 2


def test_totali_testata_in_forma_sconosciuta_non_vale_zero():
    testo = _scambia("di catasto fabbricati 2, di catasto terreni 2", "di catasto urbano 2")
    assert len(parse_testo(testo).fabbricati) == 2


def test_rendita_controllata_anche_a_cavallo_di_pagina():
    testo = _scambia("  Totale immobili: 2 Rendita: euro 1.700,50",
                     _testata(3) + "  Totale immobili: 2 Rendita: euro 1.800,50")
    with pytest.raises(VisuraFormatError, match="rendita"):
        parse_testo(testo)


def test_sintetica_terreni_non_riconosciuti_solo_avviso():
    testo = _scambia("Unità immobiliari n. 1", """\
2. Immobili siti nel Comune di CARPI (Codice B819) Catasto dei Terreni
Unità immobiliari n. 4""", _SINTETICA)
    visura = parse_testo(testo)
    assert len(visura.fabbricati) == 1
    assert visura.warnings == ["La visura dichiara 4 immobili in tutto, riconosciuti 1 fabbricati e 0 terreni"]


def test_compatta_indirizzo_vuoto():
    f = parse_testo(_scambia("Indirizzo: VIA DEI CAMPI n. 9 Piano 1", "Indirizzo:")).fabbricati[1]
    assert (f.indirizzo, f.rendita) == (None, Decimal("200.50"))


def test_compatta_rendita_dopo_la_categoria():
    testo = _scambia("Rendita: Euro 1.500,00, Categoria D/10a)", "Categoria D/10a), Rendita: Euro 1.500,00")
    f = parse_testo(testo).fabbricati[0]
    assert (f.categoria, f.rendita) == ("D/10", Decimal("1500.00"))


def test_compatta_titolo_ripetuto_dentro_un_intestato():
    testo = _scambia("  per 1/1\n  2. VERDI Anna (CF VRDNNA80E44G337X) Nata a PARMA (PR) il 04/05/1980\n  Diritto di: Nuda proprieta' per 1/1 in",
                     "    Visura attuale per soggetto\n    Situazione degli atti informatizzati al 02/03/2025\n"
                     "  per 1/1\n  2. VERDI Anna (CF VRDNNA80E44G337X) Nata a PARMA (PR) il 04/05/1980\n  Diritto di: Nuda proprieta' per 1/1 in")
    assert parse_testo(testo).fabbricati[0].intestati[0].diritto_testo == "Usufrutto 1/1"


def test_compatta_ente_con_sede():
    testo = _scambia("VERDI Carlo (CF VRDCRL50A01G337X) Nato a PARMA (PR) il 01/01/1950", "ENTE ESEMPIO con sede in ROMA (RM)")
    assert parse_testo(testo).fabbricati[0].intestati[0].nominativo == "ENTE ESEMPIO"
