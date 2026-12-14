from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, exists, extract, func, or_, select
from sqlalchemy.orm import Session

from app.core.auth.dependencies import require_permission
from app.core.database import get_db
from app.core.platform_services import obbligazioni

from .. import integrazione
from ..models import Abbinamento, Conto, Movimento, Partita, PartitaBene, PartitaQuota
from ..schemas.partite import PartitaIn
from ..services import partite as svc
from ..services.permessi import beni_visibili, filtra_partite, partita_visibile, permessi_utente
from ..services.quote import scrivi_frazione

router = APIRouter(prefix="/contabilita", tags=["Contabilità"])

APERTE = ("APERTA", "PARZIALE")


class AnnullaIn(BaseModel):
    nota: Optional[str] = None


def _residuo_sql():
    pagato = select(func.sum(Abbinamento.importo)).where(Abbinamento.partita_id == Partita.id).scalar_subquery()
    return Partita.importo - func.coalesce(pagato, 0)


def _in_ritardo(p: Partita) -> bool:
    return p.stato in APERTE and p.data_scadenza is not None and p.data_scadenza < date.today()


def partite_out(db: Session, partite, dettaglio: bool = False) -> list:
    from anagrafica_italiana.models import SoggettoAnagrafico
    from immobili.models import Bene

    bene_ids = {b.bene_id for p in partite for b in p.beni}
    sogg_ids = {q.soggetto_id for p in partite for q in p.quote} | {p.controparte_soggetto_id for p in partite
                                                                     if p.controparte_soggetto_id}
    codici = dict(db.query(Bene.id, Bene.codice).filter(Bene.id.in_(bene_ids))) if bene_ids else {}
    nomi = {s.id: s.nome_completo for s in db.query(SoggettoAnagrafico).filter(SoggettoAnagrafico.id.in_(sogg_ids))} \
        if sogg_ids else {}
    out = []
    for p in partite:
        pagato = svc.pagato(db, p)
        v = {"id": p.id, "direzione": p.direzione, "voce_codice": p.voce_codice, "descrizione": p.descrizione,
             "importo": p.importo, "pagato": pagato, "residuo": max(Decimal(p.importo) - pagato, Decimal("0.00")),
             "data_scadenza": p.data_scadenza, "competenza_dal": p.competenza_dal, "competenza_al": p.competenza_al,
             "controparte_soggetto_id": p.controparte_soggetto_id,
             "controparte": nomi.get(p.controparte_soggetto_id) or p.controparte_testo,
             "controparte_testo": p.controparte_testo, "origine": p.origine,
             "modulo": p.chiave_origine.split(":", 1)[0] if p.chiave_origine else None,
             "link_origine": p.link_origine, "modificata_a_mano": p.modificata_a_mano,
             "differenza_origine": p.differenza_origine, "dati_origine_diversi": p.dati_origine_diversi,
             "stato": p.stato, "in_ritardo": _in_ritardo(p),
             "quote_da_completare": p.quote_da_completare, "note": p.note, "documento_id": p.documento_id,
             "beni": [{"bene_id": b.bene_id, "codice": codici.get(b.bene_id), "importo": b.importo} for b in p.beni],
             "quote": [{"soggetto_id": q.soggetto_id, "nome": nomi.get(q.soggetto_id), "ruolo": q.ruolo,
                        "quota": scrivi_frazione(q.numeratore, q.denominatore), "importo": q.importo,
                        "manuale": q.manuale} for q in p.quote]}
        if dettaglio:
            righe = (db.query(Abbinamento, Movimento, Conto).join(Movimento, Movimento.id == Abbinamento.movimento_id)
                     .join(Conto, Conto.id == Movimento.conto_id).filter(Abbinamento.partita_id == p.id)
                     .order_by(Movimento.data, Abbinamento.id).all())
            v["abbinamenti"] = [{"id": a.id, "movimento_id": m.id, "conto_id": c.id, "conto": c.nome, "data": m.data,
                                 "importo": a.importo, "descrizione": m.descrizione} for a, m, c in righe]
        out.append(v)
    return out


def _trova(db: Session, partita_id: int, user) -> Partita:
    p = db.get(Partita, partita_id)
    if not partita_visibile(db, p, permessi_utente(user)):
        raise HTTPException(404, "Partita non trovata")
    return p


def _errore(e: svc.ErrorePartita):
    return HTTPException(e.status, str(e))


