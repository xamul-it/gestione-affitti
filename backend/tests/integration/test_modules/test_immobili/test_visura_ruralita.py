"""
Rurality annotation proposed from a visura (plan 2026-12-01, Task 7): one test per
cell of the plan's table, plus the notes block, an older visura, a value set by hand
and the choices of the client. Real PostgreSQL, rolled back at the end.
"""
import dataclasses
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.platform_services.document_type_sync import sync_document_types
from immobili.__manifest__ import manifest as immobili_manifest
from immobili.models import UnitaImmobiliare
from immobili.services.visura import parse_visura
from immobili.services.visura.text import classifica_ruralita
from immobili.services.visura_import_service import (
    VisuraImportError,
    apply_proposal,
    build_proposal,
    merge_client_choices,
    permessi_necessari,
)

TENANT = "tenant_qa_test"
FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "visure"
PDF = (FIXTURES / "sintetica.pdf").read_bytes()
SINTETICA = parse_visura(PDF)

ACCERTATA = "Richiesta ruralità - ruralità accertata"
RICHIESTA = "RICHIESTA RURALITA' CON DOMANDA DI PROT.1 DEL 01/10/2012 Classamento e rendita validati"
RESPINTA = "richiesta di ruralità respinta"
IGNOTA = "Annotazione di ruralità ai sensi del DM 26/7/2012"


@pytest.fixture(autouse=True)
def override_get_db():
    yield


@pytest.fixture
def pg_session(tmp_path, monkeypatch):
    from app.core.database import engine
    from app.core.file_storage import file_storage
    monkeypatch.setattr(file_storage, "base_path", tmp_path)
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        session.execute(text(f"SET LOCAL search_path TO {TENANT}, public"))
        sync_document_types(session, {"immobili": immobili_manifest})
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


def _visura(categoria="A/3", annotazione=ACCERTATA, data=None):
    """The sintetica with only unit 666/19, its category and annotation replaced."""
    f = next(f for f in SINTETICA.fabbricati if (f.particella, f.subalterno) == ("666", "19"))
    f = dataclasses.replace(f, categoria=categoria, annotazione_testo=annotazione,
                            annotazione_ruralita=classifica_ruralita(annotazione))
    return dataclasses.replace(SINTETICA, fabbricati=[f], data=data or SINTETICA.data)


def _unita_a_mano(db, ruralita=None, categoria_id=None):
    u = UnitaImmobiliare(codice="TEST-RUR-019", tipo="Casa", indirizzo="VIA EMILIA PONENTE n. 354", piano="S1-T - 1",
                         citta="Bologna", foglio="99", particella="666", subalterno="19", ruralita=ruralita,
                         rendita_catastale=1316.97, superficie_mq=294, categoria_catastale_id=categoria_id)
    db.add(u)
    db.flush()
    return u


def _proposta(db, **kw):
    (u,) = build_proposal(db, _visura(**kw)).unita
    return u


def _avvisi_ruralita(u):
    return [a for a in u.avvisi if "ruralit" in a.lower()]


def _modifica(u, campo="ruralita"):
    return next((m for m in u.modifiche if m.campo == campo), None)


def _importa(db, visura, scelte=None):
    server = build_proposal(db, visura)
    client = server.model_copy(deep=True)
    for u in client.unita:
        u.tipo = u.tipo or "Casa"
        if scelte:
            scelte(u)
    proposta = merge_client_choices(build_proposal(db, visura), client)
    return apply_proposal(db, proposta, PDF, "visura.pdf", TENANT)


# --- accertata ---------------------------------------------------------------

@pytest.mark.parametrize("categoria, atteso", [("A/3", "ABITATIVA"), ("A/10", "STRUMENTALE"), ("C/2", "STRUMENTALE")])
def test_accertata_propone_il_valore(pg_session, categoria, atteso):
    u = _proposta(pg_session, categoria=categoria)
    assert u.ruralita == atteso
    assert _avvisi_ruralita(u) == []


def test_accertata_su_d10_nessun_campo(pg_session):
    u = _proposta(pg_session, categoria="D/10")
    assert u.ruralita is None
    assert _avvisi_ruralita(u) == []


def test_accertata_crea_l_unita_con_la_ruralita(pg_session):
    result = _importa(pg_session, _visura())
    assert pg_session.get(UnitaImmobiliare, result.unita_create[0]).ruralita == "ABITATIVA"


def test_accertata_modificabile_dal_client(pg_session):
    def scegli(u):
        u.ruralita = "STRUMENTALE"
    result = _importa(pg_session, _visura(), scegli)
    assert pg_session.get(UnitaImmobiliare, result.unita_create[0]).ruralita == "STRUMENTALE"


def test_client_non_inventa_la_ruralita(pg_session):
    def scegli(u):
        u.ruralita = "ABITATIVA"
    result = _importa(pg_session, _visura(annotazione=RICHIESTA), scegli)
    assert pg_session.get(UnitaImmobiliare, result.unita_create[0]).ruralita is None


