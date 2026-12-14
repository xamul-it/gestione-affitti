"""Partite: amounts on one or more beni, shares from the roles of the beni, reminders."""
from datetime import date
from decimal import Decimal
from fractions import Fraction

import pytest

from app.core.platform.models import Scadenza, StatoScadenza
from contabilita.schemas.partite import PartitaIn
from contabilita.services import partite
from immobili.services.relazioni_bene import crea_relazione_bene

from .aiuti import soggetto, unita

pytestmark = pytest.mark.integration
T = "tenant_qa_test"


def _diritto(db, bene, s, tipo="proprieta", quota="1/1"):
    crea_relazione_bene(db, T, None, bene.id, s.id, tipo, quota=quota)
    db.flush()


def _quote(p):
    return {(q.soggetto_id, q.ruolo): (Fraction(q.numeratore, q.denominatore), q.importo, q.manuale) for q in p.quote}


def _dati(**kw):
    base = dict(direzione="USCITA", voce_codice="IMU", descrizione="IMU 2026 acconto", importo=Decimal("1000.00"),
                data_scadenza=date(2026, 6, 16))
    base.update(kw)
    return PartitaIn(**base)


@pytest.fixture(autouse=True)
def _voci(db_session):
    from contabilita.services.voci import sincronizza_voci
    sincronizza_voci(db_session, T)


def test_partita_due_beni_quote_pesate(db_session):
    mario, lucia = soggetto(db_session), soggetto(db_session, "Lucia", "Bianchi")
    a, b = unita(db_session), unita(db_session)
    _diritto(db_session, a, mario)
    _diritto(db_session, b, mario, quota="1/2")
    _diritto(db_session, b, lucia, quota="1/2")
    p = partite.crea_partita(db_session, _dati(beni=[{"bene_id": a.id, "importo": "600"},
                                                     {"bene_id": b.id, "importo": "400"}]), user_id=1)
    q = _quote(p)
    assert q[(mario.id, "proprieta")][:2] == (Fraction(4, 5), Decimal("800.00"))
    assert q[(lucia.id, "proprieta")][:2] == (Fraction(1, 5), Decimal("200.00"))
    assert p.quote_da_completare is False
    assert p.stato == "APERTA" and p.origine == "MANUALE"


def test_un_bene_senza_importo_prende_tutto(db_session):
    mario, a = soggetto(db_session), unita(db_session)
    _diritto(db_session, a, mario)
    p = partite.crea_partita(db_session, _dati(beni=[{"bene_id": a.id}]), user_id=1)
    assert [(b.bene_id, b.importo) for b in p.beni] == [(a.id, Decimal("1000.00"))]


def test_bene_senza_titolari_quote_da_completare(db_session):
    a = unita(db_session)
    p = partite.crea_partita(db_session, _dati(beni=[{"bene_id": a.id}]), user_id=1)
    assert p.id and p.quote_da_completare is True and p.quote == []


def test_quote_manuali_non_ricalcolate(db_session):
    mario, lucia, a = soggetto(db_session), soggetto(db_session), unita(db_session)
    _diritto(db_session, a, mario)
    p = partite.crea_partita(db_session, _dati(beni=[{"bene_id": a.id}],
                                               quote=[{"soggetto_id": lucia.id, "ruolo": "pagante", "quota": "1/1"}]),
                             user_id=1)
    assert _quote(p) == {(lucia.id, "pagante"): (Fraction(1), Decimal("1000.00"), True)}
    p = partite.aggiorna_partita(db_session, p, _dati(importo=Decimal("500.00"), beni=[{"bene_id": a.id}]), user_id=1)
    assert _quote(p) == {(lucia.id, "pagante"): (Fraction(1), Decimal("500.00"), True)}


def test_quote_manuali_devono_sommare_uno(db_session):
    a, b = soggetto(db_session), soggetto(db_session)
    with pytest.raises(partite.ErrorePartita):
        partite.crea_partita(db_session, _dati(quote=[{"soggetto_id": a.id, "ruolo": "x", "quota": "1/2"},
                                                      {"soggetto_id": b.id, "ruolo": "x", "quota": "1/3"}]), user_id=1)


def test_senza_beni_e_senza_quote_da_completare(db_session):
    p = partite.crea_partita(db_session, _dati(), user_id=1)
    assert p.quote_da_completare is True


def test_beni_non_sommano_importo_400(db_session):
    a, b = unita(db_session), unita(db_session)
    with pytest.raises(partite.ErrorePartita):
        partite.crea_partita(db_session, _dati(beni=[{"bene_id": a.id, "importo": "600"},
                                                     {"bene_id": b.id, "importo": "300"}]), user_id=1)


def test_scadenza_aperta_e_chiusa(db_session):
    p = partite.crea_partita(db_session, _dati(), user_id=1)
    s = db_session.get(Scadenza, p.scadenza_id)
    assert s.stato == StatoScadenza.ATTIVA and s.data_scadenza == date(2026, 6, 16)
    assert (s.modulo, s.entity_type, s.entity_id) == ("contabilita", "PARTITA", p.id)
    partite.annulla_partita(db_session, p, user_id=1, nota="errata")
    assert p.stato == "ANNULLATA" and p.annullata is True
    assert db_session.get(Scadenza, p.scadenza_id).stato == StatoScadenza.CANCELLATA


def test_modifica_partita_da_modulo_segna_a_mano(db_session):
    p = partite.crea_partita(db_session, _dati(), user_id=1, origine="MODULO", chiave_origine="finto:x:1")
    partite.aggiorna_partita(db_session, p, _dati(importo=Decimal("900.00")), user_id=1)
    assert p.modificata_a_mano is True


def test_bene_inesistente_404(db_session):
    with pytest.raises(partite.ErrorePartita) as e:
        partite.crea_partita(db_session, _dati(beni=[{"bene_id": 999999999}]), user_id=1)
    assert e.value.status == 404
