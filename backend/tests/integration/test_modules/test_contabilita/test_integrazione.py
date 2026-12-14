"""contabilita as gestore of the module obligations: receive, update, differences, realignment."""
import dataclasses
from datetime import date
from decimal import Decimal
from fractions import Fraction

import pytest

from app.core.platform.models import Scadenza
from app.core.platform_services import obbligazioni
from app.core.platform_services.obbligazioni import BeneImporto, Obbligazione, Titolare
from contabilita import integrazione
from contabilita.models import Conto, Movimento, Partita
from contabilita.services import movimenti, partite

from .aiuti import soggetto, unita

pytestmark = pytest.mark.integration
T = "tenant_qa_test"
OBBL: dict = {}
ESITI: list = []


def _provider(db, tenant_schema, chiave):
    return [o for k, o in OBBL.items() if chiave is None or k == chiave]


def _esito(db, tenant_schema, e):
    ESITI.append(e)


@pytest.fixture(autouse=True)
def _prepara(db_session, monkeypatch):
    from contabilita.services.voci import sincronizza_voci
    OBBL.clear()
    ESITI.clear()
    monkeypatch.setattr(obbligazioni, "_manifest_attivi", lambda db, ts: {
        "finto": {"obbligazioni_economiche": {"provider": f"{__name__}:_provider", "esito": f"{__name__}:_esito"}},
        "contabilita": {"gestore_obbligazioni": "contabilita.integrazione:ricevi"}})
    sincronizza_voci(db_session, T)


def _obbl(chiave="finto:rata:1", **kw):
    base = dict(chiave=chiave, direzione="ENTRATA", voce="CANONE_LOCAZIONE", descrizione="Canone gennaio",
                importo=Decimal("500.00"), data_scadenza=date(2026, 1, 5), link="/finto/1")
    base.update(kw)
    OBBL[chiave] = Obbligazione(**base)
    return OBBL[chiave]


def _cambia(chiave="finto:rata:1", **kw):
    OBBL[chiave] = dataclasses.replace(OBBL[chiave], **kw)


def _partita(db, chiave="finto:rata:1"):
    return db.query(Partita).filter(Partita.chiave_origine == chiave).one_or_none()


def _conto(db):
    c = Conto(nome="Conto integrazione")
    db.add(c)
    db.flush()
    return c


def test_cambiata_crea_partita(db_session):
    mario, u = soggetto(db_session), unita(db_session)
    _obbl(beni=(BeneImporto(u.id, Decimal("500.00")),), titolari=(Titolare(mario.id, "locatore", Fraction(1)),))
    obbligazioni.cambiata(db_session, T, "finto:rata:1")
    p = _partita(db_session)
    assert (p.origine, p.importo, p.link_origine, p.stato) == ("MODULO", Decimal("500.00"), "/finto/1", "APERTA")
    assert [(q.soggetto_id, q.ruolo, q.importo, q.manuale) for q in p.quote] == [(mario.id, "locatore", Decimal("500.00"), False)]
    assert [b.bene_id for b in p.beni] == [u.id]
    obbligazioni.cambiata(db_session, T, "finto:rata:1")
    assert db_session.query(Partita).filter(Partita.chiave_origine == "finto:rata:1").count() == 1


def test_dati_cambiati_aggiornano_se_libera(db_session):
    _obbl()
    integrazione.ricevi(db_session, T, "finto:rata:1")
    _cambia(importo=Decimal("520.00"), descrizione="Canone gennaio (ISTAT)", data_scadenza=date(2026, 1, 10))
    integrazione.ricevi(db_session, T, "finto:rata:1")
    p = _partita(db_session)
    assert (p.importo, p.descrizione, p.data_scadenza, p.differenza_origine) == (
        Decimal("520.00"), "Canone gennaio (ISTAT)", date(2026, 1, 10), None)
    assert db_session.get(Scadenza, p.scadenza_id).data_scadenza == date(2026, 1, 10)


def test_importo_cambiato_su_partita_pagata_salva_differenza(db_session):
    _obbl()
    integrazione.ricevi(db_session, T, "finto:rata:1")
    p = _partita(db_session)
    movimenti.registra(db_session, _conto(db_session).id, date(2026, 1, 7), Decimal("300"), "b", [(p.id, Decimal("300"))], 1)
    _cambia(importo=Decimal("412.00"), descrizione="Canone ricalcolato")
    integrazione.ricevi(db_session, T, "finto:rata:1")
    assert (p.importo, p.differenza_origine, p.descrizione) == (Decimal("500.00"), Decimal("412.00"), "Canone gennaio")
    assert p.dati_origine_diversi is True


