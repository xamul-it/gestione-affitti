"""API of partite and movements; a partita is visible only with the .view of the type of every bene."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

from contabilita.routes.movimenti import MovimentoIn, elenca_movimenti_conto, registra_movimento
from contabilita.routes.partite import elenca_partite, leggi_partita, crea_partita_api
from contabilita.schemas.partite import PartitaIn
from contabilita.models import Conto

from .aiuti import ADMIN, soggetto, terreno, unita, utente

pytestmark = pytest.mark.integration
T = "tenant_qa_test"
DESC = "API-PARTITA"


@pytest.fixture(autouse=True)
def _voci(db_session):
    from contabilita.services.voci import sincronizza_voci
    sincronizza_voci(db_session, T)


def _crea(db, beni=(), importo="100.00", scadenza=None, direzione="ENTRATA", voce="CANONE_LOCAZIONE", desc=DESC, **kw):
    dati = PartitaIn(direzione=direzione, voce_codice=voce, descrizione=desc, importo=Decimal(importo),
                     data_scadenza=scadenza, beni=[{"bene_id": b.id} for b in beni], **kw)
    return crea_partita_api(dati=dati, db=db, current_user=ADMIN)


def _elenca(db, user=ADMIN, **filtri):
    base = dict(stato=None, in_ritardo=None, direzione=None, bene_id=None, soggetto_id=None, voce=None, anno=None,
                origine=None, quote_da_completare=None, offset=0, limit=200)
    base.update(filtri)
    return elenca_partite(**base, db=db, current_user=user)


def _mie(r):
    return [v for v in r["voci"] if v["descrizione"] == DESC]


def test_elenco_filtri_e_in_ritardo(db_session):
    u = unita(db_session)
    ieri = date.today() - timedelta(days=1)
    vecchia = _crea(db_session, [u], scadenza=ieri, competenza_dal=date(2025, 3, 1))
    futura = _crea(db_session, [u], scadenza=date.today() + timedelta(days=30), direzione="USCITA", voce="IMU",
                   importo="40.00")
    r = _elenca(db_session, bene_id=u.id)
    assert {v["id"] for v in r["voci"]} == {vecchia["id"], futura["id"]}
    v = next(x for x in r["voci"] if x["id"] == vecchia["id"])
    assert (v["in_ritardo"], v["residuo"], v["beni"][0]["codice"]) == (True, Decimal("100.00"), u.codice)
    assert [x["id"] for x in _elenca(db_session, bene_id=u.id, in_ritardo=True)["voci"]] == [vecchia["id"]]
    assert [x["id"] for x in _elenca(db_session, bene_id=u.id, anno=2025)["voci"]] == [vecchia["id"]]
    assert [x["id"] for x in _elenca(db_session, bene_id=u.id, direzione="USCITA")["voci"]] == [futura["id"]]
    assert r["totali"] == {"entrate_aperte": Decimal("100.00"), "uscite_aperte": Decimal("40.00")}
    assert r["totale"] == 2


def test_totali_solo_visibili(db_session):
    u, t = unita(db_session), terreno(db_session)
    _crea(db_session, [u], importo="70.00")
    _crea(db_session, [t], importo="30.00")
    _crea(db_session, [u, t][:1], importo="5.00", desc="ALTRA")
    solo_terreni = utente("contabilita.view", "terreno.view")
    r = _elenca(db_session, user=solo_terreni, voce="CANONE_LOCAZIONE")
    mie = _mie(r)
    assert [v["beni"][0]["bene_id"] for v in mie] == [t.id]
    tutte = _elenca(db_session, voce="CANONE_LOCAZIONE")
    assert tutte["totali"]["entrate_aperte"] - r["totali"]["entrate_aperte"] >= Decimal("75.00")
    assert all(b["bene_id"] != u.id for v in r["voci"] for b in v["beni"])


def test_dettaglio_non_visibile_404(db_session):
    u = unita(db_session)
    p = _crea(db_session, [u])
    with pytest.raises(HTTPException) as e:
        leggi_partita(partita_id=p["id"], db=db_session, current_user=utente("contabilita.view", "terreno.view"))
    assert e.value.status_code == 404
    assert leggi_partita(partita_id=p["id"], db=db_session,
                         current_user=utente("contabilita.view", "immobile.view"))["id"] == p["id"]


def test_partita_senza_beni_visibile_a_chi_ha_contabilita(db_session):
    p = _crea(db_session)
    d = leggi_partita(partita_id=p["id"], db=db_session, current_user=utente("contabilita.view"))
    assert d["id"] == p["id"] and d["dati_origine_diversi"] is False


def test_registra_movimento_api(db_session):
    u, mario = unita(db_session), soggetto(db_session)
    p = _crea(db_session, [u], quote=[{"soggetto_id": mario.id, "ruolo": "locatore", "quota": "1/1"}])
    c = Conto(nome="Conto API")
    db_session.add(c)
    db_session.flush()
    m = registra_movimento(dati=MovimentoIn(conto_id=c.id, data=date(2026, 1, 7), importo=Decimal("60"),
                                            descrizione="Bonifico", abbinamenti=[{"partita_id": p["id"], "importo": "60"}]),
                           db=db_session, current_user=ADMIN)
    assert m["importo"] == Decimal("60.00")
    d = leggi_partita(partita_id=p["id"], db=db_session, current_user=ADMIN)
    assert (d["stato"], d["residuo"]) == ("PARZIALE", Decimal("40.00"))
    assert [(a["movimento_id"], a["conto"], a["importo"]) for a in d["abbinamenti"]] == [(m["id"], "Conto API", Decimal("60.00"))]
    assert d["quote"][0]["nome"] == "Mario Rossi" and d["quote"][0]["quota"] == "1/1"
    movs = elenca_movimenti_conto(conto_id=c.id, dal=None, al=None, db=db_session, current_user=ADMIN)
    assert movs[0]["abbinamenti"][0]["partita_id"] == p["id"]
    with pytest.raises(HTTPException) as e:
        registra_movimento(dati=MovimentoIn(conto_id=c.id, data=date(2026, 1, 7), importo=Decimal("60"),
                                            descrizione="Bonifico", abbinamenti=[{"partita_id": p["id"], "importo": "60"}]),
                           db=db_session, current_user=ADMIN)
    assert e.value.status_code == 400


def test_permesso_create_richiesto():
    """The POST /partite and POST /movimenti routes refuse a user with contabilita.view only."""
    from contabilita.routes import movimenti as rm, partite as rp
    for router, path in ((rp.router, "/contabilita/partite"), (rm.router, "/contabilita/movimenti")):
        rotta = next(r for r in router.routes if r.path == path and "POST" in r.methods)
        controlli = [d.call for d in rotta.dependant.dependencies if d.call.__name__ == "permission_checker"]
        assert controlli
        with pytest.raises(HTTPException) as e:
            for c in controlli:
                c(current_user=utente("contabilita.view"))
        assert e.value.status_code == 403
        for c in controlli:
            c(current_user=utente("contabilita.view", "contabilita.create"))


def _movimento_su_unita(db):
    u = unita(db)
    p = _crea(db, [u])
    c = Conto(nome="Conto visibilità")
    db.add(c)
    db.flush()
    m = registra_movimento(dati=MovimentoIn(conto_id=c.id, data=date(2026, 1, 7), importo=Decimal("100"),
                                            descrizione="Bonifico", abbinamenti=[{"partita_id": p["id"], "importo": "100"}]),
                           db=db, current_user=ADMIN)
    return c, m, p


def test_movimenti_non_mostrano_partite_non_visibili(db_session):
    c, m, p = _movimento_su_unita(db_session)
    solo_terreni = utente("contabilita.view", "terreno.view")
    movs = elenca_movimenti_conto(conto_id=c.id, dal=None, al=None, db=db_session, current_user=solo_terreni)
    a = movs[0]["abbinamenti"][0]
    assert (a["partita_id"], a["descrizione"], a["nascosta"], a["importo"]) == (None, None, True, Decimal("100.00"))
    assert (movs[0]["descrizione"], movs[0]["controparte_testo"], movs[0]["note"]) == (
        "Movimento su partite non visibili", None, None)


def test_elimina_movimento_con_partita_non_visibile_404(db_session):
    from contabilita.models import Movimento
    from contabilita.routes.movimenti import elimina_movimento_api
    c, m, p = _movimento_su_unita(db_session)
    with pytest.raises(HTTPException) as e:
        elimina_movimento_api(movimento_id=m["id"], db=db_session,
                              current_user=utente("contabilita.view", "contabilita.delete", "terreno.view"))
    assert e.value.status_code == 404
    assert db_session.get(Movimento, m["id"]) is not None
