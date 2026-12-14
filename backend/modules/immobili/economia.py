"""
Recurring expenses of immobili as economic obligations (contract in app.core.platform_services.obbligazioni,
spec docs/superpowers/specs/2026-12-13-contabilita-design.md §4).

Only the expenses on a bene are exposed (the condominium ones wait for the condominio module).
Without a gestore in the tenant immobili keeps its own "paid" flag; with one, the flag is written
only by `applica_esito`. The expense's own reminder stays (scadenza_propria).
"""
from datetime import date
from decimal import Decimal
from typing import List, Optional

from sqlalchemy.orm import Session

from app.core.platform.models import Scadenza, StatoScadenza
from app.core.platform_services import obbligazioni, scadenze_collegate
from app.core.platform_services.obbligazioni import BeneImporto, Esito, Obbligazione

from .models import SpesaRicorrenteImmobile

TIPO = "spesa_ricorrente"
PREFISSO = f"immobili:{TIPO}:"
VOCI_NOTE = {"IMU", "TARI", "UTENZA_LUCE", "UTENZA_GAS", "UTENZA_ACQUA"}


def chiave(spesa_id: int) -> str:
    return f"{PREFISSO}{spesa_id}"


def _id(chiave_: str) -> Optional[int]:
    if not chiave_.startswith(PREFISSO):
        return None
    try:
        return int(chiave_[len(PREFISSO):])
    except ValueError:
        return None


def _obbligazione(s: SpesaRicorrenteImmobile) -> Obbligazione:
    importo = Decimal(s.importo)
    return Obbligazione(
        chiave=chiave(s.id), direzione="USCITA",
        voce=s.tipo_spesa if s.tipo_spesa in VOCI_NOTE else "ALTRO_COSTO",
        descrizione=" ".join(p for p in (s.tipo_spesa, s.periodo, s.rata) if p),
        importo=importo, data_scadenza=s.data_scadenza, beni=(BeneImporto(s.bene_id, importo),),
        link=f"/beni/{s.bene_id}", scadenza_propria=True,
        pagato_importo=importo if s.pagato else Decimal("0"), pagato_il=s.data_pagamento)


def obbligazioni_spese(db: Session, tenant_schema: Optional[str], chiave_: Optional[str]) -> List[Obbligazione]:
    """Provider: one obligation per expense on a bene; a deleted expense comes back cancelled."""
    if chiave_ is None:
        return [_obbligazione(s) for s in db.query(SpesaRicorrenteImmobile)
                .filter(SpesaRicorrenteImmobile.bene_id.isnot(None)).order_by(SpesaRicorrenteImmobile.id)]
    spesa_id = _id(chiave_)
    if spesa_id is None:
        return []
    s = db.get(SpesaRicorrenteImmobile, spesa_id)
    if s is None:
        return [Obbligazione(chiave=chiave_, direzione="USCITA", voce="ALTRO_COSTO", descrizione="Spesa eliminata",
                             importo=Decimal("0"), data_scadenza=date.today(), annullata=True)]
    return [_obbligazione(s)] if s.bene_id else []


def applica_esito(db: Session, tenant_schema: Optional[str], e: Esito) -> None:
    """The gestore tells the payment state: PAGATA → paid and reminder done; otherwise unpaid and
    the reminder open again. Unknown or deleted expenses are ignored."""
    spesa_id = _id(e.chiave)
    s = db.get(SpesaRicorrenteImmobile, spesa_id) if spesa_id else None
    if s is None:
        return
    scadenza = db.get(Scadenza, s.scadenza_id) if s.scadenza_id else None
    if e.stato == "PAGATA":
        s.pagato, s.data_pagamento = True, e.data_ultimo_pagamento or date.today()
        scadenze_collegate.chiudi(db, s.scadenza_id, StatoScadenza.COMPLETATA,
                                  f"Pagato il {s.data_pagamento.isoformat()} (Contabilità)",
                                  scadenze_collegate.utente_sistema(db))
    else:
        s.pagato, s.data_pagamento = False, None
        if scadenza is not None and scadenza.stato == StatoScadenza.COMPLETATA:
            scadenza.stato = StatoScadenza.ATTIVA
            scadenza.completato_da = None
            scadenza.completato_il = None
    db.flush()


def avvisa(db: Session, spesa: SpesaRicorrenteImmobile) -> None:
    """After a write on an expense on a bene (also after its delete)."""
    if spesa.bene_id:
        obbligazioni.cambiata(db, obbligazioni.schema_corrente(db), chiave(spesa.id))


def gestore(db: Session) -> Optional[str]:
    return obbligazioni.gestore(db, obbligazioni.schema_corrente(db))
