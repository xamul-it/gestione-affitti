"""
Partite (spec §2): expected receipts and payments on zero or more beni, shares per soggetto,
state from the matched movements, reminder in the core scadenzario. Flush only, never commit.
"""
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.platform.models import StatoScadenza
from app.core.platform_services import obbligazioni, scadenze_collegate

from ..models import Abbinamento, Movimento, Partita, PartitaBene, PartitaQuota, Voce
from .quote import CENT, leggi_frazione, quote_partita, ripartisci

APERTE = ("APERTA", "PARZIALE")


class ErrorePartita(ValueError):
    def __init__(self, messaggio: str, status: int = 400):
        super().__init__(messaggio)
        self.status = status


def _utente(db: Session, user_id: Optional[int]) -> int:
    return user_id or scadenze_collegate.utente_sistema(db)


def _beni(dati) -> List[Tuple[int, Decimal]]:
    if not dati.beni:
        return []
    ids = [b.bene_id for b in dati.beni]
    if len(set(ids)) != len(ids):
        raise ErrorePartita("Lo stesso bene compare due volte")
    if len(dati.beni) == 1 and dati.beni[0].importo is None:
        return [(dati.beni[0].bene_id, Decimal(dati.importo).quantize(CENT))]
    if any(b.importo is None or b.importo < 0 for b in dati.beni):
        raise ErrorePartita("Indica l'importo di ogni bene")
    beni = [(b.bene_id, Decimal(b.importo).quantize(CENT)) for b in dati.beni]
    if sum(i for _, i in beni) != Decimal(dati.importo).quantize(CENT):
        raise ErrorePartita("Gli importi dei beni devono sommare l'importo della partita")
    return beni


def _quote_manuali(quote_in) -> List[Tuple[int, str, Fraction]]:
    try:
        quote = [(q.soggetto_id, q.ruolo, leggi_frazione(q.quota)) for q in quote_in]
    except (TypeError, ValueError, ZeroDivisionError):
        raise ErrorePartita("Quote non valide: usa frazioni come 1/2")
    if len({(s, r) for s, r, _ in quote}) != len(quote):
        raise ErrorePartita("Lo stesso soggetto compare due volte con lo stesso ruolo")
    if sum((q for _, _, q in quote), Fraction(0)) != 1:
        raise ErrorePartita("Le quote devono sommare 1")
    return quote


def data_quote(partita: Partita) -> date:
    return partita.competenza_dal or partita.data_scadenza or date.today()


def imposta_quote(db: Session, partita: Partita, quote: Optional[List[Tuple[int, str, Fraction]]] = None,
                  manuale: bool = False) -> None:
    """Writes the shares: given ones (manual or from the module), the manual ones already saved,
    or computed from the roles of the beni. Amounts are always recomputed."""
    if quote is None and any(q.manuale for q in partita.quote):
        quote = [(q.soggetto_id, q.ruolo, Fraction(q.numeratore, q.denominatore)) for q in partita.quote]
        manuale = True
    if quote is None:
        voce = db.get(Voce, partita.voce_codice)
        quote, da_completare = quote_partita(db, voce.natura if voce else "ALTRO",
                                             [(b.bene_id, b.importo) for b in partita.beni], data_quote(partita))
    else:
        da_completare = sum((q for _, _, q in quote), Fraction(0)) != 1
    partita.quote.clear()
    db.flush()
    for sid, ruolo, q, imp in ripartisci(Decimal(partita.importo), quote):
        partita.quote.append(PartitaQuota(soggetto_id=sid, ruolo=ruolo, numeratore=q.numerator,
                                          denominatore=q.denominator, importo=imp, manuale=manuale))
    partita.quote_da_completare = da_completare
    db.flush()


def _applica(db: Session, partita: Partita, dati) -> None:
    with db.no_autoflush:
        if db.get(Voce, dati.voce_codice) is None:
            raise ErrorePartita(f"Voce sconosciuta: {dati.voce_codice}")
    beni = _beni(dati)
    if beni:
        from immobili.models import Bene
        with db.no_autoflush:
            trovati = {r[0] for r in db.query(Bene.id).filter(Bene.id.in_([b for b, _ in beni]))}
        if len(trovati) != len(beni):
            raise ErrorePartita("Bene non trovato", 404)
    for campo in ("direzione", "voce_codice", "descrizione", "data_scadenza", "competenza_dal", "competenza_al",
                  "controparte_soggetto_id", "controparte_testo", "note", "documento_id"):
        setattr(partita, campo, getattr(dati, campo))
    partita.importo = Decimal(dati.importo).quantize(CENT)
    if partita not in db:
        db.add(partita)
    partita.beni.clear()
    db.flush()
    partita.beni.extend(PartitaBene(bene_id=b, importo=i) for b, i in beni)
    db.flush()


def pagato(db: Session, partita: Partita) -> Decimal:
    return Decimal(db.query(func.coalesce(func.sum(Abbinamento.importo), 0))
                   .filter(Abbinamento.partita_id == partita.id).scalar()).quantize(CENT)


def residuo(db: Session, partita: Partita) -> Decimal:
    return max(Decimal(partita.importo) - pagato(db, partita), Decimal("0.00"))


