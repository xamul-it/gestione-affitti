"""
FABBRICATO_SU_PARTICELLA proposed from "Particelle corrispondenti al catasto terreni"
(plan 2026-12-01, Task 8). Farm of fixtures/visure/compatta_fondo.txt: the D/10 stands on
7/154, which is not among the four parcels unless a test says so. Real PostgreSQL, rolled back.
"""
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.platform_services.document_type_sync import sync_document_types
from immobili.__manifest__ import manifest as immobili_manifest
from immobili.models import CollegamentoBeni, Terreno, TerrenoPorzione, UnitaImmobiliare
from immobili.services.visura import parse_visura
from immobili.services.visura.parser import parse_testo
from immobili.services.visura_import_service import (
    VisuraImportError,
    apply_proposal,
    build_proposal,
    merge_client_choices,
    permessi_necessari,
)

TENANT = "tenant_qa_test"
FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "visure"
FONDO = (FIXTURES / "compatta_fondo.txt").read_text()
PDF = b"%PDF-1.4 prova"
CORR = "Particelle corrispondenti al catasto terreni: Comune di CARPI (B819) (MO) Foglio 7 Particella 154"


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


def _fondo(*particelle):
    """The farm with the D/10 standing on the given parcels of foglio 7 (none: the original 154)."""
    if not particelle:
        return parse_testo(FONDO)
    corr = CORR.replace(" Foglio 7 Particella 154", "".join(f" Foglio 7 Particella {p}" for p in particelle))
    assert CORR in FONDO
    return parse_testo(FONDO.replace(CORR, corr))


def _importa(db, visura, scelte=None):
    client = build_proposal(db, visura)
    for u in client.unita:
        u.tipo = u.tipo or "Fabbricato rurale"
    if scelte:
        scelte(client)
    return apply_proposal(db, merge_client_choices(build_proposal(db, visura), client), PDF, "visura.pdf", TENANT)


def _terreno(db, particella):
    return db.query(Terreno).filter(Terreno.foglio == "7", Terreno.particella == particella).one()


def _d10(db):
    return db.query(UnitaImmobiliare).filter(UnitaImmobiliare.foglio == "7", UnitaImmobiliare.particella == "154").one()


def _collegamenti(db):
    return [(c.bene_id, c.bene_collegato_id, c.tipo, c.data_inizio, c.data_fine)
            for c in db.query(CollegamentoBeni).order_by(CollegamentoBeni.id)]


def _avvisi_particella(proposta):
    return [a for u in proposta.unita for a in u.avvisi if "non trovata" in a]


def test_particella_creata_nella_stessa_visura(pg_session):
    proposta = build_proposal(pg_session, _fondo("25"))
    (c,) = proposta.collegamenti
    t25 = next(t for t in proposta.terreni if t.particella == "25")
    assert (c.unita_key, c.terreno_key, c.terreno_id, c.selezionato) == ("u0", t25.key, None, True)
    assert _avvisi_particella(proposta) == []
    result = _importa(pg_session, _fondo("25"))
    assert result.collegamenti_creati == 1
    assert _collegamenti(pg_session) == [
        (_terreno(pg_session, "25").id, _d10(pg_session).id, "FABBRICATO_SU_PARTICELLA", None, None)]


def test_particella_gia_presente_a_sistema(pg_session):
    t = Terreno(codice="PROVA-T154", comune="Carpi", provincia="MO", foglio="7", particella="0154",
                porzioni=[TerrenoPorzione(qualita="SEMINATIVO", superficie_mq=100)])
    t.ricalcola_superficie()
    pg_session.add(t)
    pg_session.flush()
    (c,) = build_proposal(pg_session, _fondo()).collegamenti
    assert (c.terreno_id, c.terreno_key, c.selezionato) == (t.id, None, True)
    assert "immobile.create" in permessi_necessari(build_proposal(pg_session, _fondo()))
    _importa(pg_session, _fondo())
    assert _collegamenti(pg_session) == [(t.id, _d10(pg_session).id, "FABBRICATO_SU_PARTICELLA", None, None)]


def test_particella_assente_avviso_senza_inventare(pg_session):
    proposta = build_proposal(pg_session, _fondo())
    assert proposta.collegamenti == []
    assert _avvisi_particella(proposta) == [
        "Particella 7/154 non trovata tra i terreni (ente urbano o non importata): il fabbricato non viene "
        "collegato alla particella"]
    _importa(pg_session, _fondo())
    assert pg_session.query(Terreno).filter(Terreno.particella == "154").count() == 0


def test_collegamento_gia_aperto_nulla(pg_session):
    _importa(pg_session, _fondo("25"))
    proposta = build_proposal(pg_session, _fondo("25"))
    assert proposta.collegamenti == []
    assert permessi_necessari(proposta) == set()


def test_terreno_deselezionato_collegamento_deselezionato(pg_session):
    def scelte(p):
        next(t for t in p.terreni if t.particella == "25").selezionato = False
    result = _importa(pg_session, _fondo("25"), scelte)
    assert result.collegamenti_creati == 0 and _collegamenti(pg_session) == []


def test_unita_deselezionata_nessun_collegamento(pg_session):
    def scelte(p):
        p.unita[0].selezionato = False
    result = _importa(pg_session, _fondo("25"), scelte)
    assert result.collegamenti_creati == 0 and _collegamenti(pg_session) == []


def test_collegamento_deselezionato_dal_client(pg_session):
    def scelte(p):
        p.collegamenti[0].selezionato = False
    _importa(pg_session, _fondo("25"), scelte)
    assert _collegamenti(pg_session) == []


def test_piu_particelle_piu_righe(pg_session):
    proposta = build_proposal(pg_session, _fondo("25", "21", "154"))
    assert [(c.foglio, c.particella) for c in proposta.collegamenti] == [("7", "25"), ("7", "21")]
    assert len(_avvisi_particella(proposta)) == 1
    assert _importa(pg_session, _fondo("25", "21", "154")).collegamenti_creati == 2


def test_unita_esistente_chiede_immobile_edit(pg_session):
    _importa(pg_session, _fondo())
    proposta = build_proposal(pg_session, _fondo("25"))
    assert proposta.unita[0].azione == "invariato"
    assert len(proposta.collegamenti) == 1
    assert "immobile.edit" in permessi_necessari(proposta)


def test_proposta_alterata_rifiutata(pg_session):
    server = build_proposal(pg_session, _fondo("25"))
    client = server.model_copy(deep=True)
    client.collegamenti[0].terreno_key = "t3"
    with pytest.raises(VisuraImportError):
        merge_client_choices(server, client)


def test_senza_permesso_terreni_nessun_collegamento(pg_session):
    _importa(pg_session, _fondo())
    proposta = build_proposal(pg_session, _fondo("25"), includi_terreni=False)
    assert proposta.collegamenti == [] and _avvisi_particella(proposta) == []


def test_formato_senza_particelle_nessuna_proposta(pg_session):
    proposta = build_proposal(pg_session, parse_visura((FIXTURES / "sintetica.pdf").read_bytes()))
    assert proposta.collegamenti == []


def test_visura_senza_terreni_nessun_avviso(pg_session):
    proposta = build_proposal(pg_session, parse_visura((FIXTURES / "analitica.pdf").read_bytes()))
    assert proposta.collegamenti == [] and _avvisi_particella(proposta) == []


def test_stessa_particella_ripetuta_un_solo_collegamento(pg_session):
    visura = _fondo("25", "0025")
    assert len(build_proposal(pg_session, visura).collegamenti) == 1
    assert _importa(pg_session, visura).collegamenti_creati == 1
