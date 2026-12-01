"""
Land parcels (catasto terreni) in the compact analitica.

The fixture reproduces the layout `pdftotext -layout` gives on a real visura
of a farm (a D/10 and its parcels); people, places and numbers are invented.
"""
from decimal import Decimal
from pathlib import Path

import pytest

from immobili.models.tipo_diritto import TipoDiritto
from immobili.services.visura import VisuraFormatError
from immobili.services.visura.parser import parse_testo


FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "visure"
_FONDO = (FIXTURES / "compatta_fondo.txt").read_text()
_COMPATTA = (FIXTURES / "compatta.txt").read_text()


@pytest.fixture(autouse=True)
def override_get_db():
    """Shadow conftest.py's autouse override_get_db(db_session): pure parser tests need no DB."""
    yield


@pytest.fixture
def fondo():
    return parse_testo(_FONDO)


def _scambia(vecchio: str, nuovo: str, testo: str = _FONDO) -> str:
    assert vecchio in testo
    return testo.replace(vecchio, nuovo)


def _terreno(visura, particella):
    return next(t for t in visura.terreni if t.particella == particella)


def _non_importati(visura):
    return visura.terreni == [] and any("terreni di questa visura non vengono importati" in w for w in visura.warnings)


def test_fondo_letto_per_intero(fondo):
    assert len(fondo.fabbricati) == 1
    assert fondo.terreni_count == 4
    assert [t.particella for t in fondo.terreni] == ["25", "21", "24", "68"]
    assert fondo.warnings == []


def test_particella_intera(fondo):
    t = _terreno(fondo, "25")
    assert (t.comune, t.codice_catastale_comune, t.provincia) == ("CARPI", "B819", "MO")
    assert (t.sezione, t.foglio, t.particella, t.denominatore, t.subalterno) == (None, "7", "25", None, None)
    assert t.partita == "5001"
    [p] = t.porzioni
    assert (p.porzione, p.qualita, p.classe, p.superficie_mq) == (None, "SEMINATIVO", "3", 10463)
    # Amounts in lire are ignored.
    assert (p.reddito_dominicale, p.reddito_agrario) == (Decimal("64.31"), Decimal("54.04"))
    # Legend letter dropped, codes sorted: the order in the visura varies.
    assert p.deduzioni == "AF, AM, CF3"


def test_classe_u_e_qualita_di_piu_parole_senza_deduzioni(fondo):
    [p] = _terreno(fondo, "24").porzioni
    assert (p.qualita, p.classe, p.superficie_mq, p.deduzioni) == ("SEMIN IRRIG", "U", 1236, None)
    assert _terreno(fondo, "24").partita is None


def test_particella_divisa_in_porzioni(fondo):
    t = _terreno(fondo, "21")
    aa, ab = t.porzioni
    assert (aa.porzione, aa.qualita, aa.classe, aa.superficie_mq) == ("AA", "BOSCO CEDUO", "2", 363)
    assert (aa.reddito_dominicale, aa.reddito_agrario, aa.deduzioni) == (Decimal("0.25"), Decimal("0.09"), "AF")
    assert (ab.porzione, ab.qualita, ab.classe, ab.superficie_mq) == ("AB", "PASCOLO", "2", 63)
    assert (ab.reddito_dominicale, ab.reddito_agrario) == (Decimal("0.06"), Decimal("0.03"))
    assert t.superficie_mq == 426


def test_intestati_per_gruppo_di_terreni(fondo):
    for particella in ("25", "21", "24"):
        usufrutto, nuda = _terreno(fondo, particella).intestati
        assert (usufrutto.cognome, usufrutto.tipo_diritto) == ("VERDI", TipoDiritto.USUFRUTTUARIO)
        assert (nuda.nome, nuda.tipo_diritto) == ("Anna", TipoDiritto.NUDA_PROPRIETA)
    ente, nuda = _terreno(fondo, "68").intestati
    assert (ente.ragione_sociale, ente.codice_fiscale, ente.persona_giuridica) == (
        "SOCIETA' AGRICOLA ESEMPIO S.S.", "01234567890", True)
    assert nuda.diritto_testo == "Nuda proprieta' 1/1 in regime di separazione dei beni"


def test_particella_con_denominatore():
    t = _terreno(parse_testo(_scambia("Foglio 7 Particella 24\n", "Foglio 7 Particella 30/2\n")), "30")
    assert t.denominatore == "2"