def aggiorna_scadenza(db: Session, partita: Partita, user_id: Optional[int]) -> None:
    if partita.stato == "PAGATA":
        scadenze_collegate.chiudi(db, partita.scadenza_id, StatoScadenza.COMPLETATA, "Partita pagata",
                                  _utente(db, user_id))
    elif partita.stato == "ANNULLATA":
        scadenze_collegate.chiudi(db, partita.scadenza_id, StatoScadenza.CANCELLATA, "Partita annullata",
                                  _utente(db, user_id))
    elif partita.data_scadenza and not partita.scadenza_propria:
        verbo = "Incassare" if partita.direzione == "ENTRATA" else "Pagare"
        partita.scadenza_id = scadenze_collegate.apri_o_aggiorna(
            db, scadenza_id=partita.scadenza_id, modulo="contabilita", entity_type="PARTITA", entity_id=partita.id,
            titolo=partita.descrizione, descrizione=f"{verbo} {partita.importo} €: {partita.descrizione}",
            data=partita.data_scadenza, user_id=_utente(db, user_id), nota_creazione="Creata dalla partita")
    db.flush()


def _ultimo_pagamento(db: Session, partita: Partita) -> Optional[date]:
    return db.query(func.max(Movimento.data)).join(Abbinamento, Abbinamento.movimento_id == Movimento.id) \
        .filter(Abbinamento.partita_id == partita.id).scalar()


def ricalcola_stato(db: Session, partita: Partita, user_id: Optional[int] = None) -> str:
    """State from the matched amount. For a partita from a module a change of state is sent to that
    module, and so is every recomputation while PARZIALE (the paid amount may have changed);
    a new partita, open and unpaid, sends nothing."""
    prima = partita.stato or "APERTA"
    p = pagato(db, partita)
    if partita.annullata:
        stato = "ANNULLATA"
    else:
        stato = "APERTA" if p == 0 else ("PAGATA" if p >= Decimal(partita.importo) else "PARZIALE")
    partita.stato = stato
    db.flush()
    aggiorna_scadenza(db, partita, user_id)
    if partita.origine == "MODULO" and partita.chiave_origine and (stato != prima or stato == "PARZIALE"):
        obbligazioni.esito(db, obbligazioni.schema_corrente(db), obbligazioni.Esito(
            chiave=partita.chiave_origine, stato=stato, importo_pagato=p,
            data_ultimo_pagamento=_ultimo_pagamento(db, partita)))
    return stato


def crea_partita(db: Session, dati, user_id: Optional[int], *, origine: str = "MANUALE",
                 chiave_origine: Optional[str] = None, link_origine: Optional[str] = None,
                 quote_modulo: Optional[List[Tuple[int, str, Fraction]]] = None,
                 scadenza_propria: bool = False) -> Partita:
    partita = Partita(origine=origine, chiave_origine=chiave_origine, link_origine=link_origine,
                      created_by=user_id, stato="APERTA", scadenza_propria=scadenza_propria)
    _applica(db, partita, dati)
    if dati.quote is not None:
        imposta_quote(db, partita, _quote_manuali(dati.quote), manuale=True)
    else:
        imposta_quote(db, partita, quote_modulo)
    ricalcola_stato(db, partita, user_id)
    return partita


def aggiorna_partita(db: Session, partita: Partita, dati, user_id: Optional[int]) -> Partita:
    if partita.annullata:
        raise ErrorePartita("La partita è annullata", 409)
    if Decimal(dati.importo).quantize(CENT) < pagato(db, partita):
        raise ErrorePartita("L'importo è minore di quanto già incassato o pagato", 409)
    _applica(db, partita, dati)
    if dati.quote is not None:
        imposta_quote(db, partita, _quote_manuali(dati.quote), manuale=True)
    else:
        imposta_quote(db, partita)
    if partita.origine == "MODULO":
        partita.modificata_a_mano = True
    ricalcola_stato(db, partita, user_id)
    return partita


def ha_abbinamenti(db: Session, partita: Partita) -> bool:
    return db.query(Abbinamento.id).filter(Abbinamento.partita_id == partita.id).first() is not None


def annulla_partita(db: Session, partita: Partita, user_id: Optional[int], nota: str) -> Partita:
    """Annul a partita without matches. Annulled by hand, a partita from a module stays annulled
    (the module no longer updates it)."""
    if ha_abbinamenti(db, partita):
        raise ErrorePartita("La partita ha incassi o pagamenti abbinati: toglili prima di annullarla", 409)
    partita.annullata = True
    if partita.origine == "MODULO":
        partita.modificata_a_mano = True
    if nota:
        partita.note = f"{partita.note}\n{nota}" if partita.note else nota
    ricalcola_stato(db, partita, user_id)
    return partita


def rimuovi_da_modulo(db: Session, partita: Partita, user_id: Optional[int]) -> None:
    """The module cancelled the obligation of a partita with nothing matched: the partita is removed
    (its reminder cancelled). Kept annulled it would still hold the bene, and without its beni it
    would become visible to users who cannot see them."""
    if ha_abbinamenti(db, partita):
        raise ErrorePartita("La partita ha incassi o pagamenti abbinati", 409)
    scadenze_collegate.chiudi(db, partita.scadenza_id, StatoScadenza.CANCELLATA, "Annullata dal modulo di origine",
                              _utente(db, user_id))
    db.delete(partita)
    db.flush()
