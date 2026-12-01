"""
Rurality annotation of a unit and the warning on a FONDO (issue #6).
Plan: docs/superpowers/plans/2026-11-27-beni-fase4b-documenti-interfaccia.md, Task 8.
"""
import importlib.util
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.auth.dependencies import get_current_active_user
from app.core.auth.models import Permission, Role, User
from app.core.database import get_db, get_tenant_schema
from app.main import app
from immobili.models import CategoriaCatastale, Terreno, UnitaImmobiliare
from immobili.services.raggruppamenti import crea_raggruppamento, sposta_bene
from tests.integration.conftest import TEST_TENANT

pytestmark = pytest.mark.integration

MIGRATION = Path(__file__).resolve().parents[4] / "modules" / "immobili" / "migrations" / "2026120101_ruralita_unita.py"
SCHEMA = "tenant_pytest_ruralita"


def _as(*perms):
    user = User(id=1, username="t", is_superuser=False, is_active=True,
                roles=[Role(name="r", permissions=[Permission(name=p) for p in perms])])
    app.dependency_overrides[get_current_active_user] = lambda: user


@pytest.fixture
def ctx(db_session, unique_suffix):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_tenant_schema] = lambda: TEST_TENANT
    _as("immobile.view", "immobile.edit", "immobile.create", "terreno.view")
    fondo = crea_raggruppamento(db_session, "FONDO", f"Fondo {unique_suffix}")

    def unita(codice, categoria="A/3", ruralita=None, ramo=fondo):
        cat = db_session.query(CategoriaCatastale).filter_by(codice=categoria).one().id if categoria else None
        u = UnitaImmobiliare(codice=f"{codice}-{unique_suffix}", tipo="Casa", indirizzo="Via A 1", citta="Forlì",
                             categoria_catastale_id=cat, ruralita=ruralita)
        db_session.add(u)
        db_session.flush()
        sposta_bene(db_session, u, ramo.id)
        return u

    try:
        with TestClient(app) as client:
            yield client, db_session, fondo, unita
    finally:
        for dep in (get_db, get_tenant_schema, get_current_active_user):
            app.dependency_overrides.pop(dep, None)


def _avvisi(client, ramo):
    return client.get(f"/api/v1/raggruppamenti/{ramo.id}").json()["avvisi"]


def _avviso(u):
    return f"{u.codice}: non risulta fabbricato rurale (né categoria D/10 né annotazione di ruralità)"


def test_avviso_senza_annotazione(ctx):
    client, _, fondo, unita = ctx
    b, a = unita("B", categoria=None), unita("A")
    assert _avvisi(client, fondo) == [_avviso(a), _avviso(b)]


@pytest.mark.parametrize("categoria, ruralita", [
    ("A/3", "ABITATIVA"), ("C/2", "STRUMENTALE"), ("D/10", None),
])
def test_rurale_senza_avviso(ctx, categoria, ruralita):
    client, _, fondo, unita = ctx
    unita("A", categoria, ruralita)
    assert _avvisi(client, fondo) == []


def test_a6_non_basta(ctx):
    """Only D/10 is rural by category (DM 26/7/2012 art. 1 c. 2): any other one needs the annotation."""
    client, _, fondo, unita = ctx
    u = unita("A", "A/6")
    assert _avvisi(client, fondo) == [_avviso(u)]


def test_conta_tutto_il_sottoalbero(ctx):
    client, db, fondo, unita = ctx
    edificio = crea_raggruppamento(db, "EDIFICIO", "Casa colonica", padre_id=fondo.id)
    u = unita("A", ramo=edificio)
    assert _avvisi(client, fondo) == [_avviso(u)]
    assert _avvisi(client, edificio) == []


def test_terreni_senza_avviso(ctx, unique_suffix):
    client, db, fondo, _ = ctx
    t = Terreno(codice=f"T-{unique_suffix}", comune="Forlì", provincia="FC")
    db.add(t)
    db.flush()
    sposta_bene(db, t, fondo.id)
    assert _avvisi(client, fondo) == []


def test_unita_non_visibile_non_compare(ctx):
    client, _, fondo, unita = ctx
    unita("A")
    _as("terreno.view")
    assert _avvisi(client, fondo) == []


# --- the field ------------------------------------------------------------------

def test_crea_e_modifica(ctx, unique_suffix):
    client, *_ = ctx
    dati = {"codice": f"RU-{unique_suffix}", "tipo": "Casa", "indirizzo": "Via A 1", "citta": "Forlì"}
    res = client.post("/api/v1/unita-immobiliari/", json={**dati, "ruralita": "ABITATIVA"})
    assert res.status_code == 201 and res.json()["ruralita"] == "ABITATIVA"
    url = f"/api/v1/unita-immobiliari/{res.json()['id']}"
    assert client.put(url, json={"tipo": "Villa"}).json()["ruralita"] == "ABITATIVA"
    assert client.put(url, json={"ruralita": ""}).json()["ruralita"] is None
    assert client.put(url, json={"ruralita": "STRUMENTALE"}).json()["ruralita"] == "STRUMENTALE"


@pytest.mark.parametrize("valore", ["RURALE", "abitativa"])
def test_valore_non_valido(ctx, unique_suffix, valore):
    client, _, _, unita = ctx
    u = unita("A")
    dati = {"codice": f"RU-{unique_suffix}", "tipo": "Casa", "indirizzo": "Via A 1", "citta": "Forlì", "ruralita": valore}
    for res in (client.post("/api/v1/unita-immobiliari/", json=dati),
                client.put(f"/api/v1/unita-immobiliari/{u.id}", json={"ruralita": valore})):
        assert res.status_code == 422 and "Ruralità non valida" in res.text


# --- migration ------------------------------------------------------------------

def test_migrazione_idempotente(db_session):
    spec = importlib.util.spec_from_file_location("migrazione_ruralita", MIGRATION)
    migrazione = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migrazione)
    conn = db_session.connection()
    conn.execute(text(f"CREATE SCHEMA {SCHEMA}"))
    conn.execute(text(f"SET search_path TO {SCHEMA}, public"))
    conn.execute(text("CREATE TABLE immo_unita_immobiliari (id INTEGER PRIMARY KEY)"))
    conn.execute(text("INSERT INTO immo_unita_immobiliari VALUES (1)"))
    migrazione.aggiungi_colonna(conn)
    migrazione.aggiungi_colonna(conn)
    assert conn.execute(text("SELECT id, ruralita FROM immo_unita_immobiliari")).all() == [(1, None)]
