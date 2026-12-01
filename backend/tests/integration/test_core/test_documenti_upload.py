"""POST /documenti/upload with real multipart bodies: one file, several files, legacy single file."""
import pytest
from fastapi.testclient import TestClient

from app.core.auth.dependencies import get_current_active_user
from app.core.auth.models import User
from app.core.database import get_db, get_tenant_schema
from app.core.file_storage import file_storage
from app.core.platform_services.document_type_sync import sync_document_types
from app.core.platform_services.scadenze_collegate import utente_sistema
from app.main import app
from immobili.__manifest__ import manifest as immobili_manifest
from tests.integration.conftest import TEST_TENANT

pytestmark = pytest.mark.integration

PDF = ("doc.pdf", b"%PDF-1.4 prova", "application/pdf")


@pytest.fixture
def client(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(file_storage, "base_path", tmp_path)
    sync_document_types(db_session, {"immobili": immobili_manifest})
    admin = User(id=utente_sistema(db_session), username="admin-test", is_superuser=True, is_active=True, roles=[])
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_tenant_schema] = lambda: TEST_TENANT
    app.dependency_overrides[get_current_active_user] = lambda: admin
    try:
        with TestClient(app) as c:
            yield c
    finally:
        for dep in (get_db, get_tenant_schema, get_current_active_user):
            app.dependency_overrides.pop(dep, None)


@pytest.mark.parametrize("campi, attesi", [
    ([("files", PDF)], 1),
    ([("files", PDF), ("files", ("retro.pdf", b"%PDF-1.4 retro", "application/pdf"))], 2),
    ([("file", PDF)], 1),
])
def test_upload(client, campi, attesi):
    res = client.post("/api/v1/documenti/upload", files=campi,
                      data={"entity_type": "IMMOBILE", "entity_id": 1, "tipo_codice": "ALTRO_IMMOBILE"})
    assert res.status_code == 201, res.text
    assert len(res.json()["files"]) == attesi


def test_upload_senza_file(client):
    res = client.post("/api/v1/documenti/upload",
                      data={"entity_type": "IMMOBILE", "entity_id": 1, "tipo_codice": "ALTRO_IMMOBILE"})
    assert res.status_code == 422 and res.json()["detail"] == "Nessun file caricato"
