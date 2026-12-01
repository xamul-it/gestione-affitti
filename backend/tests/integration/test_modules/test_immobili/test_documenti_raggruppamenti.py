"""
Documents and deadlines on a raggruppamento.
Plan: docs/superpowers/plans/2026-11-27-beni-fase4b-documenti-interfaccia.md, Task 1.
"""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.auth.dependencies import get_current_active_user
from app.core.auth.models import User
from app.core.database import get_db, get_tenant_schema
from app.core.file_storage import file_storage
from app.core.platform.models import Documento, EntityType, Scadenza
from app.core.platform.models.scadenza import PrioritaScadenza, StatoScadenza
from app.core.platform_services.document_type_sync import sync_document_types
from app.core.platform_services.scadenze_collegate import utente_sistema
from app.main import app
from immobili.__manifest__ import manifest as immobili_manifest
from immobili.services.raggruppamenti import crea_raggruppamento
from tests.integration.conftest import TEST_TENANT

pytestmark = pytest.mark.integration

TIPI_RAMO = {"LIBRETTO_IMPIANTO", "CONFORMITA_IMPIANTO", "TITOLO_EDILIZIO", "AGIBILITA", "POLIZZA_FABBRICATO",
             "ESTRATTO_MAPPA", "CDU", "ALTRO_IMMOBILE"}


@pytest.fixture
def ctx(db_session, unique_suffix, tmp_path, monkeypatch):
    monkeypatch.setattr(file_storage, "base_path", tmp_path)
    sync_document_types(db_session, {"immobili": immobili_manifest})
    ramo = crea_raggruppamento(db_session, "EDIFICIO", f"Corte {unique_suffix}")
    admin = User(id=utente_sistema(db_session), username="admin-test", is_superuser=True, is_active=True, roles=[])
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_tenant_schema] = lambda: TEST_TENANT
    app.dependency_overrides[get_current_active_user] = lambda: admin
    try:
        with TestClient(app) as client:
            yield client, db_session, ramo
    finally:
        for dep in (get_db, get_tenant_schema, get_current_active_user):
            app.dependency_overrides.pop(dep, None)


def _upload(client, ramo, tipo, **extra):
    return client.post(
        "/api/v1/documenti/upload",
        data={"entity_type": "RAGGRUPPAMENTO", "entity_id": ramo.id, "tipo_codice": tipo, **extra},
        files=[("files", ("doc.pdf", b"%PDF-1.4 prova", "application/pdf"))],
    )


def _scadenza(db, ramo, stato=StatoScadenza.ATTIVA):
    s = Scadenza(modulo="immobili", entity_type="RAGGRUPPAMENTO", entity_id=ramo.id, titolo="Controllo",
                 data_scadenza=date.today() + timedelta(days=30), priorita=PrioritaScadenza.MEDIA,
                 stato=stato, creato_da=utente_sistema(db))
    db.add(s)
    db.flush()
    return s


def test_tipi_del_ramo(ctx):
    client, *_ = ctx
    tipi = client.get("/api/v1/documenti/tipi", params={"entity_type": "RAGGRUPPAMENTO"}).json()
    assert {t["codice"] for t in tipi if t["modulo"] == "immobili"} == TIPI_RAMO


def test_ape_su_ramo_rifiutato(ctx):
    client, db, ramo = ctx
    res = _upload(client, ramo, "APE")
    assert res.status_code == 422 and "non si applica" in res.json()["detail"]
    assert db.query(Documento).filter(Documento.entity_type == EntityType.RAGGRUPPAMENTO,
                                      Documento.entity_id == ramo.id).count() == 0


def test_libretto_su_ramo_crea_scadenza(ctx):
    client, db, ramo = ctx
    quando = date.today() + timedelta(days=200)
    res = _upload(client, ramo, "LIBRETTO_IMPIANTO", data_scadenza=quando.isoformat())
    assert res.status_code == 201, res.text
    s = db.query(Scadenza).filter(Scadenza.entity_type == "RAGGRUPPAMENTO", Scadenza.entity_id == ramo.id).one()
    assert (s.modulo, s.data_scadenza) == ("immobili", quando)


def test_etichetta_ramo(ctx):
    client, _, ramo = ctx
    assert _upload(client, ramo, "ALTRO_IMMOBILE").status_code == 201
    righe = client.get("/api/v1/documenti/", params={"entity_type": "RAGGRUPPAMENTO", "entity_id": ramo.id}).json()
    assert [r["entity_label"] for r in righe] == [f"{ramo.nome} (Edificio)"]


def test_delete_ramo_con_scadenza(ctx):
    client, db, ramo = ctx
    _scadenza(db, ramo)
    res = client.delete(f"/api/v1/raggruppamenti/{ramo.id}")
    assert res.status_code == 409
    assert res.json()["detail"] == "Il raggruppamento ha relazioni, documenti o scadenze: archivialo"


def test_delete_ramo_con_scadenza_annullata(ctx):
    """A cancelled deadline is a soft delete: it no longer holds the raggruppamento."""
    client, db, ramo = ctx
    _scadenza(db, ramo, StatoScadenza.CANCELLATA)
    assert client.delete(f"/api/v1/raggruppamenti/{ramo.id}").status_code == 204


def test_cancellabile(ctx):
    """A superseded document counts too: the history stays."""
    client, db, ramo = ctx
    url = f"/api/v1/raggruppamenti/{ramo.id}"
    assert client.get(url).json()["cancellabile"] is True
    doc_id = _upload(client, ramo, "AGIBILITA").json()["id"]
    db.get(Documento, doc_id).stato = "SOSTITUITO"
    db.flush()
    assert client.get(url).json()["cancellabile"] is False