def test_sezione():
    t = _terreno(parse_testo(_scambia("Foglio 7 Particella 24\n", "Sezione B Foglio 7 Particella 24\n")), "24")
    assert (t.sezione, t.foglio) == ("B", "7")


def test_deduzioni_a_capo():
    testo = _scambia("seguenti deduzioni: CF3c) AFb) AMd)", "seguenti deduzioni: CF3c)\n  AFb) AMd)")
    assert _terreno(parse_testo(testo), "25").porzioni[0].deduzioni == "AF, AM, CF3"


def test_porzioni_diverse_dal_totale_della_particella():
    visura = parse_testo(_scambia("Superficie m2 363          63", "Superficie m2 360          63"))
    assert _non_importati(visura)
    assert any("n.3 non interpretabile" in w for w in visura.warnings)
    assert len(visura.fabbricati) == 1


def test_redditi_delle_porzioni_diversi_dal_totale():
    visura = parse_testo(_scambia("Reddito        Euro 0,25   Euro 0,06", "Reddito        Euro 0,25   Euro 0,07"))
    assert _non_importati(visura)


def test_terreno_illeggibile_non_blocca_i_fabbricati():
    visura = parse_testo(_scambia("Particella con qualità: FRUTTETO di classe 1", "Qualità sconosciuta"))
    assert _non_importati(visura)
    assert any("n.5 non interpretabile" in w for w in visura.warnings)
    assert visura.terreni_count == 4
    assert len(visura.fabbricati) == 1


def test_totale_generale_dei_redditi_diverso():
    visura = parse_testo(_scambia("Reddito dominicale: euro 410,43", "Reddito dominicale: euro 410,44"))
    assert _non_importati(visura)
    assert any("reddito dominicale" in w for w in visura.warnings)


def test_totale_generale_della_superficie_diverso():
    visura = parse_testo(_scambia("Superficie: 22.435 m2", "Superficie: 22.436 m2"))
    assert _non_importati(visura)
    assert any("superficie" in w for w in visura.warnings)


def test_numero_di_terreni_diverso_dal_dichiarato():
    visura = parse_testo(_scambia("di catasto terreni 4", "di catasto terreni 5"))
    assert _non_importati(visura)


def test_intestati_dei_terreni_meno_dei_dichiarati():
    visura = parse_testo(_scambia("dal n. 2 al n. 4 - totale righe intestati: 2", "dal n. 2 al n. 4 - totale righe intestati: 3"))
    assert _non_importati(visura)
    assert len(visura.fabbricati) == 1


def test_terreno_senza_intestati():
    inizio = _FONDO.index("  Intestazione attuale dell'immobile n. 5")
    fine = _FONDO.index("                                                                                  Data: 02/03/2025\n"
                        "Direzione Provinciale di Modena                                                   Ora: 10:00:00\n"
                        "Ufficio Provinciale - Territorio                                                  Numero Pratica: T200/2025\n"
                        "Servizi Catastali                                                                 Pag: 4")
    visura = parse_testo(_FONDO[:inizio] + _FONDO[fine:])
    assert _non_importati(visura)


def test_pagina_che_taglia_un_blocco():
    # The fixture's page break falls inside the portions table of n.3 nowhere: move one there.
    testata = ("                                                                                  Data: 02/03/2025\n"
               "Direzione Provinciale di Modena                                                   Ora: 10:00:00\n"
               "Ufficio Provinciale - Territorio                                                  Numero Pratica: T200/2025\n"
               "Servizi Catastali                                                                 Pag: 3 - Segue\n\n\n")
    testo = _scambia("  Deduzioni      AFb)        AFb)\n", "  Deduzioni      AFb)        AFb)\n" + testata)
    aa, ab = _terreno(parse_testo(testo), "21").porzioni
    assert (aa.superficie_mq, aa.qualita, ab.qualita) == (363, "BOSCO CEDUO", "PASCOLO")


def test_visura_di_soli_terreni_si_legge():
    inizio = _FONDO.index("           Immobile di catasto fabbricati - n.1")
    fine = _FONDO.index("                                                                                  Data: 02/03/2025\n"
                        "Direzione Provinciale di Modena                                                   Ora: 10:00:00\n"
                        "Ufficio Provinciale - Territorio                                                  Numero Pratica: T200/2025\n"
                        "Servizi Catastali                                                                 Pag: 2")
    testo = _FONDO[:inizio] + _FONDO[fine:]
    testo = _scambia("di catasto fabbricati 1, di catasto terreni 4", "di catasto terreni 4", testo)
    testo = _scambia("  Catasto Fabbricati\n  Totale immobili: 1 Rendita: euro 900,00\n\n", "", testo)
    visura = parse_testo(testo)
    assert (len(visura.fabbricati), len(visura.terreni)) == (0, 4)


