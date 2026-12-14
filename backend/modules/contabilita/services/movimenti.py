"""
Movements of money and their matching to partite (spec §2 Regole). A movement amount is given as a
positive number: the sign comes from the direction of the partite (ENTRATA +, USCITA −). A match
never exceeds what is left of the partita nor of the movement. Every change of state or paid
amount of a partita from a module is sent back to it (obbligazioni.esito). Flush only.
"""
from datetime import date
from decimal import Decimal
from typing import Iterable, List, Optional, Tuple

from sqlalchemy.orm import Session

from ..models import Abbinamento, Conto, Movimento, Partita
from . import partite
from .quote import CENT

residuo = partite.residuo


class ErroreMovimento(ValueError):
    def __init__(self, messaggio: str, status: int = 400):
        super().__init__(messaggio)
        self.status = status


def _partita(db: Session, partita_id: int) -> Partita:
    p = db.get(Partita, partita_id)
    if p is None:
        raise ErroreMovimento(f"Partita {partita_id} non trovata", 404)
    if p.annullata:
        raise ErroreMovimento(f"La partita «{p.descrizione}» è annullata")
    return p


def _verifica_abbinamento(db: Session, p: Partita, importo: Decimal, gia_in_richiesta: Decimal = Decimal(0)):
    if importo <= 0:
        raise ErroreMovimento("Gli importi abbinati devono essere maggiori di zero")
    if importo + gia_in_richiesta > partite.residuo(db, p):
        raise ErroreMovimento(f"L'importo supera quanto resta della partita «{p.descrizione}» "
                              f"({partite.residuo(db, p) - gia_in_richiesta} €)")


def non_abbinato(db: Session, movimento: Movimento) -> Decimal:
    usato = sum((a.importo for a in db.query(Abbinamento).filter(Abbinamento.movimento_id == movimento.id)),
                Decimal(0))
    return abs(Decimal(movimento.importo)) - usato


def _aggiorna(db: Session, partite_toccate: Iterable[Partita], user_id: Optional[int]) -> None:
    for p in {p.id: p for p in partite_toccate}.values():
        partite.ricalcola_stato(db, p, user_id)


def registra(db: Session, conto_id: int, data: date, importo: Decimal, descrizione: str,
             abbinamenti: List[Tuple[int, Decimal]], user_id: Optional[int],
             controparte_testo: Optional[str] = None, direzione: Optional[str] = None,
             note: Optional[str] = None) -> Movimento:
    importo = Decimal(importo).quantize(CENT)
    if importo <= 0:
        raise ErroreMovimento("L'importo deve essere maggiore di zero")
    conto = db.get(Conto, conto_id)
    if conto is None:
        raise ErroreMovimento("Conto non trovato", 404)
    righe = [(_partita(db, pid), Decimal(i).quantize(CENT)) for pid, i in abbinamenti]
    direzioni = {p.direzione for p, _ in righe}
    if len(direzioni) > 1:
        raise ErroreMovimento("Un movimento non può incassare e pagare insieme")
    if direzioni:
        direzione = direzioni.pop()
    elif direzione not in ("ENTRATA", "USCITA"):
        raise ErroreMovimento("Indica se è un incasso o un pagamento")
    if sum((i for _, i in righe), Decimal(0)) > importo:
        raise ErroreMovimento("Gli importi abbinati superano l'importo del movimento")
    richiesti: dict = {}
    for p, i in righe:
        _verifica_abbinamento(db, p, i, richiesti.get(p.id, Decimal(0)))
        richiesti[p.id] = richiesti.get(p.id, Decimal(0)) + i
    movimento = Movimento(conto_id=conto_id, data=data, importo=importo if direzione == "ENTRATA" else -importo,
                          descrizione=descrizione, controparte_testo=controparte_testo, note=note,
                          created_by=user_id)
    db.add(movimento)
    db.flush()
    for p, i in righe:
        db.add(Abbinamento(movimento_id=movimento.id, partita_id=p.id, importo=i, created_by=user_id))
    db.flush()
    _aggiorna(db, (p for p, _ in righe), user_id)
    return movimento


def abbina(db: Session, movimento_id: int, partita_id: int, importo: Decimal, user_id: Optional[int]) -> Abbinamento:
    movimento = db.get(Movimento, movimento_id)
    if movimento is None:
        raise ErroreMovimento("Movimento non trovato", 404)
    p = _partita(db, partita_id)
    importo = Decimal(importo).quantize(CENT)
    if (p.direzione == "ENTRATA") != (Decimal(movimento.importo) > 0):
        raise ErroreMovimento("Un movimento non può incassare e pagare insieme")
    if importo > non_abbinato(db, movimento):
        raise ErroreMovimento(f"L'importo supera la parte non abbinata del movimento ({non_abbinato(db, movimento)} €)")
    _verifica_abbinamento(db, p, importo)
    a = Abbinamento(movimento_id=movimento_id, partita_id=p.id, importo=importo, created_by=user_id)
    db.add(a)
    db.flush()
    _aggiorna(db, [p], user_id)
    return a


def rimuovi_abbinamento(db: Session, abbinamento_id: int, user_id: Optional[int]) -> None:
    a = db.get(Abbinamento, abbinamento_id)
    if a is None:
        raise ErroreMovimento("Abbinamento non trovato", 404)
    p = db.get(Partita, a.partita_id)
    db.delete(a)
    db.flush()
    _aggiorna(db, [p], user_id)


def elimina_movimento(db: Session, movimento_id: int, user_id: Optional[int]) -> None:
    movimento = db.get(Movimento, movimento_id)
    if movimento is None:
        raise ErroreMovimento("Movimento non trovato", 404)
    abbinamenti = db.query(Abbinamento).filter(Abbinamento.movimento_id == movimento_id).all()
    toccate = [db.get(Partita, a.partita_id) for a in abbinamenti]
    for a in abbinamenti:
        db.delete(a)
    db.delete(movimento)
    db.flush()
    _aggiorna(db, toccate, user_id)
