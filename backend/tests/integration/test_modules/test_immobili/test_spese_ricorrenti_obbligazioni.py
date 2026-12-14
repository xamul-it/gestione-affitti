"""
Recurring expenses of immobili exposed as economic obligations (spec contabilita §4): immobili
keeps its simple "paid" flag without a gestore; with a gestore the payment is recorded there and
arrives back as an outcome.
"""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.core.platform.models import Scadenza, StatoScadenza
from app.core.platform_services import obbligazioni
from app.core.platform_services.obbligazioni import Esito
from immobili import economia
from immobili.models import Condominio, SpesaRicorrenteImmobile, UnitaImmobiliare
from immobili.routes.spese_ricorrenti import (create_spesa_ricorrente, delete_spesa_ricorrente,
                                              get_spese_ricorrenti, segna_pagato, update_spesa_ricorrente)
from immobili.schemas import SegnaPagatoRequest, SpesaRicorrenteCreate, SpesaRicorrenteUpdate

pytestmark = pytest.mark.integration
T = "tenant_qa_test"
ADMIN = SimpleNamespace(id=1, is_superuser=True, get_permissions=lambda: {"*"})
RICEVUTE: list = []


def _ricevi(db, tenant_schema, chiave):
    RICEVUTE.append(chiave)


@pytest.fixture(autouse=True)
def _pulisci():
    RICEVUTE.clear()


@pytest.fixture
def senza_gestore(senza_contabilita):
    pass


@pytest.fixture
def gestore_finto(senza_contabilita, monkeypatch):
    reale = obbligazioni._manifest_attivi
    monkeypatch.setattr(obbligazioni, "_manifest_attivi", lambda db, ts: {
        **reale(db, ts), "finto": {"gestore_obbligazioni": f"{__name__}:_ricevi"}})


@pytest.fixture
def unita(db_session):
    u = UnitaImmobiliare(codice="OBBL-SPRIC-1", tipo="Appartamento", indirizzo="Via Obbl 1", citta="Bologna")
    db_session.add(u)
    db_session.flush()
    return u


def _crea(db, bene_id=None, condominio_id=None, tipo="IMU", importo="450.00"):
    return create_spesa_ricorrente(SpesaRicorrenteCreate(
        bene_id=bene_id, condominio_id=condominio_id, tipo_spesa=tipo, responsabile="PROPRIETARIO", periodo="2026",
        rata="ACCONTO", importo=importo, data_scadenza="2026-06-16"), db=db, current_user=ADMIN)


def test_senza_contabilita_tutto_come_prima(db_session, senza_gestore, unita):
    partite_prima = db_session.execute(text("SELECT count(*) FROM cont_partite")).scalar()
    s = _crea(db_session, unita.id)
    assert s.pagamento_gestito_da is None
    s = segna_pagato(s.id, SegnaPagatoRequest(data_pagamento=date(2026, 6, 10)), db=db_session, current_user=ADMIN)
    assert s.pagato is True and s.data_pagamento == date(2026, 6, 10)
    assert db_session.execute(text("SELECT count(*) FROM cont_partite")).scalar() == partite_prima


def test_provider_espone_spesa_su_bene(db_session, senza_gestore, unita):
    s = _crea(db_session, unita.id)
    o = obbligazioni.leggi(db_session, T, f"immobili:spesa_ricorrente:{s.id}")
    assert (o.direzione, o.voce, o.importo, o.data_scadenza) == ("USCITA", "IMU", Decimal("450.00"), date(2026, 6, 16))
    assert o.descrizione == "IMU 2026 ACCONTO"
    assert [(b.bene_id, b.importo) for b in o.beni] == [(unita.id, Decimal("450.00"))]
    assert (o.titolari, o.scadenza_propria, o.link, o.pagato_importo) == (None, True, f"/beni/{unita.id}", Decimal("0"))
    altra = _crea(db_session, unita.id, tipo="BOLLETTA_STRANA")
    assert obbligazioni.leggi(db_session, T, f"immobili:spesa_ricorrente:{altra.id}").voce == "ALTRO_COSTO"
    chiavi = [x.chiave for x in obbligazioni.elenca(db_session, T, "immobili")]
    assert f"immobili:spesa_ricorrente:{s.id}" in chiavi


