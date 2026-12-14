from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth.dependencies import require_permission
from app.core.database import get_db

from ..models import Conto
from ..schemas.conti import ContoIn
from ..services import conti as svc
from ..services.quote import scrivi_frazione

router = APIRouter(prefix="/contabilita/conti", tags=["Contabilità"])


def _nomi(db: Session, ids):
    from anagrafica_italiana.models import SoggettoAnagrafico
    return {s.id: s.nome_completo for s in db.query(SoggettoAnagrafico).filter(SoggettoAnagrafico.id.in_(ids))}


def conto_out(db: Session, c: Conto) -> dict:
    nomi = _nomi(db, [i.soggetto_id for i in c.intestatari])
    return {"id": c.id, "nome": c.nome, "tipo": c.tipo, "iban": c.iban, "banca": c.banca,
            "saldo_iniziale": c.saldo_iniziale, "data_saldo_iniziale": c.data_saldo_iniziale,
            "tecnico": c.tecnico, "attivo": c.attivo, "note": c.note, "saldo": svc.saldo(db, c.id),
            "intestatari": [{"soggetto_id": i.soggetto_id, "nome": nomi.get(i.soggetto_id),
                             "quota": scrivi_frazione(i.numeratore, i.denominatore)} for i in c.intestatari]}


def _trova(db: Session, conto_id: int) -> Conto:
    c = db.get(Conto, conto_id)
    if c is None:
        raise HTTPException(404, "Conto non trovato")
    return c


@router.get("")
def elenca_conti(attivi: Optional[bool] = None, db: Session = Depends(get_db),
                 current_user=Depends(require_permission("contabilita.view"))):
    q = db.query(Conto)
    if attivi is not None:
        q = q.filter(Conto.attivo.is_(attivi))
    return [conto_out(db, c) for c in q.order_by(Conto.tecnico, Conto.nome)]


@router.get("/{conto_id}")
def leggi_conto(conto_id: int, db: Session = Depends(get_db),
                current_user=Depends(require_permission("contabilita.view"))):
    return conto_out(db, _trova(db, conto_id))


def _salva(db, conto, dati):
    try:
        svc.applica(db, conto, dati)
    except svc.ErroreConto as e:
        raise HTTPException(400, str(e))
    db.commit()
    return conto_out(db, conto)


@router.post("", status_code=201)
def crea_conto(dati: ContoIn, db: Session = Depends(get_db),
               current_user=Depends(require_permission("contabilita.create"))):
    conto = Conto()
    db.add(conto)
    return _salva(db, conto, dati)


@router.put("/{conto_id}")
def aggiorna_conto(conto_id: int, dati: ContoIn, db: Session = Depends(get_db),
                   current_user=Depends(require_permission("contabilita.edit"))):
    return _salva(db, _trova(db, conto_id), dati)


@router.delete("/{conto_id}", status_code=204)
def elimina_conto(conto_id: int, db: Session = Depends(get_db),
                  current_user=Depends(require_permission("contabilita.delete"))):
    conto = _trova(db, conto_id)
    if svc.ha_movimenti(db, conto_id):
        raise HTTPException(409, "Il conto ha movimenti: archivialo")
    db.delete(conto)
    db.commit()
