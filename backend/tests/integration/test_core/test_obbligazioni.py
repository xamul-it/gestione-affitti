"""
Core contract "obbligazioni economiche" (docs/superpowers/specs/2026-12-13-contabilita-design.md §1):
modules expose obligations with a provider, the core forwards changes to the gestore and the
payment outcome back to the owner module. Fake modules are declared through _manifest_attivi.
"""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.core.platform_services import obbligazioni
from app.core.platform_services.obbligazioni import Esito, Obbligazione

pytestmark = pytest.mark.integration

QUI = __name__  # the module as pytest registered it, so the hooks share RICEVUTE and ESITI
RICEVUTE: list = []
ESITI: list = []


def _provider(db, tenant_schema, chiave):
    tutte = [
        Obbligazione(chiave="finto:rata:1", direzione="ENTRATA", voce="CANONE_LOCAZIONE",
                     descrizione="Rata 1", importo=Decimal("100.00"), data_scadenza=date(2026, 12, 1)),
        Obbligazione(chiave="finto:rata:2", direzione="ENTRATA", voce="CANONE_LOCAZIONE",
                     descrizione="Rata 2", importo=Decimal("0"), data_scadenza=date(2026, 12, 1),
                     annullata=True),
    ]
    return [o for o in tutte if chiave is None or o.chiave == chiave]


def _applica_esito(db, tenant_schema, e):
    ESITI.append(e)


def _ricevi(db, tenant_schema, chiave):
    RICEVUTE.append(chiave)


MODULO_FINTO = {"obbligazioni_economiche": {"provider": f"{QUI}:_provider", "esito": f"{QUI}:_applica_esito",
                                            "tipi": [{"tipo": "rata", "nome": "Rata"}]},
                "voci_economiche": [{"codice": "FINTA", "nome": "Finta", "tipo": "RICAVO", "natura": "ALTRO"}]}
GESTORE_FINTO = {"gestore_obbligazioni": f"{QUI}:_ricevi"}


@pytest.fixture(autouse=True)
def _pulisci():
    RICEVUTE.clear()
    ESITI.clear()


def _attivi(monkeypatch, manifest):
    monkeypatch.setattr(obbligazioni, "_manifest_attivi", lambda db, tenant_schema: manifest)


def test_gestore_assente_e_cambiata_noop(db_session, monkeypatch):
    _attivi(monkeypatch, {"finto": MODULO_FINTO})
    assert obbligazioni.gestore(db_session, "tenant_qa_test") is None
    obbligazioni.cambiata(db_session, "tenant_qa_test", "finto:rata:1")
    assert RICEVUTE == []


def test_cambiata_inoltra_al_gestore(db_session, monkeypatch):
    _attivi(monkeypatch, {"finto": MODULO_FINTO, "gestore": GESTORE_FINTO})
    assert obbligazioni.gestore(db_session, "tenant_qa_test") == "gestore"
    obbligazioni.cambiata(db_session, "tenant_qa_test", "finto:rata:1")
    assert RICEVUTE == ["finto:rata:1"]


def test_leggi_e_elenca_dal_provider(db_session, monkeypatch):
    _attivi(monkeypatch, {"finto": MODULO_FINTO})
    assert obbligazioni.leggi(db_session, "tenant_qa_test", "finto:rata:1").importo == Decimal("100.00")
    assert obbligazioni.leggi(db_session, "tenant_qa_test", "finto:rata:9") is None
    elenco = obbligazioni.elenca(db_session, "tenant_qa_test", "finto")
    assert [o.chiave for o in elenco] == ["finto:rata:1", "finto:rata:2"]
    assert elenco[1].annullata is True
    assert obbligazioni.moduli_con_obbligazioni(db_session, "tenant_qa_test") == ["finto"]
    assert obbligazioni.voci_dichiarate(db_session, "tenant_qa_test") == {"finto": MODULO_FINTO["voci_economiche"]}


def test_esito_al_modulo_proprietario(db_session, monkeypatch):
    _attivi(monkeypatch, {"finto": MODULO_FINTO})
    e = Esito("finto:rata:1", "PAGATA", Decimal("100.00"), date(2026, 12, 1))
    obbligazioni.esito(db_session, "tenant_qa_test", e)
    assert ESITI == [e]


def test_modulo_non_attivo_ignorato(db_session, monkeypatch):
    _attivi(monkeypatch, {"finto": MODULO_FINTO})
    assert obbligazioni.leggi(db_session, "tenant_qa_test", "spento:rata:1") is None
    obbligazioni.esito(db_session, "tenant_qa_test", Esito("spento:rata:1", "PAGATA", Decimal("1"), None))
    assert ESITI == []
    assert obbligazioni.elenca(db_session, "tenant_qa_test", "spento") == []


def test_hook_non_importabile_fallisce(db_session, monkeypatch):
    _attivi(monkeypatch, {"rotto": {"gestore_obbligazioni": "non.esiste:ricevi"}})
    with pytest.raises(Exception):
        obbligazioni.cambiata(db_session, "tenant_qa_test", "finto:rata:1")


def test_rotta_gestore(db_session, monkeypatch):
    from app.core.routes.obbligazioni import leggi_gestore

    _attivi(monkeypatch, {"finto": MODULO_FINTO})
    utente = SimpleNamespace(id=1, is_superuser=True, get_permissions=lambda: set())
    assert leggi_gestore(db=db_session, tenant_schema="tenant_qa_test", current_user=utente) == {"gestore": None}
