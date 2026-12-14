"""
Seeds of contabilita. No public data. With seed_test_data=True the tenant gets example data of
this module: an account owned by one soggetto, a manual rent partita of 500 € on one unit, a
receipt of 300 € matched to it (partita PARZIALE).

Self-contained: the soggetto and the unit are created here through the models of anagrafica and
immobili under this module's own codes (CONT-ESEMPIO-*). Idempotent: everything hangs off the
account named CONTO (scripts/tenant_prova.py reruns it).
"""
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

CONTO = "CONT-ESEMPIO Conto corrente"
UNITA = "CONT-ESEMPIO-U1"
CODICE_FISCALE = "SMPCNT80A01A944K"
NOTA_ESEMPIO = "Dato di esempio (contabilita)"


def seed_public(db):
    pass


def _soggetto(db: Session):
    from anagrafica_italiana.models import SoggettoAnagrafico
    s = db.query(SoggettoAnagrafico).filter(SoggettoAnagrafico.codice_fiscale == CODICE_FISCALE).first()
    if not s:
        s = SoggettoAnagrafico(codice_fiscale=CODICE_FISCALE, tipo_soggetto="PERSONA_FISICA", nome="Carla",
                               cognome="Esempio", note=NOTA_ESEMPIO, attivo=True)
        db.add(s)
        db.flush()
    return s


def _unita(db: Session):
    from immobili.models import UnitaImmobiliare
    u = db.query(UnitaImmobiliare).filter(UnitaImmobiliare.codice == UNITA).first()
    if not u:
        u = UnitaImmobiliare(codice=UNITA, tipo="Appartamento", indirizzo="Via dei Conti 1", citta="Bologna",
                             provincia="BO", descrizione="Unità di esempio del modulo contabilita")
        db.add(u)
        db.flush()
    return u


def seed_esempi(db: Session) -> dict:
    from ..models import Abbinamento, Conto, ContoIntestatario, Movimento, Partita, PartitaBene, PartitaQuota

    if db.query(Conto).filter(Conto.nome == CONTO).first():
        return {}
    soggetto = _soggetto(db)
    unita = _unita(db)
    conto = Conto(nome=CONTO, tipo="BANCA", banca="Banca di esempio", saldo_iniziale=Decimal("1000.00"),
                  data_saldo_iniziale=date(2026, 1, 1), note=NOTA_ESEMPIO)
    conto.intestatari.append(ContoIntestatario(soggetto_id=soggetto.id, numeratore=1, denominatore=1))
    db.add(conto)
    partita = Partita(direzione="ENTRATA", voce_codice="CANONE_LOCAZIONE", descrizione="Canone gennaio 2026 (esempio)",
                      importo=Decimal("500.00"), data_scadenza=date(2026, 1, 5), competenza_dal=date(2026, 1, 1),
                      competenza_al=date(2026, 1, 31), controparte_testo="Inquilino di esempio", stato="PARZIALE",
                      note=NOTA_ESEMPIO)
    partita.beni.append(PartitaBene(bene_id=unita.id, importo=Decimal("500.00")))
    partita.quote.append(PartitaQuota(soggetto_id=soggetto.id, ruolo="PROPRIETARIO", numeratore=1, denominatore=1,
                                      importo=Decimal("500.00")))
    db.add(partita)
    db.flush()
    movimento = Movimento(conto_id=conto.id, data=date(2026, 1, 7), importo=Decimal("300.00"),
                          descrizione="Bonifico canone gennaio (esempio)", note=NOTA_ESEMPIO)
    db.add(movimento)
    db.flush()
    db.add(Abbinamento(movimento_id=movimento.id, partita_id=partita.id, importo=Decimal("300.00")))
    db.flush()
    return {"cont_conti": 1, "cont_partite": 1, "cont_movimenti": 1}


def cancella_esempi(db: Session) -> None:
    """Removes this module's example rows (the soggetto and the unit stay). Used by the tests."""
    from ..models import Abbinamento, Conto, Movimento, Partita

    conto = db.query(Conto).filter(Conto.nome == CONTO).first()
    if not conto:
        return
    movimenti = [m.id for m in db.query(Movimento.id).filter(Movimento.conto_id == conto.id)]
    partite = {a.partita_id for a in db.query(Abbinamento).filter(Abbinamento.movimento_id.in_(movimenti))}
    db.query(Abbinamento).filter(Abbinamento.movimento_id.in_(movimenti)).delete(synchronize_session=False)
    db.query(Movimento).filter(Movimento.id.in_(movimenti)).delete(synchronize_session=False)
    for p in db.query(Partita).filter(Partita.id.in_(partite), Partita.note == NOTA_ESEMPIO):
        db.delete(p)
    db.delete(conto)
    db.flush()


def seed_tenant(db: Session, tenant_id: Optional[int] = None, tenant_schema: Optional[str] = None,
                seed_test_data: bool = False) -> dict:
    from app.core.platform_services.scadenze_collegate import utente_sistema
    from ..integrazione import riallinea
    from ..services.voci import sincronizza_voci
    sincronizza_voci(db, tenant_schema)
    risultati = seed_esempi(db) if seed_test_data else {}
    # Partite for the obligations the modules already have, and their simple payments (spec §1).
    risultati["riallineamento"] = riallinea(db, tenant_schema, utente_sistema(db))
    db.commit()
    return risultati
