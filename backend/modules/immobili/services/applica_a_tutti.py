"""
"Applica a tutti i beni del raggruppamento": the same real right (owner,
bare owner, usufruct...) created on every bene below a raggruppamento, in one
transaction, after a preview. The rights stay on the beni: nothing ties them
to the raggruppamento afterwards.

Spec: docs/superpowers/specs/2026-11-10-beni-catastali-design.md ("Applica a
tutti i beni del ramo"); decisions of 2026-12-12 (to be reviewed after use):
beni whose shares would go above the whole, inactive beni and beni where the
soggetto already has the right in an overlapping period are skipped and listed.
"""
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.platform.models import Relazione
from app.core.platform_services.quote import parse_quota
from app.core.platform_services.relazione_service import RelazioneService

from ..models import Bene, Raggruppamento
from .raggruppamenti import discendenti_ids, percorso_testo
from .relazioni_bene import ENTITY_TYPE, _tipo_del_bene, crea_relazione_bene, somma_quote_al

FAMIGLIA = "diritti_reali"
NESSUN_BENE = "Nessun bene a cui applicare il diritto"
MOTIVO_NON_ATTIVO = "Bene non attivo"
MOTIVO_SOVRAPPOSTO = "Il soggetto ha già questo diritto nel periodo"


class AnteprimaSuperata(ValueError):
    """The beni to create differ from those the user confirmed in the preview."""


@dataclass
class EsitoBene:
    bene_id: int
    codice: str
    tipo_bene: str
    percorso: str
    crea: bool
    motivo: Optional[str] = None


def _si_sovrappone(rel: Relazione, inizio: Optional[date], fine: Optional[date]) -> bool:
    """Periods with None ends are unbounded on that side."""
    return ((rel.data_inizio is None or fine is None or rel.data_inizio <= fine)
            and (rel.data_fine is None or inizio is None or rel.data_fine >= inizio))


def _tipo_e_quota(db: Session, tipo: str, quota: Optional[str]):
    tipo_row = _tipo_del_bene(RelazioneService(db, None), tipo)
    if tipo_row.famiglia != FAMIGLIA:
        raise ValueError(f"'{tipo_row.nome_display}' non è un diritto reale: si applica a tutti i beni solo un diritto reale")
    frazione = None
    if quota:
        if not tipo_row.ammette_quota:
            raise ValueError(f"Il tipo '{tipo_row.nome_display}' non ammette una quota")
        num, den = parse_quota(quota)
        frazione = Fraction(num, den)
    return tipo_row, frazione


def anteprima_applica(db: Session, raggruppamento_id: int, soggetto_id: int, tipo: str, *,
                      quota: Optional[str], data_inizio: Optional[date], data_fine: Optional[date]) -> List[EsitoBene]:
    """What would happen on each bene below the raggruppamento (archived sub-raggruppamenti included)."""
    if db.get(Raggruppamento, raggruppamento_id) is None:
        raise LookupError("Raggruppamento non trovato")
    if data_inizio and data_fine and data_fine < data_inizio:
        raise ValueError("La data di fine precede quella di inizio")
    tipo_row, frazione = _tipo_e_quota(db, tipo, quota)

    per_id = {r.id: r for r in db.query(Raggruppamento)}
    beni = db.query(Bene).filter(Bene.raggruppamento_id.in_(discendenti_ids(db, raggruppamento_id))).all()
    righe = sorted(((percorso_testo(per_id, per_id[b.raggruppamento_id]), b) for b in beni),
                   key=lambda pb: (pb[0].lower(), pb[1].codice))
    esistenti = {}
    if beni:
        for r in (db.query(Relazione)
                  .filter(Relazione.entity_type == ENTITY_TYPE, Relazione.entity_id.in_([b.id for b in beni]),
                          Relazione.soggetto_id == soggetto_id, Relazione.ruolo_id == tipo_row.id)):
            esistenti.setdefault(r.entity_id, []).append(r)
    alla_data = data_inizio or date.today()

    esiti = []
    for percorso, b in righe:
        motivo = None
        if not b.attivo:
            motivo = MOTIVO_NON_ATTIVO
        elif any(_si_sovrappone(r, data_inizio, data_fine) for r in esistenti.get(b.id, [])):
            motivo = MOTIVO_SOVRAPPOSTO
        elif frazione is not None:
            somma = somma_quote_al(db, b.id, tipo, alla_data) + frazione
            if somma > 1:
                motivo = f"Le quote supererebbero l'intero ({somma})"
        esiti.append(EsitoBene(bene_id=b.id, codice=b.codice, tipo_bene=b.tipo_bene, percorso=percorso,
                               crea=motivo is None, motivo=motivo))
    return esiti


def applica_a_tutti(db: Session, tenant_schema: str, user_id: Optional[int], raggruppamento_id: int,
                    soggetto_id: int, tipo: str, *, quota: Optional[str], data_inizio: Optional[date],
                    data_fine: Optional[date], note: Optional[str],
                    beni_attesi: List[int]) -> Tuple[List[int], List[EsitoBene], List[str]]:
    """Creates the right on every bene of the preview (flush only; the caller commits or rolls back).
    Returns (ids of the new relations, skipped beni, warnings)."""
    esiti = anteprima_applica(db, raggruppamento_id, soggetto_id, tipo, quota=quota,
                              data_inizio=data_inizio, data_fine=data_fine)
    da_creare = [e for e in esiti if e.crea]
    # A preview that changed comes first: the form redoes it and shows the reasons.
    if sorted(e.bene_id for e in da_creare) != sorted(beni_attesi):
        raise AnteprimaSuperata("I beni del raggruppamento sono cambiati: rifai l'anteprima")
    if not da_creare:
        raise ValueError(NESSUN_BENE)
    creati, avvisi = [], []
    for e in da_creare:
        try:
            rel, av = crea_relazione_bene(db, tenant_schema, user_id, e.bene_id, soggetto_id, tipo, quota=quota,
                                          data_inizio=data_inizio, data_fine=data_fine, note=note)
        except ValueError as exc:
            raise ValueError(f"{e.codice}: {exc}") from exc
        creati.append(rel.id)
        avvisi.extend(f"{e.codice}: {a}" for a in av)
    return creati, [e for e in esiti if not e.crea], avvisi
