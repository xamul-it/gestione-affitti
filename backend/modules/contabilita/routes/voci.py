from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.auth.dependencies import require_permission
from app.core.database import get_db

from ..models import Voce

router = APIRouter(prefix="/contabilita", tags=["Contabilità"])


@router.get("/voci")
def elenca_voci(tipo: Optional[str] = Query(None, pattern="^(COSTO|RICAVO)$"), solo_attive: bool = True,
                db: Session = Depends(get_db), current_user=Depends(require_permission("contabilita.view"))):
    q = db.query(Voce)
    if tipo:
        q = q.filter(Voce.tipo == tipo)
    if solo_attive:
        q = q.filter(Voce.attivo.is_(True))
    return [{"codice": v.codice, "nome": v.nome, "tipo": v.tipo, "natura": v.natura, "modulo": v.modulo,
             "attivo": v.attivo} for v in q.order_by(Voce.nome)]
