"""
Catalogue of voci (spec §2 Voci): the base voci of contabilita plus the `voci_economiche` declared in
the manifests of the enabled modules, synced like the document types. A voce no longer declared by
anyone is deactivated, never deleted (partite refer to it).
"""
from typing import Dict, Optional

from sqlalchemy.orm import Session

from app.core.platform_services import obbligazioni
from app.core.platform_services.document_type_sync import SyncReport

from ..models import NaturaVoce, Voce

VOCI_BASE = [
    {"codice": "IMU", "nome": "IMU", "tipo": "COSTO", "natura": "IMPOSTA_BENE"},
    {"codice": "TARI", "nome": "TARI", "tipo": "COSTO", "natura": "ORDINARIA"},
    {"codice": "CONSORZIO_BONIFICA", "nome": "Consorzio di bonifica", "tipo": "COSTO", "natura": "IMPOSTA_BENE"},
    {"codice": "CONDOMINIO_ORDINARIO", "nome": "Condominio, spese ordinarie", "tipo": "COSTO", "natura": "ORDINARIA"},
    {"codice": "CONDOMINIO_STRAORDINARIO", "nome": "Condominio, spese straordinarie", "tipo": "COSTO",
     "natura": "STRAORDINARIA"},
    {"codice": "MANUTENZIONE_ORDINARIA", "nome": "Manutenzione ordinaria", "tipo": "COSTO", "natura": "ORDINARIA"},
    {"codice": "MANUTENZIONE_STRAORDINARIA", "nome": "Manutenzione straordinaria", "tipo": "COSTO",
     "natura": "STRAORDINARIA"},
    {"codice": "PICCOLA_MANUTENZIONE", "nome": "Piccola manutenzione", "tipo": "COSTO",
     "natura": "PICCOLA_MANUTENZIONE"},
    {"codice": "ASSICURAZIONE", "nome": "Assicurazione", "tipo": "COSTO", "natura": "IMPOSTA_BENE"},
    {"codice": "UTENZA_LUCE", "nome": "Utenza luce", "tipo": "COSTO", "natura": "ORDINARIA"},
    {"codice": "UTENZA_GAS", "nome": "Utenza gas", "tipo": "COSTO", "natura": "ORDINARIA"},
    {"codice": "UTENZA_ACQUA", "nome": "Utenza acqua", "tipo": "COSTO", "natura": "ORDINARIA"},
    {"codice": "CANONE_LOCAZIONE", "nome": "Canone di locazione", "tipo": "RICAVO", "natura": "RICAVO_GODIMENTO"},
    {"codice": "ALTRO_COSTO", "nome": "Altro costo", "tipo": "COSTO", "natura": "ALTRO"},
    {"codice": "ALTRO_RICAVO", "nome": "Altro ricavo", "tipo": "RICAVO", "natura": "ALTRO"},
]

_NATURE = {n.value for n in NaturaVoce}


def _attese(db: Session, tenant_schema: Optional[str], report: SyncReport) -> Dict[str, dict]:
    attese = {v["codice"]: dict(v, modulo=None) for v in VOCI_BASE}
    dichiaranti: Dict[str, str] = {}
    for modulo, voci in sorted(obbligazioni.voci_dichiarate(db, tenant_schema).items()):
        for v in voci:
            codice = v.get("codice")
            if not codice or v.get("tipo") not in ("COSTO", "RICAVO") or v.get("natura") not in _NATURE:
                report.errori.append(f"{modulo}: voce non valida {v!r}")
                continue
            if codice in dichiaranti:
                report.errori.append(f"{codice}: dichiarata da {dichiaranti[codice]} e da {modulo}, vale {dichiaranti[codice]}")
                continue
            dichiaranti[codice] = modulo
            attese[codice] = {"codice": codice, "nome": v.get("nome") or codice, "tipo": v["tipo"],
                              "natura": v["natura"], "modulo": modulo}
    return attese


def sincronizza_voci(db: Session, tenant_schema: Optional[str]) -> SyncReport:
    report = SyncReport()
    attese = _attese(db, tenant_schema, report)
    esistenti = {v.codice: v for v in db.query(Voce).all()}
    for codice, a in attese.items():
        v = esistenti.get(codice)
        if v is None:
            db.add(Voce(codice=codice, nome=a["nome"], tipo=a["tipo"], natura=a["natura"], modulo=a["modulo"],
                        attivo=True))
            report.creati.append(codice)
        elif (v.nome, v.tipo, v.natura, v.modulo, v.attivo) != (a["nome"], a["tipo"], a["natura"], a["modulo"], True):
            v.nome, v.tipo, v.natura, v.modulo, v.attivo = a["nome"], a["tipo"], a["natura"], a["modulo"], True
            report.aggiornati.append(codice)
    for codice, v in esistenti.items():
        if codice not in attese and v.attivo:
            v.attivo = False
            report.disattivati.append(codice)
    db.flush()
    return report