def test_provider_esclude_spesa_condominio(db_session, senza_gestore):
    c = Condominio(codice="OBBL-COND", nome="Condominio obbl", indirizzo="Via C 1", citta="Bologna")
    db_session.add(c)
    db_session.flush()
    s = _crea(db_session, condominio_id=c.id, tipo="CONDOMINIO")
    assert obbligazioni.leggi(db_session, T, f"immobili:spesa_ricorrente:{s.id}") is None
    assert f"immobili:spesa_ricorrente:{s.id}" not in [x.chiave for x in obbligazioni.elenca(db_session, T, "immobili")]


def test_scritture_avvisano_il_gestore(db_session, gestore_finto, unita):
    s = _crea(db_session, unita.id)
    assert s.pagamento_gestito_da == "finto"
    update_spesa_ricorrente(s.id, SpesaRicorrenteUpdate(importo="460.00"), db=db_session, current_user=ADMIN)
    delete_spesa_ricorrente(s.id, db=db_session, current_user=ADMIN)
    assert RICEVUTE == [f"immobili:spesa_ricorrente:{s.id}"] * 3


def test_con_gestore_segna_pagato_409(db_session, gestore_finto, unita):
    s = _crea(db_session, unita.id)
    with pytest.raises(HTTPException) as e:
        segna_pagato(s.id, SegnaPagatoRequest(), db=db_session, current_user=ADMIN)
    assert e.value.status_code == 409 and e.value.detail == "Il pagamento si registra in Contabilità"
    elenco = get_spese_ricorrenti(bene_id=unita.id, condominio_id=None, pagato=None, db=db_session, current_user=ADMIN)
    assert {x.pagamento_gestito_da for x in elenco} == {"finto"}


def test_esito_pagata_aggiorna_spesa(db_session, senza_gestore, unita):
    s = _crea(db_session, unita.id)
    chiave = f"immobili:spesa_ricorrente:{s.id}"
    economia.applica_esito(db_session, T, Esito(chiave, "PAGATA", Decimal("450.00"), date(2026, 6, 12)))
    assert (s.pagato, s.data_pagamento) == (True, date(2026, 6, 12))
    assert db_session.get(Scadenza, s.scadenza_id).stato == StatoScadenza.COMPLETATA
    economia.applica_esito(db_session, T, Esito(chiave, "PARZIALE", Decimal("100.00"), date(2026, 6, 12)))
    assert (s.pagato, s.data_pagamento) == (False, None)
    assert db_session.get(Scadenza, s.scadenza_id).stato == StatoScadenza.ATTIVA
    economia.applica_esito(db_session, T, Esito("immobili:spesa_ricorrente:999999999", "PAGATA", Decimal("1"), None))


def test_cancellazione_annulla(db_session, senza_gestore, unita):
    s = _crea(db_session, unita.id)
    chiave = f"immobili:spesa_ricorrente:{s.id}"
    delete_spesa_ricorrente(s.id, db=db_session, current_user=ADMIN)
    o = obbligazioni.leggi(db_session, T, chiave)
    assert o.annullata is True and o.importo == Decimal("0")


def test_spesa_condominio_con_gestore_si_segna_pagata(db_session, gestore_finto):
    c = Condominio(codice="OBBL-COND-2", nome="Condominio obbl 2", indirizzo="Via C 2", citta="Bologna")
    db_session.add(c)
    db_session.flush()
    s = _crea(db_session, condominio_id=c.id, tipo="CONDOMINIO")
    assert s.pagamento_gestito_da is None
    s = segna_pagato(s.id, SegnaPagatoRequest(data_pagamento=date(2026, 6, 10)), db=db_session, current_user=ADMIN)
    assert s.pagato is True and s.pagamento_gestito_da is None
