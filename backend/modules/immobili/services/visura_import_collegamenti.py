"""
FABBRICATO_SU_PARTICELLA proposed from a visura (plan 2026-12-01, Task 8).

A unit's "Particelle corrispondenti al catasto terreni" name the parcels it stands on.
The link parcel -> unit is proposed when the parcel is on file or created by the same
import; no parcel is ever invented (an ente urbano is not created as a terreno, so its
building gets a warning instead, and only when the visura carries land parcels: for a
city flat the parcel is always an ente urbano and the warning would be noise). The
visura gives no start date.
"""
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from ..models import CollegamentoBeni
from ..schemas.visura_import import CollegamentoProposta, TerrenoProposta, UnitaProposta, VisuraProposta
from .collegamenti_beni import crea_collegamento
from .visura.models import FabbricatoParsed
from .visura.text import strip_zeros
from .visura_import_comune import STALE_MSG, ImportResult, IndiceBeni, VisuraImportError

TIPO = "FABBRICATO_SU_PARTICELLA"


def _terreno_nuovo(terreni: List[TerrenoProposta], codice: str, foglio: str, particella: str) -> List[TerrenoProposta]:
    return [
        t for t in terreni
        if t.azione == "crea" and (t.comune_codice or "") == codice and not t.denominatore and not t.subalterno
        and (strip_zeros(t.foglio), strip_zeros(t.particella)) == (strip_zeros(foglio), strip_zeros(particella))
    ]


def _gia_collegati(db: Session, terreno_id: int, unita_id: Optional[int]) -> bool:
    return unita_id is not None and db.query(CollegamentoBeni).filter(
        CollegamentoBeni.bene_id == terreno_id, CollegamentoBeni.bene_collegato_id == unita_id,
        CollegamentoBeni.tipo == TIPO, CollegamentoBeni.data_fine.is_(None),
    ).first() is not None


def proponi_collegamenti(db: Session, fabbricati: List[FabbricatoParsed], unita: List[UnitaProposta],
                         terreni: List[TerrenoProposta], indice: IndiceBeni,
                         avvisa_assenti: bool) -> List[CollegamentoProposta]:
    """`unita` in the order of `fabbricati`; `indice` must hold the land parcels on file."""
    per_key = {t.key: t for t in terreni}
    out: List[CollegamentoProposta] = []
    proposti = set()  # (unit, parcel): a parcel listed twice, or as "25" and "0025", gives one link
    for f, u in zip(fabbricati, unita):
        for codice, foglio, particella in f.particelle_terreni:
            esistenti = indice.trova("TERRENO", codice, [f.comune, u.citta], None, foglio, particella, None, None)
            nuovi = _terreno_nuovo(terreni, codice, foglio, particella)
            etichetta = f"{strip_zeros(foglio)}/{strip_zeros(particella)}"
            if len(esistenti) + len(nuovi) > 1:
                u.avvisi.append(f"Particella {etichetta}: più terreni corrispondenti, il fabbricato non viene "
                                "collegato alla particella")
                continue
            if not esistenti and not nuovi:
                if avvisa_assenti:
                    u.avvisi.append(f"Particella {etichetta} non trovata tra i terreni (ente urbano o non "
                                    "importata): il fabbricato non viene collegato alla particella")
                continue
            terreno_id = esistenti[0].id if esistenti else None
            if terreno_id is not None and _gia_collegati(db, terreno_id, u.unita_id):
                continue
            terreno_key = nuovi[0].key if nuovi else None
            coppia = (u.unita_id or u.key, terreno_id or terreno_key)
            if coppia in proposti:
                continue
            proposti.add(coppia)
            out.append(CollegamentoProposta(
                key=f"c{len(out)}", unita_key=u.key, terreno_id=terreno_id, terreno_key=terreno_key,
                foglio=foglio, particella=particella,
                selezionato=u.selezionato and (terreno_key is None or per_key[terreno_key].selezionato),
            ))
    return out


def _dipendenze_selezionate(proposta: VisuraProposta, c: CollegamentoProposta) -> bool:
    unita = next(u for u in proposta.unita if u.key == c.unita_key)
    terreno = next((t for t in proposta.terreni if t.key == c.terreno_key), None)
    return unita.selezionato and (c.terreno_key is None or (terreno is not None and terreno.selezionato))


def scegli_collegamenti(server: VisuraProposta, client: VisuraProposta) -> None:
    """The links come from the server; the client only selects them. A link follows its unit and its
    new parcel: deselecting either leaves it out."""
    stato = lambda p: {(c.key, c.unita_key, c.terreno_id, c.terreno_key) for c in p.collegamenti}  # noqa: E731
    if stato(server) != stato(client):
        raise VisuraImportError(STALE_MSG)
    scelte = {c.key: c.selezionato for c in client.collegamenti}
    for c in server.collegamenti:
        c.selezionato = scelte[c.key] and _dipendenze_selezionate(server, c)


def collegamenti_da_scrivere(proposta: VisuraProposta) -> List[CollegamentoProposta]:
    return [c for c in proposta.collegamenti if c.selezionato and _dipendenze_selezionate(proposta, c)]


def scrivi_collegamenti(db: Session, proposta: VisuraProposta, unita_ids: Dict[str, int],
                        terreni_ids: Dict[str, int], result: ImportResult) -> None:
    for c in collegamenti_da_scrivere(proposta):
        terreno_id = c.terreno_id if c.terreno_id is not None else terreni_ids[c.terreno_key]
        crea_collegamento(db, terreno_id, unita_ids[c.unita_key], TIPO, None, None)
        result.collegamenti_creati += 1