def test_modificata_a_mano_salva_differenza(db_session):
    from contabilita.schemas.partite import PartitaIn
    _obbl()
    integrazione.ricevi(db_session, T, "finto:rata:1")
    p = _partita(db_session)
    partite.aggiorna_partita(db_session, p, PartitaIn(direzione="ENTRATA", voce_codice="CANONE_LOCAZIONE",
                                                      descrizione="Canone gennaio", importo=Decimal("450.00"),
                                                      data_scadenza=date(2026, 1, 5)), 1)
    _cambia(importo=Decimal("510.00"))
    integrazione.ricevi(db_session, T, "finto:rata:1")
    assert (p.importo, p.differenza_origine) == (Decimal("450.00"), Decimal("510.00"))


def test_accetta_differenza(db_session):
    _obbl()
    integrazione.ricevi(db_session, T, "finto:rata:1")
    p = _partita(db_session)
    movimenti.registra(db_session, _conto(db_session).id, date(2026, 1, 7), Decimal("300"), "b", [(p.id, Decimal("300"))], 1)
    _cambia(importo=Decimal("412.00"))
    integrazione.ricevi(db_session, T, "finto:rata:1")
    integrazione.accetta_differenza(db_session, T, p, 1)
    assert (p.importo, p.differenza_origine, p.stato) == (Decimal("412.00"), None, "PARZIALE")
    _cambia(importo=Decimal("200.00"))
    integrazione.ricevi(db_session, T, "finto:rata:1")
    with pytest.raises(partite.ErrorePartita) as e:
        integrazione.accetta_differenza(db_session, T, p, 1)
    assert e.value.status == 409


def test_annullata_senza_abbinamenti_annulla(db_session):
    _obbl()
    integrazione.ricevi(db_session, T, "finto:rata:1")
    scadenza_id = _partita(db_session).scadenza_id
    _cambia(annullata=True)
    integrazione.ricevi(db_session, T, "finto:rata:1")
    assert _partita(db_session) is None  # nothing paid on it: removed, it would otherwise lose its beni
    from app.core.platform.models import StatoScadenza
    assert db_session.get(Scadenza, scadenza_id).stato == StatoScadenza.CANCELLATA


def test_annullata_con_abbinamenti_resta_segnalata(db_session):
    _obbl()
    integrazione.ricevi(db_session, T, "finto:rata:1")
    p = _partita(db_session)
    movimenti.registra(db_session, _conto(db_session).id, date(2026, 1, 7), Decimal("100"), "b", [(p.id, Decimal("100"))], 1)
    _cambia(annullata=True)
    integrazione.ricevi(db_session, T, "finto:rata:1")
    integrazione.ricevi(db_session, T, "finto:rata:1")
    assert p.stato == "PARZIALE"
    assert p.note.count("Annullata dal modulo: verificare") == 1


def test_riallinea_idempotente(db_session):
    _obbl()
    _obbl("finto:rata:2", importo=Decimal("80.00"), pagato_importo=Decimal("80.00"), pagato_il=date(2026, 1, 3))
    r1 = integrazione.riallinea(db_session, T, 1)
    conteggi = (db_session.query(Partita).count(), db_session.query(Movimento).count())
    r2 = integrazione.riallinea(db_session, T, 1)
    assert (r1["create"], r1["pagamenti_importati"]) == (2, 1)
    assert (r2["create"], r2["aggiornate"], r2["pagamenti_importati"]) == (0, 0, 0)
    assert (db_session.query(Partita).count(), db_session.query(Movimento).count()) == conteggi


def test_riallinea_importa_pagamento_semplice(db_session):
    _obbl(pagato_importo=Decimal("100.00"), importo=Decimal("100.00"), pagato_il=date(2026, 1, 3))
    integrazione.riallinea(db_session, T, 1)
    p = _partita(db_session)
    from contabilita.models import Abbinamento
    m = db_session.query(Movimento).join(Abbinamento, Abbinamento.movimento_id == Movimento.id) \
        .filter(Abbinamento.partita_id == p.id).one()
    assert m.conto_id == db_session.query(Conto.id).filter(Conto.tecnico.is_(True)).order_by(Conto.id).first()[0]
    assert (m.importo, m.data, p.stato) == (Decimal("100.00"), date(2026, 1, 3), "PAGATA")
    assert ESITI[-1].stato == "PAGATA"


def test_riallinea_conflitto_non_tocca(db_session):
    _obbl()
    integrazione.riallinea(db_session, T, 1)
    p = _partita(db_session)
    movimenti.registra(db_session, _conto(db_session).id, date(2026, 1, 7), Decimal("300"), "b", [(p.id, Decimal("300"))], 1)
    _cambia(pagato_importo=Decimal("500.00"))
    n = db_session.query(Movimento).count()
    r = integrazione.riallinea(db_session, T, 1)
    assert r["conflitti"] == ["finto:rata:1"] and db_session.query(Movimento).count() == n


