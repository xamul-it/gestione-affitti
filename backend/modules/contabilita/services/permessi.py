"""Visibility of partite (spec §2 Permessi, choice 7): a partita with beni is visible only with the
.view permission of the type of EVERY bene (fail closed); totals count only visible partite."""
from typing import Iterable, Optional, Set

from sqlalchemy import exists

from immobili.models import Bene

from ..models import Partita, PartitaBene

PERMESSO_TIPO = {"UNITA": "immobile.view", "TERRENO": "terreno.view"}


def permessi_utente(user) -> Set[str]:
    if getattr(user, "is_superuser", False):
        return {"*"}
    return set(user.get_permissions() or ())


def tipi_non_visibili(permessi: Set[str]) -> list:
    if "*" in permessi:
        return []
    return [tipo for tipo, permesso in PERMESSO_TIPO.items() if permesso not in permessi]


def filtra_partite(query, permessi: Set[str]):
    nascosti = tipi_non_visibili(permessi)
    if not nascosti:
        return query
    return query.filter(~exists().where(PartitaBene.partita_id == Partita.id, PartitaBene.bene_id == Bene.id,
                                        Bene.tipo_bene.notin_(list(PERMESSO_TIPO)) | Bene.tipo_bene.in_(nascosti)))


def beni_visibili(db, bene_ids: Iterable[int], permessi: Set[str]) -> bool:
    ids = list(bene_ids)
    nascosti = tipi_non_visibili(permessi)
    if not ids or not nascosti:
        return True
    return db.query(Bene.id).filter(Bene.id.in_(ids), Bene.tipo_bene.in_(nascosti)).first() is None


def partita_visibile(db, partita: Optional[Partita], permessi: Set[str]) -> bool:
    return partita is not None and beni_visibili(db, [b.bene_id for b in partita.beni], permessi)
