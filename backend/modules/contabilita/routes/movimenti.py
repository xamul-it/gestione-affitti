from datetime import date
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.auth.dependencies import require_permission
from app.core.database import get_db

from ..models import Abbinamento, Conto, Movimento, Partita
from ..services import movimenti as svc
from ..services.permessi import partita_visibile, permessi_utente

router = APIRouter(prefix="/contabilita", tags=["Contabilità"])


class AbbinamentoIn(BaseModel):
    partita_id: int
    importo: Decimal = Field(..., gt=0)


class MovimentoIn(BaseModel):
    conto_id: int
    data: date
    importo: Decimal = Field(..., gt=0)
    descrizione: str = Field(..., min_length=1, max_length=300)
    controparte_testo: Optional[str] = Field(None, max_length=200)
    direzione: Optional[str] = Field(None, pattern="^(ENTRATA|USCITA)$")  # needed without abbinamenti
    note: Optional[str] = None
    abbinamenti: List[AbbinamentoIn] = []


def _abbinamento_out(db, a: Abbinamento, p: Partita, permessi) -> dict:
    """A match on a partita the user cannot see keeps its amount (the movement adds up) but not
    what it pays."""
    if partita_visibile(db, p, permessi):
        return {"id": a.id, "partita_id": p.id, "descrizione": p.descrizione, "importo": a.importo, "nascosta": False}
    return {"id": a.id, "partita_id": None, "descrizione": None, "importo": a.importo, "nascosta": True}


def movimento_out(db: Session, m: Movimento, user) -> dict:
    permessi = permessi_utente(user)
    righe = (db.query(Abbinamento, Partita).join(Partita, Partita.id == Abbinamento.partita_id)
             .filter(Abbinamento.movimento_id == m.id).order_by(Abbinamento.id).all())
    abbinamenti = [_abbinamento_out(db, a, p, permessi) for a, p in righe]
    # The text of a movement often repeats the partita it pays: hidden along with it.
    nascosto = any(a["nascosta"] for a in abbinamenti)
    return {"id": m.id, "conto_id": m.conto_id, "data": m.data, "importo": m.importo,
            "descrizione": "Movimento su partite non visibili" if nascosto else m.descrizione,
            "controparte_testo": None if nascosto else m.controparte_testo, "origine": m.origine,
            "note": None if nascosto else m.note,
            "non_abbinato": svc.non_abbinato(db, m),
            "abbinamenti": abbinamenti}


def _errore(e: svc.ErroreMovimento):
    return HTTPException(e.status, str(e))


def _verifica_partite(db, ids, user):
    permessi = permessi_utente(user)
    for pid in ids:
        if not partita_visibile(db, db.get(Partita, pid), permessi):
            raise HTTPException(404, "Partita non trovata")


@router.get("/conti/{conto_id}/movimenti")
def elenca_movimenti_conto(conto_id: int, dal: Optional[date] = None, al: Optional[date] = None,
                           db: Session = Depends(get_db), current_user=Depends(require_permission("contabilita.view"))):
    if db.get(Conto, conto_id) is None:
        raise HTTPException(404, "Conto non trovato")
    q = db.query(Movimento).filter(Movimento.conto_id == conto_id)
    if dal:
        q = q.filter(Movimento.data >= dal)
    if al:
        q = q.filter(Movimento.data <= al)
    return [movimento_out(db, m, current_user) for m in q.order_by(Movimento.data.desc(), Movimento.id.desc())]


@router.post("/movimenti", status_code=201)
def registra_movimento(dati: MovimentoIn, db: Session = Depends(get_db),
                       current_user=Depends(require_permission("contabilita.create"))):
    _verifica_partite(db, [a.partita_id for a in dati.abbinamenti], current_user)
    try:
        m = svc.registra(db, dati.conto_id, dati.data, dati.importo, dati.descrizione,
                         [(a.partita_id, a.importo) for a in dati.abbinamenti], current_user.id,
                         controparte_testo=dati.controparte_testo, direzione=dati.direzione, note=dati.note)
    except svc.ErroreMovimento as e:
        raise _errore(e)
    db.commit()
    return movimento_out(db, m, current_user)


@router.delete("/movimenti/{movimento_id}", status_code=204)
def elimina_movimento_api(movimento_id: int, db: Session = Depends(get_db),
                          current_user=Depends(require_permission("contabilita.delete"))):
    _verifica_partite(db, [a.partita_id for a in db.query(Abbinamento).filter(Abbinamento.movimento_id == movimento_id)],
                      current_user)
    try:
        svc.elimina_movimento(db, movimento_id, current_user.id)
    except svc.ErroreMovimento as e:
        raise _errore(e)
    db.commit()


@router.post("/movimenti/{movimento_id}/abbinamenti", status_code=201)
def abbina_api(movimento_id: int, dati: AbbinamentoIn, db: Session = Depends(get_db),
               current_user=Depends(require_permission("contabilita.create"))):
    _verifica_partite(db, [dati.partita_id], current_user)
    try:
        svc.abbina(db, movimento_id, dati.partita_id, dati.importo, current_user.id)
    except svc.ErroreMovimento as e:
        raise _errore(e)
    db.commit()
    return movimento_out(db, db.get(Movimento, movimento_id), current_user)


@router.delete("/abbinamenti/{abbinamento_id}", status_code=204)
def rimuovi_abbinamento_api(abbinamento_id: int, db: Session = Depends(get_db),
                            current_user=Depends(require_permission("contabilita.edit"))):
    a = db.get(Abbinamento, abbinamento_id)
    if a is not None:
        _verifica_partite(db, [a.partita_id], current_user)
    try:
        svc.rimuovi_abbinamento(db, abbinamento_id, current_user.id)
    except svc.ErroreMovimento as e:
        raise _errore(e)
    db.commit()
