"""
Search of beni and raggruppamenti for the shared picker (GET /beni/cerca),
phase 5a of docs/superpowers/plans/2026-12-12-beni-fase5-selettore-applica-a-tutti.md.
"""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.auth.dependencies import get_current_active_user
from app.core.database import get_db, get_tenant_schema
from app.main import app
from immobili.models import Terreno, TerrenoPorzione, UnitaImmobiliare
from immobili.routes.beni import cerca_beni
from immobili.services.raggruppamenti import crea_raggruppamento, sposta_bene
from tests.integration.conftest import TEST_TENANT

pytestmark = pytest.mark.integration

UTENTE = SimpleNamespace(id=1, is_superuser=True, get_permissions=lambda: set())


def _utente(*permessi):
    return SimpleNamespace(id=2, is_superuser=False, get_permissions=lambda: set(permessi))


def _cerca(db, q=None, cosa="tutti", tipo_bene=None, escludi_ramo=None, solo_attivi=False,
           offset=0, limit=25, utente=UTENTE):
    return cerca_beni(q=q, cosa=cosa, tipo_bene=tipo_bene, escludi_ramo=escludi_ramo, solo_attivi=solo_attivi,
                      offset=offset, limit=limit, db=db, current_user=utente)


def _unita(db, codice, **extra):
    u = UnitaImmobiliare(codice=codice, tipo="Appartamento", indirizzo="Via Cerca 1", citta="Forlì", **extra)
    db.add(u)
    db.flush()
    return u


def test_cerca_unisce_beni_e_raggruppamenti(db_session, unique_suffix):
    s = unique_suffix
    ramo = crea_raggruppamento(db_session, "EDIFICIO", f"Edificio FORLX{s}")
    u = _unita(db_session, f"FORLX{s}-U")
    sposta_bene(db_session, u, ramo.id)
    r = _cerca(db_session, q=f"forlx{s}")
    assert r.totale == 2
    assert [(v.genere, v.id) for v in r.voci] == [("RAGGRUPPAMENTO", ramo.id), ("BENE", u.id)]
    assert r.voci[0].tipo_raggruppamento == "EDIFICIO"
    assert r.voci[0].etichetta == f"Edificio FORLX{s}"
    assert r.voci[1].tipo_bene == "UNITA"
    assert r.voci[1].etichetta.startswith(f"FORLX{s}-U · ")
    assert r.voci[1].percorso == f"Edificio FORLX{s}"
    assert r.altri is False


def test_cerca_foglio_particella(db_session, unique_suffix):
    t = Terreno(codice=f"CERCA-T-{unique_suffix}", comune="Forlì", provincia="FC", foglio="40", particella="154",
                porzioni=[TerrenoPorzione(qualita="SEMINATIVO", superficie_mq=10)])
    db_session.add(t)
    db_session.flush()
    r = _cerca(db_session, q="040/0154", cosa="beni", limit=100)
    assert t.id in {v.id for v in r.voci if v.genere == "BENE"}


def test_cerca_paginata(db_session, unique_suffix):
    for i in range(30):
        _unita(db_session, f"PAG{unique_suffix}-{i:02d}")
    prima = _cerca(db_session, q=f"PAG{unique_suffix}", cosa="beni", limit=25)
    assert len(prima.voci) == 25 and prima.totale == 30 and prima.altri is True
    seconda = _cerca(db_session, q=f"PAG{unique_suffix}", cosa="beni", offset=25, limit=25)
    assert len(seconda.voci) == 5 and seconda.altri is False
    assert {v.id for v in prima.voci}.isdisjoint({v.id for v in seconda.voci})


def test_cerca_solo_terreno_view_non_vede_unita(db_session, unique_suffix):
    _unita(db_session, f"SOLOT{unique_suffix}-U")
    t = Terreno(codice=f"SOLOT{unique_suffix}-T", comune="Forlì", provincia="FC",
                porzioni=[TerrenoPorzione(qualita="SEMINATIVO", superficie_mq=10)])
    db_session.add(t)
    db_session.flush()
    r = _cerca(db_session, q=f"SOLOT{unique_suffix}", utente=_utente("terreno.view"))
    assert [v.id for v in r.voci] == [t.id]
    assert all(v.tipo_bene != "UNITA" for v in r.voci)


def test_cerca_senza_permessi_403(db_session):
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        _cerca(db_session, q="x", utente=_utente("soggetto.view"))
    assert e.value.status_code == 403


def test_cerca_escludi_ramo_toglie_discendenti(db_session, unique_suffix):
    s = unique_suffix
    a = crea_raggruppamento(db_session, "COMPLESSO", f"ESC{s} A")
    b = crea_raggruppamento(db_session, "EDIFICIO", f"ESC{s} B", padre_id=a.id)
    c = crea_raggruppamento(db_session, "EDIFICIO", f"ESC{s} C", padre_id=b.id)
    d = crea_raggruppamento(db_session, "EDIFICIO", f"ESC{s} D")
    r = _cerca(db_session, q=f"ESC{s}", cosa="rami", escludi_ramo=a.id)
    ids = {v.id for v in r.voci}
    assert ids == {d.id}
    assert not ids & {a.id, b.id, c.id}
    assert _cerca(db_session, q=f"ESC{s}", cosa="rami").voci[2].percorso == f"ESC{s} A › ESC{s} B › ESC{s} C"


def test_cerca_non_mostra_raggruppamenti_archiviati(db_session, unique_suffix):
    ramo = crea_raggruppamento(db_session, "EDIFICIO", f"ARCH{unique_suffix}")
    ramo.attivo = False
    db_session.flush()
    assert _cerca(db_session, q=f"ARCH{unique_suffix}", cosa="rami").voci == []


def test_cerca_cosa_beni_non_restituisce_raggruppamenti(db_session, unique_suffix):
    crea_raggruppamento(db_session, "EDIFICIO", f"SOLOB{unique_suffix}")
    u = _unita(db_session, f"SOLOB{unique_suffix}-U")
    r = _cerca(db_session, q=f"SOLOB{unique_suffix}", cosa="beni")
    assert [(v.genere, v.id) for v in r.voci] == [("BENE", u.id)]


def test_cerca_solo_attivi_e_tipo_bene(db_session, unique_suffix):
    attiva = _unita(db_session, f"ATT{unique_suffix}-1")
    spenta = _unita(db_session, f"ATT{unique_suffix}-2")
    spenta.attivo = False
    db_session.flush()
    assert [v.id for v in _cerca(db_session, q=f"ATT{unique_suffix}", solo_attivi=True).voci] == [attiva.id]
    assert _cerca(db_session, q=f"ATT{unique_suffix}", tipo_bene="TERRENO").voci == []


def test_cerca_rotta_http_non_confusa_col_dettaglio(db_session, unique_suffix):
    u = _unita(db_session, f"HTTP{unique_suffix}")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_tenant_schema] = lambda: TEST_TENANT
    app.dependency_overrides[get_current_active_user] = lambda: UTENTE
    try:
        with TestClient(app) as client:
            r = client.get("/api/v1/beni/cerca", params={"q": f"HTTP{unique_suffix}", "cosa": "beni"})
            assert r.status_code == 200, r.text
            assert r.json()["voci"][0]["id"] == u.id
            assert client.get("/api/v1/beni/cerca", params={"limit": 101}).status_code == 422
    finally:
        for dep in (get_db, get_tenant_schema, get_current_active_user):
            app.dependency_overrides.pop(dep, None)
