"""End to end with the real modules: a recurring expense of immobili becomes a partita of contabilita,
the payment recorded in contabilita comes back to the expense."""
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException

from contabilita.models import Conto, Partita
from contabilita.services import movimenti
from immobili.routes.spese_ricorrenti import create_spesa_ricorrente, segna_pagato, update_spesa_ricorrente
from immobili.schemas import SegnaPagatoRequest, SpesaRicorrenteCreate, SpesaRicorrenteUpdate
from immobili.services.relazioni_bene import crea_relazione_bene

from .aiuti import ADMIN, soggetto, unita

pytestmark = pytest.mark.integration
T = "tenant_qa_test"


def test_filiera_spesa_ricorrente(db_session):
    from contabilita.services.voci import sincronizza_voci
    sincronizza_voci(db_session, T)
    mario, lucia, u = soggetto(db_session), soggetto(db_session, "Lucia", "Bianchi"), unita(db_session)
    for s in (mario, lucia):
        crea_relazione_bene(db_session, T, None, u.id, s.id, "proprieta", quota="1/2")
    spesa = create_spesa_ricorrente(SpesaRicorrenteCreate(
        bene_id=u.id, tipo_spesa="IMU", responsabile="PROPRIETARIO", periodo="2026", rata="SALDO",
        importo="801.00", data_scadenza="2026-12-16"), db=db_session, current_user=ADMIN)
    assert spesa.pagamento_gestito_da == "contabilita"
    p = db_session.query(Partita).filter(Partita.chiave_origine == f"immobili:spesa_ricorrente:{spesa.id}").one()
    assert (p.direzione, p.voce_codice, p.importo, p.scadenza_propria, p.scadenza_id) == (
        "USCITA", "IMU", Decimal("801.00"), True, None)
    assert sorted(q.importo for q in p.quote) == [Decimal("400.50"), Decimal("400.50")]

    update_spesa_ricorrente(spesa.id, SpesaRicorrenteUpdate(importo="800.00"), db=db_session, current_user=ADMIN)
    assert p.importo == Decimal("800.00")

    with pytest.raises(HTTPException):
        segna_pagato(spesa.id, SegnaPagatoRequest(), db=db_session, current_user=ADMIN)
    conto = Conto(nome="Conto filiera")
    db_session.add(conto)
    db_session.flush()
    movimenti.registra(db_session, conto.id, date(2026, 12, 10), Decimal("800.00"), "F24 IMU", [(p.id, Decimal("800.00"))], 1)
    db_session.refresh(spesa)
    assert (spesa.pagato, spesa.data_pagamento, p.stato) == (True, date(2026, 12, 10), "PAGATA")


def test_bene_con_partite_non_si_elimina(db_session):
    from contabilita.schemas.partite import PartitaIn
    from contabilita.services import partite
    from contabilita.services.voci import sincronizza_voci
    from immobili.models import UnitaImmobiliare
    from immobili.routes.immobili import delete_unita_immobiliare

    sincronizza_voci(db_session, T)
    u = unita(db_session)
    partite.crea_partita(db_session, PartitaIn(direzione="USCITA", voce_codice="IMU", descrizione="IMU",
                                               importo=Decimal("10"), beni=[{"bene_id": u.id}]), 1)
    with pytest.raises(HTTPException) as e:
        delete_unita_immobiliare(u.id, db=db_session, current_user=ADMIN)
    assert e.value.status_code == 409
    assert "Contabilità" in e.value.detail
    assert db_session.get(UnitaImmobiliare, u.id) is not None


def test_bene_con_sole_spese_non_pagate_si_elimina(db_session):
    from immobili.models import UnitaImmobiliare
    from immobili.routes.immobili import delete_unita_immobiliare
    from contabilita.services.voci import sincronizza_voci

    sincronizza_voci(db_session, T)
    u = unita(db_session)
    spesa = create_spesa_ricorrente(SpesaRicorrenteCreate(
        bene_id=u.id, tipo_spesa="TARI", responsabile="PROPRIETARIO", periodo="2026", importo="200.00",
        data_scadenza="2026-12-16"), db=db_session, current_user=ADMIN)
    p = db_session.query(Partita).filter(Partita.chiave_origine == f"immobili:spesa_ricorrente:{spesa.id}").one()
    delete_unita_immobiliare(u.id, db=db_session, current_user=ADMIN)
    pid = p.id
    db_session.expire_all()
    assert db_session.get(UnitaImmobiliare, u.id) is None
    assert db_session.get(Partita, pid) is None