@router.get("/partite")
def elenca_partite(stato: Optional[str] = None, in_ritardo: Optional[bool] = None, direzione: Optional[str] = None,
                   bene_id: Optional[int] = None, soggetto_id: Optional[int] = None, voce: Optional[str] = None,
                   anno: Optional[int] = None, origine: Optional[str] = None,
                   quote_da_completare: Optional[bool] = None, offset: int = 0, limit: int = 50,
                   db: Session = Depends(get_db), current_user=Depends(require_permission("contabilita.view"))):
    q = filtra_partite(db.query(Partita), permessi_utente(current_user))
    if stato:
        q = q.filter(Partita.stato.in_(stato.split(",")))
    if in_ritardo is not None:
        ritardo = and_(Partita.stato.in_(APERTE), Partita.data_scadenza < date.today())
        q = q.filter(ritardo if in_ritardo else ~ritardo)
    if direzione:
        q = q.filter(Partita.direzione == direzione)
    if bene_id:
        q = q.filter(exists().where(PartitaBene.partita_id == Partita.id, PartitaBene.bene_id == bene_id))
    if soggetto_id:
        q = q.filter(or_(Partita.controparte_soggetto_id == soggetto_id,
                         exists().where(PartitaQuota.partita_id == Partita.id, PartitaQuota.soggetto_id == soggetto_id)))
    if voce:
        q = q.filter(Partita.voce_codice == voce)
    if anno:
        q = q.filter(extract("year", func.coalesce(Partita.competenza_dal, Partita.data_scadenza)) == anno)
    if origine:
        q = q.filter(Partita.origine == origine)
    if quote_da_completare is not None:
        q = q.filter(Partita.quote_da_completare.is_(quote_da_completare))
    totale = q.count()
    aperte = q.filter(Partita.stato.in_(APERTE))
    totali = {nome: Decimal(aperte.filter(Partita.direzione == d).with_entities(func.coalesce(func.sum(_residuo_sql()), 0))
                            .scalar()).quantize(Decimal("0.01"))
              for nome, d in (("entrate_aperte", "ENTRATA"), ("uscite_aperte", "USCITA"))}
    righe = (q.order_by(Partita.data_scadenza.desc().nullslast(), Partita.id.desc())
             .offset(max(offset, 0)).limit(min(max(limit, 1), 500)).all())
    return {"voci": partite_out(db, righe), "totale": totale, "totali": totali}


@router.get("/partite/{partita_id}")
def leggi_partita(partita_id: int, db: Session = Depends(get_db),
                  current_user=Depends(require_permission("contabilita.view"))):
    return partite_out(db, [_trova(db, partita_id, current_user)], dettaglio=True)[0]


def _verifica_beni(db, dati: PartitaIn, user):
    if not beni_visibili(db, [b.bene_id for b in dati.beni], permessi_utente(user)):
        raise HTTPException(403, "Non puoi usare uno dei beni indicati")


@router.post("/partite", status_code=201)
def crea_partita_api(dati: PartitaIn, db: Session = Depends(get_db),
                     current_user=Depends(require_permission("contabilita.create"))):
    _verifica_beni(db, dati, current_user)
    try:
        p = svc.crea_partita(db, dati, current_user.id)
    except svc.ErrorePartita as e:
        raise _errore(e)
    db.commit()
    return leggi_partita(p.id, db=db, current_user=current_user)


@router.put("/partite/{partita_id}")
def aggiorna_partita_api(partita_id: int, dati: PartitaIn, db: Session = Depends(get_db),
                         current_user=Depends(require_permission("contabilita.edit"))):
    p = _trova(db, partita_id, current_user)
    _verifica_beni(db, dati, current_user)
    try:
        svc.aggiorna_partita(db, p, dati, current_user.id)
    except svc.ErrorePartita as e:
        raise _errore(e)
    db.commit()
    return leggi_partita(p.id, db=db, current_user=current_user)


@router.post("/partite/{partita_id}/annulla")
def annulla_partita_api(partita_id: int, dati: AnnullaIn, db: Session = Depends(get_db),
                        current_user=Depends(require_permission("contabilita.edit"))):
    p = _trova(db, partita_id, current_user)
    try:
        svc.annulla_partita(db, p, current_user.id, dati.nota or "")
    except svc.ErrorePartita as e:
        raise _errore(e)
    db.commit()
    return leggi_partita(p.id, db=db, current_user=current_user)


@router.post("/partite/{partita_id}/accetta-differenza")
def accetta_differenza_api(partita_id: int, db: Session = Depends(get_db),
                           current_user=Depends(require_permission("contabilita.edit"))):
    p = _trova(db, partita_id, current_user)
    try:
        integrazione.accetta_differenza(db, obbligazioni.schema_corrente(db), p, current_user.id)
    except svc.ErrorePartita as e:
        raise _errore(e)
    db.commit()
    return leggi_partita(p.id, db=db, current_user=current_user)


@router.post("/riallinea")
def riallinea_api(db: Session = Depends(get_db), current_user=Depends(require_permission("contabilita.edit"))):
    report = integrazione.riallinea(db, obbligazioni.schema_corrente(db), current_user.id)
    db.commit()
    return report