def test_scadenza_propria_non_duplicata(db_session):
    _obbl(scadenza_propria=True)
    integrazione.ricevi(db_session, T, "finto:rata:1")
    p = _partita(db_session)
    assert p.scadenza_propria is True and p.scadenza_id is None


def test_modificata_a_mano_non_sovrascrive_descrizione(db_session):
    from contabilita.schemas.partite import PartitaIn
    _obbl()
    integrazione.ricevi(db_session, T, "finto:rata:1")
    p = _partita(db_session)
    partite.aggiorna_partita(db_session, p, PartitaIn(direzione="ENTRATA", voce_codice="CANONE_LOCAZIONE",
                                                      descrizione="Scritta da me", importo=Decimal("500.00"),
                                                      data_scadenza=date(2026, 1, 20)), 1)
    _cambia(descrizione="Canone dal modulo", data_scadenza=date(2026, 1, 8))
    integrazione.ricevi(db_session, T, "finto:rata:1")
    integrazione.riallinea(db_session, T, 1)
    assert (p.descrizione, p.data_scadenza, p.importo) == ("Scritta da me", date(2026, 1, 20), Decimal("500.00"))
    assert p.dati_origine_diversi is True and p.differenza_origine is None
    integrazione.accetta_differenza(db_session, T, p, 1)
    assert (p.descrizione, p.data_scadenza, p.dati_origine_diversi) == ("Canone dal modulo", date(2026, 1, 8), False)


def test_cambio_bene_su_partita_pagata_segnalato(db_session):
    a, b = unita(db_session), unita(db_session)
    _obbl(beni=(BeneImporto(a.id, Decimal("500.00")),))
    integrazione.ricevi(db_session, T, "finto:rata:1")
    p = _partita(db_session)
    movimenti.registra(db_session, _conto(db_session).id, date(2026, 1, 7), Decimal("100"), "b", [(p.id, Decimal("100"))], 1)
    _cambia(beni=(BeneImporto(b.id, Decimal("500.00")),))
    integrazione.ricevi(db_session, T, "finto:rata:1")
    assert [x.bene_id for x in p.beni] == [a.id] and p.dati_origine_diversi is True
    integrazione.accetta_differenza(db_session, T, p, 1)
    assert [x.bene_id for x in p.beni] == [b.id] and p.stato == "PARZIALE"


def test_modulo_torna_uguale_toglie_il_segnale(db_session):
    _obbl()
    integrazione.ricevi(db_session, T, "finto:rata:1")
    p = _partita(db_session)
    movimenti.registra(db_session, _conto(db_session).id, date(2026, 1, 7), Decimal("100"), "b", [(p.id, Decimal("100"))], 1)
    _cambia(importo=Decimal("450.00"))
    integrazione.ricevi(db_session, T, "finto:rata:1")
    assert p.differenza_origine == Decimal("450.00")
    _cambia(importo=Decimal("500.00"))
    integrazione.ricevi(db_session, T, "finto:rata:1")
    assert (p.differenza_origine, p.dati_origine_diversi) == (None, False)


def test_riallinea_annulla_partite_di_obbligazioni_sparite(db_session):
    _obbl()
    _obbl("finto:rata:2")
    integrazione.riallinea(db_session, T, 1)
    del OBBL["finto:rata:2"]
    integrazione.riallinea(db_session, T, 1)
    assert _partita(db_session, "finto:rata:2") is None
    assert _partita(db_session).stato == "APERTA"


def test_annullata_a_mano_non_riaperta(db_session):
    _obbl()
    integrazione.ricevi(db_session, T, "finto:rata:1")
    p = _partita(db_session)
    partite.annulla_partita(db_session, p, 1, "doppione")
    _cambia(descrizione="Canone gennaio bis")
    integrazione.riallinea(db_session, T, 1)
    assert p.stato == "ANNULLATA"


def test_annullata_dal_modulo_senza_pagamenti_rimossa(db_session):
    u = unita(db_session)
    _obbl(beni=(BeneImporto(u.id, Decimal("500.00")),))
    integrazione.ricevi(db_session, T, "finto:rata:1")
    _cambia(annullata=True)
    integrazione.ricevi(db_session, T, "finto:rata:1")
    assert _partita(db_session) is None


def test_pagamento_importato_non_cita_la_partita(db_session):
    _obbl(descrizione="Canone segreto", pagato_importo=Decimal("500.00"), pagato_il=date(2026, 1, 3))
    integrazione.riallinea(db_session, T, 1)
    m = db_session.query(Movimento).join(Conto).filter(Conto.tecnico.is_(True)).order_by(Movimento.id.desc()).first()
    assert "segreto" not in m.descrizione
