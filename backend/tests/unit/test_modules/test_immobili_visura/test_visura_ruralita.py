"""
Rurality annotation of a fabbricato read from the visure (plan 2026-12-01, Task 7):
the annotation text in the four layouts and its classification (Circ. AdE 7/E 2022).

The texts are the anonymised fixtures with the annotation replaced.
"""
from pathlib import Path

import pytest

from immobili.services.visura.parser import parse_testo
from immobili.services.visura.text import classifica_ruralita, pdf_to_text

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "visure"


@pytest.fixture(autouse=True)
def override_get_db():
    """Shadow conftest.py's autouse override_get_db(db_session): pure parser tests need no DB."""
    yield


def _testo(nome: str) -> str:
    if nome.endswith(".txt"):
        return (FIXTURES / nome).read_text()
    return pdf_to_text((FIXTURES / nome).read_bytes())


def _scambia(testo: str, vecchio: str, nuovo: str) -> str:
    assert vecchio in testo
    return testo.replace(vecchio, nuovo, 1)


def _unita(visura, particella, sub):
    return next(f for f in visura.fabbricati if (f.particella, f.subalterno) == (particella, sub))


@pytest.mark.parametrize("testo, atteso", [
    ("RICHIESTA RURALITA' CON DOMANDA DI PROT.1 DEL 01/10/2012 Classamento e rendita validati", "RICHIESTA"),
    ("Dichiarata sussistenza del requisito di ruralità con domanda prot. 5 del 2012", "RICHIESTA"),
    ("Richiesta ruralità – classamento e rendita validati – ruralità accertata", "ACCERTATA"),
    ("di immobile: ruralita' accertata", "ACCERTATA"),
    ("Richiesta ruralità – richiesta di ruralità respinta", "RESPINTA"),
    ("Annotazione di ruralità ai sensi del DM 26/7/2012", None),
    ("Classamento e rendita proposti (D.M. 701/94)", None),
    ("demolizione di fabbricato rurale", None),
    (None, None),
])
def test_classifica_ruralita(testo, atteso):
    assert classifica_ruralita(testo) == atteso


def test_compatta_sulla_riga_del_classamento():
    visura = parse_testo(_testo("compatta.txt"))
    d10 = _unita(visura, "345", None)
    assert d10.categoria == "D/10"
    assert d10.annotazione_testo == "RICHIESTA RURALITA' CON DOMANDA DI PROT.1 DEL 01/10/2012 Classamento e rendita validati"
    assert d10.annotazione_ruralita == "RICHIESTA"
    a3 = _unita(visura, "345", "4")
    assert (a3.annotazione_testo, a3.annotazione_ruralita) == (None, None)
    assert (a3.classe, a3.consistenza) == ("1", "4,5 vani")


def test_compatta_con_etichetta_e_dopo_la_superficie():
    testo = _scambia(
        _testo("compatta.txt"),
        "  Dati di superficie: Totale: 90 m2 Totale escluse aree scoperte c): 85 m2\n",
        "  Dati di superficie: Totale: 90 m2 Totale escluse aree scoperte c): 85 m2\n"
        "  Annotazioni: Richiesta ruralità - ruralità\n  accertata\n",
    )
    a3 = _unita(parse_testo(testo), "345", "4")
    assert a3.annotazione_testo == "Richiesta ruralità - ruralità accertata"
    assert a3.annotazione_ruralita == "ACCERTATA"
    assert a3.superficie_escluse_aree == 85


def test_analitica_due_colonne_a_destra():
    testo = _scambia(_testo("analitica.pdf"), "Annotazioni: Classamento e rendita proposti (D.M.",
                     "Annotazioni: richiesta di ruralità respinta (D.M.")
    visura = parse_testo(testo)
    u = _unita(visura, "666", "19")
    assert u.annotazione_testo == "richiesta di ruralità respinta (D.M. 701/94)"
    assert u.annotazione_ruralita == "RESPINTA"
    altre = {f.annotazione_testo for f in visura.fabbricati if f is not u}
    assert "Classamento e rendita proposti (D.M. 701/94)" in altre
    assert all(f.annotazione_ruralita is None for f in visura.fabbricati if f is not u)


