"""
The deed each right derives from (plan 2026-12-01, 4c-1 task 2): its date
proposes when a superseded right ends. Cadastral-only operations
(frazionamento, variazione, impianto meccanografico...) change no right, so
they give no date. Texts are invented, with the layout of real visure.
"""
from datetime import date
from pathlib import Path

import pytest

from immobili.services.visura import parse_visura
from immobili.services.visura.parser import parse_testo
from immobili.services.visura.text import leggi_atto

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "visure"


@pytest.fixture(autouse=True)
def override_get_db():
    yield


@pytest.mark.parametrize("testo, data", [
    ("Atto del 01/02/2003 Pubblico ufficiale PROVA Sede ROMA (RM) - COMPRAVENDITA", date(2003, 2, 1)),
    ("ISTRUMENTO (ATTO PUBBLICO) del 04/05/2012 Nota presentata con Modello Unico", date(2012, 5, 4)),
    ("DENUNZIA (NEI PASSAGGI PER CAUSA DI MORTE) del 10/10/2010 - UR Sede ROMA", date(2010, 10, 10)),
    ("RICONGIUNGIMENTO DI USUFRUTTO del 27/02/2023 Pubblico ufficiale PROVA", date(2023, 2, 27)),
    ("FRAZIONAMENTO E FUSIONE del 07/03/2025 Pratica n. RM0000001", None),
    ("VARIAZIONE del 09/11/2015 - Inserimento in visura dei dati di superficie.", None),
    ("Impianto meccanografico del 30/06/1987", None),
    ("COSTITUZIONE del 01/01/2000 Pratica n. RM0000002", None),
    ("Atto senza data", None),
])
def test_leggi_atto(testo, data):
    assert leggi_atto(testo) == (data, testo)


def test_leggi_atto_vuoto():
    assert leggi_atto("   ") == (None, None)


def _intestati(visura, particella):
    f = next(f for f in visura.fabbricati if f.particella == particella)
    return {i.nominativo: i for i in f.intestati}


def test_atto_letto_analitica():
    visura = parse_testo((FIXTURES / "analitica_atti.txt").read_text())
    prima = _intestati(visura, "77")
    assert {i.atto_data for i in prima.values()} == {date(2021, 3, 12)}
    assert prima["ROSSI Mario"].atto_testo.startswith("Atto del 12/03/2021 Pubblico ufficiale NOTAIO PROVA")
    assert "COMPRAVENDITA" in prima["ROSSI Mario"].atto_testo

    seconda = _intestati(visura, "78")
    # The deed column goes on after a page break.
    assert seconda["BIANCHI Anna"].atto_data == date(2023, 2, 27)
    assert "RIUNIONE DI USUFRUTTO" in seconda["BIANCHI Anna"].atto_testo
    assert "Numero Pratica" not in seconda["BIANCHI Anna"].atto_testo
    assert seconda["NERI Paolo"].atto_data is None
    assert seconda["NERI Paolo"].atto_testo.startswith("FRAZIONAMENTO del 07/03/2022")


def test_compatta_senza_atti():
    visura = parse_testo((FIXTURES / "compatta.txt").read_text())
    assert all(i.atto_data is None and i.atto_testo is None for f in visura.fabbricati for i in f.intestati)


@pytest.mark.parametrize("nome", ["sintetica.pdf", "immobile_tabellare.pdf", "analitica.pdf"])
def test_atto_letto_dagli_altri_formati(nome):
    """DATI DERIVANTI DA (sintetica, tabellare) and the deed column (analitica): every right has its deed,
    with a date unless the deed is a cadastral-only operation."""
    visura = parse_visura((FIXTURES / nome).read_bytes())
    intestati = [i for f in visura.fabbricati for i in f.intestati]
    assert intestati and all(i.atto_testo for i in intestati)
    for i in intestati:
        assert (i.atto_data is None) == (leggi_atto(i.atto_testo)[0] is None)
    assert any(i.atto_data for i in intestati)