def test_client_valore_non_valido(pg_session):
    server = build_proposal(pg_session, _visura())
    client = server.model_copy(deep=True)
    client.unita[0].ruralita = "ALTRO"
    with pytest.raises(VisuraImportError):
        merge_client_choices(server, client)


def test_accertata_su_unita_senza_valore(pg_session):
    unita = _unita_a_mano(pg_session)
    u = _proposta(pg_session)
    m = _modifica(u)
    assert (m.attuale, m.nuovo, m.selezionato) == (None, "ABITATIVA", True)
    assert "immobile.edit" in permessi_necessari(build_proposal(pg_session, _visura()))
    _importa(pg_session, _visura())
    assert unita.ruralita == "ABITATIVA"


def test_valore_a_mano_non_sovrascritto_senza_selezione(pg_session):
    unita = _unita_a_mano(pg_session, ruralita="STRUMENTALE")
    m = _modifica(_proposta(pg_session))
    assert (m.attuale, m.nuovo, m.selezionato) == ("STRUMENTALE", "ABITATIVA", False)
    _importa(pg_session, _visura())
    assert unita.ruralita == "STRUMENTALE"


def test_valore_a_mano_cambiato_se_selezionato(pg_session):
    unita = _unita_a_mano(pg_session, ruralita="STRUMENTALE")

    def scegli(u):
        _modifica(u).selezionato = True
    _importa(pg_session, _visura(), scegli)
    assert unita.ruralita == "ABITATIVA"


def test_stesso_valore_nessuna_modifica(pg_session):
    _unita_a_mano(pg_session, ruralita="ABITATIVA")
    assert _modifica(_proposta(pg_session)) is None


def test_visura_vecchia_deselezionata(pg_session):
    _importa(pg_session, _visura(annotazione=None))
    vecchia = dataclasses.replace(_visura(data=date(2019, 1, 1)), numero="T000001/2019")
    m = _modifica(build_proposal(pg_session, vecchia).unita[0])
    assert (m.nuovo, m.selezionato) == ("ABITATIVA", False)


# --- richiesta ---------------------------------------------------------------

def test_richiesta_nessun_valore_e_avviso(pg_session):
    u = _proposta(pg_session, annotazione=RICHIESTA)
    assert u.ruralita is None
    (avviso,) = _avvisi_ruralita(u)
    assert RICHIESTA in avviso and "non prova il requisito" in avviso


def test_dichiarata_sussistenza_come_richiesta(pg_session):
    testo = "Dichiarata sussistenza del requisito di ruralità con domanda prot. 5 del 2012"
    (avviso,) = _avvisi_ruralita(_proposta(pg_session, annotazione=testo))
    assert "non prova il requisito" in avviso


def test_richiesta_su_d10_solo_nelle_note(pg_session):
    u = _proposta(pg_session, categoria="D/10", annotazione=RICHIESTA)
    assert u.ruralita is None
    assert _avvisi_ruralita(u) == []
    assert f"Annotazioni: {RICHIESTA}" in u.note_catastali


# --- respinta ----------------------------------------------------------------

def test_respinta_propone_di_svuotare_deselezionato(pg_session):
    unita = _unita_a_mano(pg_session, ruralita="ABITATIVA")
    u = _proposta(pg_session, annotazione=RESPINTA)
    m = _modifica(u)
    assert (m.attuale, m.nuovo, m.selezionato) == ("ABITATIVA", None, False)
    assert len(_avvisi_ruralita(u)) == 1
    _importa(pg_session, _visura(annotazione=RESPINTA))
    assert unita.ruralita == "ABITATIVA"

    def scegli(x):
        _modifica(x).selezionato = True
    _importa(pg_session, _visura(annotazione=RESPINTA), scegli)
    assert unita.ruralita is None


def test_respinta_senza_valore_solo_avviso(pg_session):
    u = _proposta(pg_session, annotazione=RESPINTA)
    assert u.ruralita is None and _modifica(u) is None
    (avviso,) = _avvisi_ruralita(u)
    assert RESPINTA in avviso


def test_respinta_su_d10_classamento_da_verificare(pg_session):
    (avviso,) = _avvisi_ruralita(_proposta(pg_session, categoria="D/10", annotazione=RESPINTA))
    assert "classamento" in avviso and "verificare" in avviso


# --- non riconosciuta --------------------------------------------------------

@pytest.mark.parametrize("categoria", ["A/3", "D/10"])
def test_ruralita_non_riconosciuta_avviso_col_testo(pg_session, categoria):
    u = _proposta(pg_session, categoria=categoria, annotazione=IGNOTA)
    assert u.ruralita is None and _modifica(u) is None
    (avviso,) = _avvisi_ruralita(u)
    assert IGNOTA in avviso


def test_annotazione_senza_ruralita_nessun_avviso(pg_session):
    u = _proposta(pg_session, annotazione="classamento e rendita proposti (d.m. 701/94)")
    assert u.ruralita is None and _avvisi_ruralita(u) == []
    assert "Annotazioni: classamento e rendita proposti (d.m. 701/94)" in u.note_catastali
