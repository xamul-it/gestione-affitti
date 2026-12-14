"""
Contract "obbligazioni economiche" between modules (docs/superpowers/specs/2026-12-13-contabilita-design.md §1).

A module that produces economic obligations (rent instalments, taxes, recurring expenses...) declares
in its manifest:

    "obbligazioni_economiche": {"provider": "mod.economia:obbligazioni",
                                "esito": "mod.economia:applica_esito",
                                "tipi": [{"tipo": "rata", "nome": "Rata", "scadenza_propria": True}]},
    "voci_economiche": [{"codice": ..., "nome": ..., "tipo": "COSTO|RICAVO", "natura": ...}],

and a module that manages payments (today only `contabilita`) declares
    "gestore_obbligazioni": "contabilita.integrazione:ricevi".

Hooks:
    provider(db, tenant_schema, chiave: Optional[str]) -> list[Obbligazione]   (chiave None → all, also cancelled)
    esito(db, tenant_schema, e: Esito) -> None
    gestore(db, tenant_schema, chiave: str) -> None

Rules: only modules enabled in the tenant are used; calls are synchronous inside the caller's
transaction (the hooks only flush); a hook that cannot be imported raises, so the write fails.
Without a gestore every function is a no-op and the modules keep their own simple "paid" flag.
"""
import importlib
import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Callable, Dict, List, Literal, Optional

from sqlalchemy.orm import Session

from app.core.platform_services.relazioni_moduli import moduli_attivi

logger = logging.getLogger(__name__)

Direzione = Literal["ENTRATA", "USCITA"]
StatoEsito = Literal["APERTA", "PARZIALE", "PAGATA", "ANNULLATA"]


@dataclass(frozen=True)
class BeneImporto:
    bene_id: int
    importo: Decimal


@dataclass(frozen=True)
class Titolare:
    soggetto_id: int
    ruolo: str
    quota: Fraction


@dataclass(frozen=True)
class Obbligazione:
    chiave: str
    direzione: Direzione
    voce: str
    descrizione: str
    importo: Decimal
    data_scadenza: date
    competenza_dal: Optional[date] = None
    competenza_al: Optional[date] = None
    beni: tuple = ()
    controparte_soggetto_id: Optional[int] = None
    controparte_testo: Optional[str] = None
    titolari: Optional[tuple] = None
    annullata: bool = False
    link: Optional[str] = None
    scadenza_propria: bool = False
    pagato_importo: Decimal = Decimal("0")
    pagato_il: Optional[date] = None


@dataclass(frozen=True)
class Esito:
    chiave: str
    stato: StatoEsito
    importo_pagato: Decimal
    data_ultimo_pagamento: Optional[date]


def schema_corrente(db: Session) -> Optional[str]:
    """Tenant schema of the session (first entry of its search_path), for callers without a request."""
    from sqlalchemy import text
    return db.execute(text("SELECT current_schema()")).scalar()


def _manifest_attivi(db: Session, tenant_schema: Optional[str]) -> Dict[str, dict]:
    """{technical_name: manifest} of the modules enabled in the tenant."""
    from app.core.module_system.models import Module

    attivi = moduli_attivi(db, tenant_schema)
    return {m.technical_name: (m.manifest or {}) for m in db.query(Module).order_by(Module.technical_name).all()
            if attivi is None or m.technical_name in attivi}


def _carica(path: str) -> Callable:
    module_name, func_name = path.split(":")
    return getattr(importlib.import_module(module_name), func_name)


def _modulo_della_chiave(chiave: str) -> str:
    return chiave.split(":", 1)[0]


def _hook_modulo(db, tenant_schema, modulo: str, nome: str) -> Optional[Callable]:
    conf = (_manifest_attivi(db, tenant_schema).get(modulo) or {}).get("obbligazioni_economiche") or {}
    return _carica(conf[nome]) if conf.get(nome) else None


def _gestori(db, tenant_schema) -> List[tuple]:
    return sorted((nome, m["gestore_obbligazioni"]) for nome, m in _manifest_attivi(db, tenant_schema).items()
                  if m.get("gestore_obbligazioni"))


def gestore(db: Session, tenant_schema: Optional[str]) -> Optional[str]:
    """Module that records the payments in the tenant, or None (the modules keep their own flag)."""
    g = _gestori(db, tenant_schema)
    if len(g) > 1:
        logger.warning("Più gestori di obbligazioni attivi (%s): vale %s", [n for n, _ in g], g[0][0])
    return g[0][0] if g else None


def cambiata(db: Session, tenant_schema: Optional[str], chiave: str) -> None:
    """Called by a module after creating, changing or cancelling an obligation (same transaction)."""
    g = _gestori(db, tenant_schema)
    if not g:
        return
    if len(g) > 1:
        logger.warning("Più gestori di obbligazioni attivi (%s): vale %s", [n for n, _ in g], g[0][0])
    _carica(g[0][1])(db, tenant_schema, chiave)


def leggi(db: Session, tenant_schema: Optional[str], chiave: str) -> Optional[Obbligazione]:
    provider = _hook_modulo(db, tenant_schema, _modulo_della_chiave(chiave), "provider")
    if provider is None:
        return None
    trovate = provider(db, tenant_schema, chiave)
    return trovate[0] if trovate else None


def elenca(db: Session, tenant_schema: Optional[str], modulo: str) -> List[Obbligazione]:
    """All the obligations of a module, cancelled ones included."""
    provider = _hook_modulo(db, tenant_schema, modulo, "provider")
    return list(provider(db, tenant_schema, None)) if provider else []


def esito(db: Session, tenant_schema: Optional[str], e: Esito) -> None:
    """The gestore tells the owner module the payment state of one obligation."""
    hook = _hook_modulo(db, tenant_schema, _modulo_della_chiave(e.chiave), "esito")
    if hook is not None:
        hook(db, tenant_schema, e)


def moduli_con_obbligazioni(db: Session, tenant_schema: Optional[str]) -> List[str]:
    return [nome for nome, m in _manifest_attivi(db, tenant_schema).items()
            if (m.get("obbligazioni_economiche") or {}).get("provider")]


def tipi(db: Session, tenant_schema: Optional[str], modulo: str) -> List[dict]:
    return list(((_manifest_attivi(db, tenant_schema).get(modulo) or {}).get("obbligazioni_economiche") or {})
                .get("tipi") or [])


def voci_dichiarate(db: Session, tenant_schema: Optional[str]) -> Dict[str, List[dict]]:
    return {nome: list(m["voci_economiche"]) for nome, m in _manifest_attivi(db, tenant_schema).items()
            if m.get("voci_economiche")}
