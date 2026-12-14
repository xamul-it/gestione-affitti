"""Manual receipts and payments matched to partite; partial payments; outcome to the owner module."""
from datetime import date
from decimal import Decimal

import pytest

from app.core.platform.models import Scadenza, StatoScadenza
from app.core.platform_services import obbligazioni
from contabilita.models import Conto, Movimento
from contabilita.schemas.partite import PartitaIn
from contabilita.services import movimenti, partite

pytestmark = pytest.mark.integration
T = "tenant_qa_test"
ESITI: list = []


def _applica_esito(db, tenant_schema, e):
    ESITI.append((e.stato, e.importo_pagato, e.data_ultimo_pagamento))


@pytest.fixture(autouse=True)
def _prepara(db_session):
    from contabilita.services.voci import sincronizza_voci
    sincronizza_voci(db_session, T)
    ESITI.clear()


@pytest.fixture
def conto(db_session):
    c = Conto(nome="Conto movimenti")
    db_session.add(c)
    db_session.flush()
    return c


def _partita(db, importo="500.00", direzione="ENTRATA", voce="CANONE_LOCAZIONE", **kw):
    return partite.crea_partita(db, PartitaIn(direzione=direzione, voce_codice=voce, descrizione="Canone",
                                              importo=Decimal(importo), data_scadenza=date(2026, 1, 5)),
                                user_id=1, **kw)


def _registra(db, conto, importo, abbinamenti, d=date(2026, 1, 7), direzione=None):
    return movimenti.registra(db, conto.id, d, Decimal(importo), "Bonifico",
                              [(p.id, Decimal(i)) for p, i in abbinamenti], user_id=1, direzione=direzione)


def test_incasso_parziale_poi_saldo(db_session, conto):
    p = _partita(db_session)
    m = _registra(db_session, conto, "300", [(p, "300")])
    assert m.importo == Decimal("300.00") and p.stato == "PARZIALE"
    assert movimenti.residuo(db_session, p) == Decimal("200.00")
    _registra(db_session, conto, "200", [(p, "200")])
    assert p.stato == "PAGATA"
    assert db_session.get(Scadenza, p.scadenza_id).stato == StatoScadenza.COMPLETATA


def test_pagamento_ha_segno_negativo(db_session, conto):
    p = _partita(db_session, direzione="USCITA", voce="IMU")
    m = _registra(db_session, conto, "500", [(p, "500")])
    assert m.importo == Decimal("-500.00") and p.stato == "PAGATA"


def test_un_bonifico_due_partite(db_session, conto):
    canone, spese = _partita(db_session), _partita(db_session, "80.00")
    _registra(db_session, conto, "580", [(canone, "500"), (spese, "80")])
    assert (canone.stato, spese.stato) == ("PAGATA", "PAGATA")


def test_abbinamento_oltre_residuo_400_nessun_movimento(db_session, conto):
    p = _partita(db_session)
    _registra(db_session, conto, "300", [(p, "300")])
    prima = db_session.query(Movimento).count()
    with pytest.raises(movimenti.ErroreMovimento) as e:
        _registra(db_session, conto, "300", [(p, "300")])
    assert e.value.status == 400 and "Canone" in str(e.value)
    assert db_session.query(Movimento).count() == prima


def test_abbinamenti_oltre_importo_movimento(db_session, conto):
    a, b = _partita(db_session), _partita(db_session)
    prima = db_session.query(Movimento).count()
    with pytest.raises(movimenti.ErroreMovimento):
        _registra(db_session, conto, "500", [(a, "300"), (b, "300")])
    assert db_session.query(Movimento).count() == prima


def test_partita_annullata_rifiutata(db_session, conto):
    p = _partita(db_session)
    partite.annulla_partita(db_session, p, 1, "no")
    with pytest.raises(movimenti.ErroreMovimento):
        _registra(db_session, conto, "100", [(p, "100")])


def test_direzioni_miste_400(db_session, conto):
    entrata, uscita = _partita(db_session), _partita(db_session, direzione="USCITA", voce="IMU")
    with pytest.raises(movimenti.ErroreMovimento) as e:
        _registra(db_session, conto, "600", [(entrata, "300"), (uscita, "300")])
    assert str(e.value) == "Un movimento non può incassare e pagare insieme"


def test_elimina_movimento_riapre_partita(db_session, conto):
    p = _partita(db_session)
    m = _registra(db_session, conto, "500", [(p, "500")])
    assert p.stato == "PAGATA"
    movimenti.elimina_movimento(db_session, m.id, user_id=1)
    assert p.stato == "APERTA"
    assert db_session.get(Scadenza, p.scadenza_id).stato in (StatoScadenza.ATTIVA, StatoScadenza.SCADUTA)


def test_abbina_e_rimuovi(db_session, conto):
    p = _partita(db_session)
    with pytest.raises(movimenti.ErroreMovimento):
        _registra(db_session, conto, "500", [])  # no partita: the direction must be given
    m = _registra(db_session, conto, "500", [], direzione="ENTRATA")
    a = movimenti.abbina(db_session, m.id, p.id, Decimal("200"), user_id=1)
    assert p.stato == "PARZIALE"
    with pytest.raises(movimenti.ErroreMovimento):
        movimenti.abbina(db_session, m.id, p.id, Decimal("301"), user_id=1)  # only 300 of the movement left
    movimenti.rimuovi_abbinamento(db_session, a.id, user_id=1)
    assert p.stato == "APERTA"


def test_esito_propagato_a_modulo(db_session, conto, monkeypatch):
    monkeypatch.setattr(obbligazioni, "_manifest_attivi", lambda db, ts: {
        "finto": {"obbligazioni_economiche": {"provider": f"{__name__}:_applica_esito",
                                              "esito": f"{__name__}:_applica_esito"}}})
    p = _partita(db_session, origine="MODULO", chiave_origine="finto:rata:1")
    assert ESITI == []
    _registra(db_session, conto, "300", [(p, "300")], d=date(2026, 1, 7))
    _registra(db_session, conto, "200", [(p, "200")], d=date(2026, 1, 9))
    assert ESITI == [("PARZIALE", Decimal("300.00"), date(2026, 1, 7)), ("PAGATA", Decimal("500.00"), date(2026, 1, 9))]