def test_visura_di_soli_terreni_illeggibili_errore():
    inizio = _COMPATTA.index("           Immobile di catasto fabbricati - n.1")
    fine = _COMPATTA.index("             Immobile di catasto terreni - n.3")
    testo = _COMPATTA[:inizio] + _COMPATTA[fine:]
    testo = testo.replace("di catasto fabbricati 2, di catasto terreni 2", "di catasto terreni 2")
    testo = testo.replace("Totale immobili: 2 Rendita: euro 1.700,50", "Totale immobili: 0")
    testo = testo.replace("Particella con qualità: PRATO     di classe 2", "Qualità sconosciuta")
    with pytest.raises(VisuraFormatError, match="terreni"):
        parse_testo(testo)


def test_terreni_nella_visura_a_due_colonne_solo_contati():
    testo = """\
                                                                              Data: 02/03/2025
Direzione Provinciale di Modena                                               Ora: 10:00:00
Ufficio Provinciale - Territorio                                              Numero Pratica: T100/2025
Servizi Catastali                                                             Pag: 1 - Segue

                                Visura attuale per soggetto

          Soggetto richiesto:
          VERDI Anna nata a PARMA (PR) il 04/05/1980 (CF: VRDNNA80E44G337X)
          Totali immobili: di catasto fabbricati 1, di catasto terreni 1

          Immobile di catasto fabbricati - n.1                   Causali di aggiornamento ed annotazioni

  Dati identificativi
  Comune di CARPI (B819) (MO)                            VARIAZIONE del 25/06/2013
  Foglio 10 Particella 11 Subalterno 7

  Dati di classamento
  Rendita: Euro 650,74                                   VARIAZIONE NEL CLASSAMENTO
  Categoria A/2a), Classe 5, Consistenza 3,5 vani

  Intestazione attuale dell'immobile n. 1 - totale righe intestati: 1

  1. VERDI Anna                                          1. Atto del 17/06/2022
  (CF VRDNNA80E44G337X)
  nata a PARMA (PR) il 04/05/1980
  Diritto di: Proprieta' per 1/1

          Immobile di catasto terreni - n.2                      Causali di aggiornamento ed annotazioni

  Dati identificativi
  Comune di CARPI (B819) (MO)
  Foglio 12 Particella 20

  Totale generale

  Catasto Fabbricati
  Totale immobili: 1 Rendita: euro 650,74
"""
    visura = parse_testo(testo)
    assert (len(visura.fabbricati), visura.terreni_count, visura.terreni) == (1, 1, [])


# --- code review of 4c-2 ---------------------------------------------------------------

def test_partita_dopo_la_tabella_delle_porzioni():
    testo = _scambia("  Classe         2           2\n", "  Classe         2           2\n  Partita: 7001\n")
    t = _terreno(parse_testo(testo), "21")
    assert (t.partita, len(t.porzioni)) == ("7001", 2)


def test_ente_urbano_senza_redditi_si_legge():
    testo = _scambia("  Dati di classamento: Redditi: dominicale Euro 16,28; agrario Euro 12,45\n"
                     "  Superficie: 1.236 m2\n  Particella con qualità: SEMIN IRRIG di classe U",
                     "  Dati di classamento:\n  Superficie: 1.236 m2\n  Particella con qualità: ENTE URBANO")
    testo = _scambia("Reddito dominicale: euro 410,43 Reddito agrario: euro 189,08",
                     "Reddito dominicale: euro 394,15 Reddito agrario: euro 176,63", testo)
    [p] = _terreno(parse_testo(testo), "24").porzioni
    assert (p.qualita, p.reddito_dominicale, p.superficie_mq) == ("ENTE URBANO", None, 1236)


def test_valore_troppo_lungo_terreno_non_interpretabile():
    visura = parse_testo(_scambia("Partita: 5001", "Partita: " + "9" * 30))
    assert _non_importati(visura)
    assert any("partita troppo lungo" in w for w in visura.warnings)
