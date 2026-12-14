"""Catalogue of voci: base voci of contabilita plus the voci_economiche declared by the enabled modules."""
import pytest

from app.core.platform_services import obbligazioni
from contabilita.models import Voce
from contabilita.services.voci import VOCI_BASE, sincronizza_voci

pytestmark = pytest.mark.integration

T = "tenant_qa_test"
VOCE_FINTA = {"codice": "FINTA_TASSA", "nome": "Tassa finta", "tipo": "COSTO", "natura": "IMPOSTA_SOGGETTO"}


def _moduli(monkeypatch, manifest):
    monkeypatch.setattr(obbligazioni, "_manifest_attivi", lambda db, tenant_schema: manifest)


def test_voci_base_create(db_session, monkeypatch):
    _moduli(monkeypatch, {})
    sincronizza_voci(db_session, T)
    imu = db_session.get(Voce, "IMU")
    assert (imu.tipo, imu.natura, imu.modulo, imu.attivo) == ("COSTO", "IMPOSTA_BENE", None, True)
    canone = db_session.get(Voce, "CANONE_LOCAZIONE")
    assert (canone.tipo, canone.natura) == ("RICAVO", "RICAVO_GODIMENTO")
    assert {v["codice"] for v in VOCI_BASE} >= {"TARI", "CONDOMINIO_STRAORDINARIO", "PICCOLA_MANUTENZIONE",
                                                "UTENZA_GAS", "ALTRO_COSTO", "ALTRO_RICAVO"}


def test_voce_dichiarata_da_modulo(db_session, monkeypatch):
    _moduli(monkeypatch, {"finto": {"voci_economiche": [VOCE_FINTA]}})
    report = sincronizza_voci(db_session, T)
    v = db_session.get(Voce, "FINTA_TASSA")
    assert (v.nome, v.tipo, v.natura, v.modulo, v.attivo) == ("Tassa finta", "COSTO", "IMPOSTA_SOGGETTO", "finto", True)
    assert "FINTA_TASSA" in report.creati


def test_voce_non_piu_dichiarata_disattivata(db_session, monkeypatch):
    _moduli(monkeypatch, {"finto": {"voci_economiche": [VOCE_FINTA]}})
    sincronizza_voci(db_session, T)
    _moduli(monkeypatch, {})
    report = sincronizza_voci(db_session, T)
    assert db_session.get(Voce, "FINTA_TASSA").attivo is False
    assert "FINTA_TASSA" in report.disattivati


def test_codice_dichiarato_da_due_moduli(db_session, monkeypatch):
    altra = dict(VOCE_FINTA, nome="Altra")
    _moduli(monkeypatch, {"zeta": {"voci_economiche": [altra]}, "alfa": {"voci_economiche": [VOCE_FINTA]}})
    report = sincronizza_voci(db_session, T)
    assert db_session.get(Voce, "FINTA_TASSA").modulo == "alfa"
    assert any("FINTA_TASSA" in e for e in report.errori)


def test_sincronizza_idempotente(db_session, monkeypatch):
    _moduli(monkeypatch, {"finto": {"voci_economiche": [VOCE_FINTA]}})
    sincronizza_voci(db_session, T)
    report = sincronizza_voci(db_session, T)
    assert (report.creati, report.aggiornati, report.disattivati) == ([], [], [])


def test_rotta_voci(db_session, monkeypatch):
    from types import SimpleNamespace
    from contabilita.routes.voci import elenca_voci

    _moduli(monkeypatch, {})
    sincronizza_voci(db_session, T)
    utente = SimpleNamespace(id=1, is_superuser=True, get_permissions=lambda: set())
    ricavi = elenca_voci(tipo="RICAVO", solo_attive=True, db=db_session, current_user=utente)
    assert "CANONE_LOCAZIONE" in [v["codice"] for v in ricavi]
    assert all(v["tipo"] == "RICAVO" for v in ricavi)
