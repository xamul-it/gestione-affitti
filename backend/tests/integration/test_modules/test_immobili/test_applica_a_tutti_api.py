"""
Preview and apply routes of a real right on every bene of a raggruppamento,
phase 5b of docs/superpowers/plans/2026-12-12-beni-fase5-selettore-applica-a-tutti.md, Task 5.
"""
import pytest
from fastapi.testclient import TestClient

from anagrafica_italiana.models import SoggettoAnagrafico
from anagrafica_italiana.models.soggetto_anagrafico import TipoSoggetto
from app.core.auth.dependencies import get_current_active_user
from app.core.auth.models import Permission, Role, User
from app.core.database import get_db, get_tenant_schema
from app.core.platform.models import Relazione
from app.main import app
from immobili.models import Terreno, TerrenoPorzione, UnitaImmobiliare
from immobili.services import applica_a_tutti as servizio
from immobili.services.raggruppamenti import crea_raggruppamento, sposta_bene
from immobili.services.relazioni_bene import crea_relazione_bene
from tests.integration.conftest import TEST_TENANT

pytestmark = pytest.mark.integration

TUTTI = ("immobile.view", "immobile.edit", "terreno.view", "terreno.edit", "soggetto.view", "soggetto.edit")


def _as(*perms):
    app.dependency_overrides[get_current_active_user] = lambda: User(
        id=1, username="t", is_superuser=False, is_active=True,
        roles=[Role(name="r", permissions=[Permission(name=p) for p in perms])])


@pytest.fixture
def ctx(db_session, unique_suffix):
    """Fondo F with a unit and a land parcel; two soggetti. Committed (to the test savepoint) so that
    a rollback in the route keeps the fixture."""
    s = unique_suffix
    f = crea_raggruppamento(db_session, "FONDO", f"AAA-F {s}")
    u = UnitaImmobiliare(codice=f"AAA-U-{s}", tipo="Appartamento", indirizzo="Via A 1", citta="Forlì")
    t = Terreno(codice=f"AAA-T-{s}", comune="Forlì", provincia="FC",
                porzioni=[TerrenoPorzione(qualita="SEMINATIVO", superficie_mq=1000)])
    soggetti = [SoggettoAnagrafico(tipo_soggetto=TipoSoggetto.PERSONA_FISICA, nome=f"N{i}", cognome=f"AAA{i}-{s}")
                for i in range(2)]
    db_session.add_all([u, t, *soggetti])
    db_session.flush()
    sposta_bene(db_session, u, f.id)
    sposta_bene(db_session, t, f.id)
    db_session.commit()
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_tenant_schema] = lambda: TEST_TENANT
    _as(*TUTTI)
    try:
        with TestClient(app) as client:
            yield client, db_session, f, u, t, soggetti
    finally:
        for dep in (get_db, get_tenant_schema, get_current_active_user):
            app.dependency_overrides.pop(dep, None)


def _url(ramo, conferma=False):
    return f"/api/v1/raggruppamenti/{ramo.id}/applica-diritto" + ("" if conferma else "/anteprima")


def _diritti(db, soggetto):
    return db.query(Relazione).filter(Relazione.soggetto_id == soggetto.id).count()


def test_anteprima_non_scrive(ctx):
    client, db, f, u, t, (s0, _) = ctx
    r = client.post(_url(f), json={"soggetto_id": s0.id, "tipo": "proprieta", "quota": "1/1"})
    assert r.status_code == 200, r.text
    assert {e["bene_id"] for e in r.json()["esiti"]} == {u.id, t.id}
    assert all(e["crea"] and e["motivo"] is None for e in r.json()["esiti"])
    assert _diritti(db, s0) == 0


def test_conferma_crea_e_restituisce_saltati(ctx):
    client, db, f, u, t, (s0, s1) = ctx
    crea_relazione_bene(db, TEST_TENANT, None, u.id, s1.id, "proprieta", quota="1/1")
    db.commit()
    r = client.post(_url(f, True), json={"soggetto_id": s0.id, "tipo": "proprieta", "quota": "1/2",
                                         "beni_attesi": [t.id]})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["creati"] == 1
    assert [(e["bene_id"], e["motivo"]) for e in body["saltati"]] == [(u.id, "Le quote supererebbero l'intero (3/2)")]
    assert db.query(Relazione).filter(Relazione.soggetto_id == s0.id, Relazione.entity_id == t.id).count() == 1


def test_conferma_409_se_anteprima_superata(ctx):
    client, db, f, u, t, (s0, _) = ctx
    r = client.post(_url(f, True), json={"soggetto_id": s0.id, "tipo": "proprieta", "quota": "1/1",
                                         "beni_attesi": [u.id]})
    assert r.status_code == 409
    assert r.json()["detail"] == "I beni del raggruppamento sono cambiati: rifai l'anteprima"
    assert _diritti(db, s0) == 0


def test_conferma_400_senza_beni(ctx, unique_suffix):
    client, db, _, _, _, (s0, _) = ctx
    vuoto = crea_raggruppamento(db, "ALTRO", f"AAA-vuoto {unique_suffix}")
    db.commit()
    r = client.post(_url(vuoto, True), json={"soggetto_id": s0.id, "tipo": "proprieta", "beni_attesi": []})
    assert r.status_code == 400
    assert r.json()["detail"] == "Nessun bene a cui applicare il diritto"


def test_conferma_rollback_su_errore(ctx, monkeypatch):
    client, db, f, u, t, (s0, _) = ctx
    originale = servizio.crea_relazione_bene
    chiamate = []

    def secondo_fallisce(*args, **kwargs):
        chiamate.append(1)
        if len(chiamate) == 2:
            raise ValueError("errore simulato")
        return originale(*args, **kwargs)

    monkeypatch.setattr(servizio, "crea_relazione_bene", secondo_fallisce)
    r = client.post(_url(f, True), json={"soggetto_id": s0.id, "tipo": "proprieta", "quota": "1/1",
                                         "beni_attesi": [u.id, t.id]})
    assert r.status_code == 400
    assert "errore simulato" in r.json()["detail"]
    assert len(chiamate) == 2
    assert _diritti(db, s0) == 0


def test_403_senza_edit_di_ogni_tipo(ctx):
    client, _, f, u, t, (s0, _) = ctx
    _as("immobile.view", "immobile.edit", "terreno.view", "soggetto.view", "soggetto.edit")
    for conferma in (False, True):
        r = client.post(_url(f, conferma), json={"soggetto_id": s0.id, "tipo": "proprieta", "beni_attesi": [u.id, t.id]})
        assert r.status_code == 403


def test_403_senza_soggetto_edit(ctx):
    client, _, f, u, t, (s0, _) = ctx
    _as("immobile.view", "immobile.edit", "terreno.view", "terreno.edit", "soggetto.view")
    for conferma in (False, True):
        r = client.post(_url(f, conferma), json={"soggetto_id": s0.id, "tipo": "proprieta", "beni_attesi": [u.id, t.id]})
        assert r.status_code == 403


def test_404_raggruppamento_inesistente(ctx):
    client, _, _, _, _, (s0, _) = ctx
    r = client.post("/api/v1/raggruppamenti/999999999/applica-diritto/anteprima",
                    json={"soggetto_id": s0.id, "tipo": "proprieta"})
    assert r.status_code == 404
