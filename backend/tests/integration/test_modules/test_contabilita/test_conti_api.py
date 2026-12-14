"""Accounts (cont_conti) with owners and computed balance."""
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException

from contabilita.models import Movimento
from contabilita.routes.conti import crea_conto, elenca_conti, elimina_conto, leggi_conto
from contabilita.schemas.conti import ContoIn
from contabilita.services.conti import conto_tecnico, saldo

from .aiuti import ADMIN, soggetto

pytestmark = pytest.mark.integration


def _conto(db, intestatari, **extra):
    dati = ContoIn(nome=extra.pop("nome", "Conto prova"), intestatari=intestatari, **extra)
    return crea_conto(dati=dati, db=db, current_user=ADMIN)


def test_crea_conto_cointestato_parti_uguali(db_session):
    a, b = soggetto(db_session), soggetto(db_session, "Lucia", "Bianchi")
    c = _conto(db_session, [{"soggetto_id": a.id}, {"soggetto_id": b.id}], iban="it60 x054 2811 1010 0000 0123 456")
    assert sorted(i["quota"] for i in c["intestatari"]) == ["1/2", "1/2"]
    assert {i["nome"] for i in c["intestatari"]} == {"Mario Rossi", "Lucia Bianchi"}
    assert c["iban"] == "IT60X0542811101000000123456"


def test_quote_intestatari_non_sommano_uno(db_session):
    a, b = soggetto(db_session), soggetto(db_session)
    with pytest.raises(HTTPException) as e:
        _conto(db_session, [{"soggetto_id": a.id, "quota": "1/2"}, {"soggetto_id": b.id, "quota": "1/3"}])
    assert e.value.status_code == 400
    assert e.value.detail == "Le quote degli intestatari devono sommare 1"


def test_iban_non_valido(db_session):
    with pytest.raises(HTTPException) as e:
        _conto(db_session, [], iban="12345")
    assert e.value.status_code == 400


def test_saldo_conto(db_session):
    c = _conto(db_session, [], saldo_iniziale=Decimal("1000.00"), data_saldo_iniziale=date(2026, 1, 1))
    for d, imp in ((date(2026, 2, 1), "200.00"), (date(2026, 3, 1), "-50.00"), (date(2025, 12, 1), "999.00")):
        db_session.add(Movimento(conto_id=c["id"], data=d, importo=Decimal(imp), descrizione="m"))
    db_session.flush()
    assert saldo(db_session, c["id"]) == Decimal("1150.00")
    assert saldo(db_session, c["id"], al=date(2026, 2, 15)) == Decimal("1200.00")
    assert leggi_conto(conto_id=c["id"], db=db_session, current_user=ADMIN)["saldo"] == Decimal("1150.00")
    assert c["id"] in [x["id"] for x in elenca_conti(attivi=True, db=db_session, current_user=ADMIN)]


def test_elimina_conto_con_movimenti_409(db_session):
    c = _conto(db_session, [])
    db_session.add(Movimento(conto_id=c["id"], data=date(2026, 1, 1), importo=Decimal("1"), descrizione="m"))
    db_session.flush()
    with pytest.raises(HTTPException) as e:
        elimina_conto(conto_id=c["id"], db=db_session, current_user=ADMIN)
    assert e.value.status_code == 409
    assert e.value.detail == "Il conto ha movimenti: archivialo"


def test_elimina_conto_senza_movimenti(db_session):
    c = _conto(db_session, [])
    elimina_conto(conto_id=c["id"], db=db_session, current_user=ADMIN)
    with pytest.raises(HTTPException) as e:
        leggi_conto(conto_id=c["id"], db=db_session, current_user=ADMIN)
    assert e.value.status_code == 404


def test_conto_tecnico_unico(db_session):
    a = conto_tecnico(db_session)
    b = conto_tecnico(db_session)
    assert a.id == b.id and a.tecnico is True and a.intestatari == []
    assert a.nome == "Pagamenti registrati prima della contabilità"