def test_analitica_per_immobile_annotazione_una_volta():
    testo = _testo("immobile_attuale.pdf").replace("Classamento e rendita proposti", "Ruralità accertata")
    (u,) = parse_testo(testo).fabbricati
    assert u.annotazione_testo == "Ruralità accertata (D.M. 701/94)"
    assert u.annotazione_ruralita == "ACCERTATA"


def test_sintetica_annotazione_per_numero_di_riga():
    testo = _scambia(
        _testo("sintetica.pdf"),
        "Immobile 3:      Annotazione:         -classamento e rendita validati",
        "Immobile 3:      Annotazione:         -richiesta ruralita' con domanda di prot.1 del 01/10/2012\n"
        "                                       classamento e rendita validati",
    )
    visura = parse_testo(testo)
    u = _unita(visura, "666", "13")
    assert u.annotazione_testo == "richiesta ruralita' con domanda di prot.1 del 01/10/2012 classamento e rendita validati"
    assert u.annotazione_ruralita == "RICHIESTA"
    assert _unita(visura, "666", "18").annotazione_testo == "classamento e rendita proposti (d.m. 701/94)"
    # Second block, numbered again from 1.
    assert _unita(visura, "666", "19").annotazione_testo == "classamento e rendita proposti (d.m. 701/94)"


def test_tabellare_riga_annotazioni():
    testo = _scambia(
        _testo("immobile_tabellare.pdf"),
        "classamento e rendita non rettificati entro dodici mesi dalla data di iscrizione in atti della dichiarazione",
        "ruralita' accertata",
    )
    (u,) = parse_testo(testo).fabbricati
    assert u.annotazione_testo == "ruralita' accertata (D.M. 701/94)"
    assert u.annotazione_ruralita == "ACCERTATA"


# --- Task 8: "Particelle corrispondenti al catasto terreni" -------------------

def test_particelle_corrispondenti_compatta():
    visura = parse_testo(_testo("compatta.txt"))
    assert _unita(visura, "345", None).particelle_terreni == [("B819", "12", "999")]
    assert _unita(visura, "345", "4").particelle_terreni == []


def test_particelle_corrispondenti_compatta_piu_particelle_a_capo():
    testo = _scambia(_testo("compatta.txt"), "(B819) (MO) Foglio 12 Particella 999\n",
                     "(B819) (MO) Foglio 12 Particella 999\n  Foglio 12 Particella 1000\n")
    assert _unita(parse_testo(testo), "345", None).particelle_terreni == [("B819", "12", "999"), ("B819", "12", "1000")]


def test_particelle_corrispondenti_due_colonne():
    visura = parse_testo(_testo("analitica.pdf"))
    assert _unita(visura, "666", "19").particelle_terreni == [("A944", "99", "666")]


def test_particelle_corrispondenti_codice_con_spazio():
    (u,) = parse_testo(_testo("immobile_attuale.pdf")).fabbricati
    assert u.particelle_terreni == [("F205", "393", "457")]


def test_particelle_corrispondenti_tabellare():
    (u,) = parse_testo(_testo("immobile_tabellare.pdf")).fabbricati
    assert u.particelle_terreni == [("F205", "481", "60")]


def test_sintetica_senza_particelle_corrispondenti():
    assert all(f.particelle_terreni == [] for f in parse_testo(_testo("sintetica.pdf")).fabbricati)


def test_compatta_annotazione_dopo_rendita_o_solo_totale():
    from immobili.services.visura.impaginazione_compatta import _righe_campo
    assert _righe_campo("Dati di classamento", "Categoria A/3b), Classe 1, Rendita: Euro 500,00 RURALITA' ACCERTATA") == [
        "Categoria A/3b), Classe 1", "Rendita: Euro 500,00", "Annotazioni: RURALITA' ACCERTATA"]
    assert _righe_campo("Dati di superficie", "Totale: 90 m2 RURALITA' ACCERTATA") == [
        "Totale: 90 m2", "Annotazioni: RURALITA' ACCERTATA"]
