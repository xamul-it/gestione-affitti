"""Accounts: owners with exact shares, computed balance, the technical account (spec §1, §2)."""
import re
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import Conto, ContoIntestatario, Movimento
from .quote import leggi_frazione

NOME_CONTO_TECNICO = "Pagamenti registrati prima della contabilità"
_IBAN = re.compile(r"^[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}$")


class ErroreConto(ValueError):
    pass


def saldo(db: Session, conto_id: int, al: Optional[date] = None) -> Decimal:
    """saldo_iniziale + movements from data_saldo_iniziale (inclusive) up to `al` (inclusive)."""
    conto = db.get(Conto, conto_id)
    q = db.query(func.coalesce(func.sum(Movimento.importo), 0)).filter(Movimento.conto_id == conto_id)
    if conto.data_saldo_iniziale:
        q = q.filter(Movimento.data >= conto.data_saldo_iniziale)
    if al:
        q = q.filter(Movimento.data <= al)
    return (Decimal(conto.saldo_iniziale or 0) + Decimal(q.scalar())).quantize(Decimal("0.01"))


def conto_tecnico(db: Session) -> Conto:
    """The account of the payments recorded by the modules before the accounting existed."""
    conto = db.query(Conto).filter(Conto.tecnico.is_(True)).order_by(Conto.id).first()
    if conto is None:
        conto = Conto(nome=NOME_CONTO_TECNICO, tipo="ALTRO", tecnico=True,
                      note="Movimenti da riassegnare ai conti veri")
        db.add(conto)
        db.flush()
    return conto


def normalizza_iban(iban: Optional[str]) -> Optional[str]:
    if not iban or not iban.strip():
        return None
    pulito = re.sub(r"\s+", "", iban).upper()
    if not _IBAN.match(pulito):
        raise ErroreConto("IBAN non valido")
    return pulito


def intestatari(intestatari_in: List) -> List[ContoIntestatario]:
    if not intestatari_in:
        return []
    ids = [i.soggetto_id for i in intestatari_in]
    if len(set(ids)) != len(ids):
        raise ErroreConto("Lo stesso intestatario compare due volte")
    if all(i.quota is None for i in intestatari_in):
        quote = [Fraction(1, len(intestatari_in))] * len(intestatari_in)
    else:
        try:
            quote = [leggi_frazione(i.quota) for i in intestatari_in]
        except (TypeError, ValueError, ZeroDivisionError):
            raise ErroreConto("Le quote degli intestatari devono sommare 1")
        if sum(quote) != 1:
            raise ErroreConto("Le quote degli intestatari devono sommare 1")
    return [ContoIntestatario(soggetto_id=i.soggetto_id, numeratore=q.numerator, denominatore=q.denominator)
            for i, q in zip(intestatari_in, quote)]


def applica(db: Session, conto: Conto, dati) -> Conto:
    conto.nome, conto.tipo, conto.banca = dati.nome, dati.tipo, dati.banca
    conto.iban = normalizza_iban(dati.iban)
    conto.saldo_iniziale, conto.data_saldo_iniziale = dati.saldo_iniziale, dati.data_saldo_iniziale
    conto.attivo, conto.note = dati.attivo, dati.note
    nuovi = intestatari(dati.intestatari)
    conto.intestatari.clear()
    db.flush()
    conto.intestatari.extend(nuovi)
    db.flush()
    return conto


def ha_movimenti(db: Session, conto_id: int) -> bool:
    return db.query(Movimento.id).filter(Movimento.conto_id == conto_id).first() is not None
