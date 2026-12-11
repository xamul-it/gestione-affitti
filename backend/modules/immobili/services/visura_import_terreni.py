"""
Land parcels of a visura (plan 2026-12-01, 4c-2): proposal, client choices,
checks and writing. Rights, anagrafiche and the visura document are those of
the units (visura_import_comune).

A parcel on file is matched by comune + sezione + foglio + particella +
denominatore + subalterno; its portions are compared as a whole and, when
they change, replaced as a whole (one change "porzioni", the surface goes to
the catastal changes log). User fields (tipologia, edificabile, esente IMU,
servitù, nome, note) are never touched. Enti urbani are not created.
"""
import re
from decimal import Decimal
from typing import Dict, List, Optional

from sqlalchemy.orm import Session, selectinload

from ..models import Bene, Terreno, TerrenoPorzione
from ..schemas.visura_import import CampoModifica, PorzioneProposta, SoggettoProposta, TerrenoProposta, VisuraProposta
from .variazioni_catastali import registra_variazioni
from .visura.models import TerrenoParsed, VisuraParsed
from .visura_import_comune import (
    STALE_MSG,
    ImportResult,
    IndiceBeni,
    VisuraImportError,
    _intestato_key,
    _resolve_comune,
    chiave_bene,
    piu_recente_di,
    proponi_diritti,
    scegli_bene,
    scrivi_diritti,
    stato_beni,
    valida_diritti,
    visura_documento,
)

_ENTE_URBANO = re.compile(r"^ENT[EI] URBAN[OI]\b")


def carica_terreni(db: Session) -> List[Terreno]:
    return (
        db.query(Terreno).options(selectinload(Terreno.porzioni))
        .filter(Terreno.foglio.isnot(None), Terreno.particella.isnot(None))
        .all()
    )


def _label(t) -> str:
    particella = f"{t.particella}/{t.denominatore}" if t.denominatore else t.particella
    return f"foglio {t.foglio} particella {particella}"


def _porzioni(t: TerrenoParsed) -> List[PorzioneProposta]:
    return [PorzioneProposta(
        porzione=p.porzione, qualita=p.qualita, classe=p.classe, superficie_mq=float(p.superficie_mq),
        reddito_dominicale=p.reddito_dominicale, reddito_agrario=p.reddito_agrario, deduzioni=p.deduzioni,
    ) for p in t.porzioni]


def _deduzioni(valore: Optional[str]) -> Optional[str]:
    codici = {c for c in re.split(r"[,;\s]+", (valore or "").upper()) if c}
    return ", ".join(sorted(codici)) or None


def _euro(valore) -> Optional[Decimal]:
    return None if valore is None else Decimal(str(valore)).quantize(Decimal("0.01"))


def _firma(porzioni) -> list:
    """Portions compared as data: written by hand ("af,am") or from a visura ("AF, AM") they are equal."""
    righe = [
        ((p.porzione or "").upper(), (p.qualita or "").strip().upper(), (p.classe or "").upper() or None,
         round(float(p.superficie_mq or 0)), _euro(p.reddito_dominicale), _euro(p.reddito_agrario),
         _deduzioni(p.deduzioni))
        for p in porzioni
    ]
    # Sorted on text: values may be missing (None does not compare with str or Decimal).
    return sorted(righe, key=lambda r: tuple("" if v is None else str(v) for v in r))


def _porzioni_attuali(terreno: Terreno) -> List[dict]:
    return [PorzioneProposta(
        porzione=p.porzione, qualita=p.qualita, classe=p.classe, superficie_mq=p.superficie_mq,
        reddito_dominicale=p.reddito_dominicale, reddito_agrario=p.reddito_agrario, deduzioni=p.deduzioni,
    ).model_dump(mode="json") for p in terreno.porzioni]


def e_ente_urbano(t: TerrenoParsed) -> bool:
    return any(_ENTE_URBANO.match(p.qualita) for p in t.porzioni)


def proponi_terreni(db: Session, visura: VisuraParsed, indice: IndiceBeni, soggetti: List[SoggettoProposta],
                    soggetti_by_key: Dict[str, SoggettoProposta], avvisi_globali: List[str]) -> List[TerrenoProposta]:
    abbinati = []
    for t in visura.terreni:
        avvisi: List[str] = []
        comune = _resolve_comune(db, t.codice_catastale_comune, t.comune, t.provincia)
        if comune:
            nome_comune, provincia = comune.nome, comune.provincia_sigla
            cap = re.split(r"[,\-\s]+", comune.cap.strip())[0] if comune.cap else None
        else:
            nome_comune, provincia, cap = t.comune.title(), t.provincia, None
            avvisi.append(f"Comune {t.comune} ({t.codice_catastale_comune}) non trovato nell'anagrafica comuni")
        trovati = indice.trova("TERRENO", t.codice_catastale_comune, [nome_comune, t.comune], t.sezione,
                               t.foglio, t.particella, t.denominatore, t.subalterno)
        if len(trovati) > 1:
            avvisi.append(f"{len(trovati)} terreni a sistema corrispondono a {_label(t)}: nessuno abbinato, "
                          "la creazione è deselezionata")
        abbinati.append((t, trovati[0] if len(trovati) == 1 else None, len(trovati) > 1,
                         nome_comune, provincia, cap, avvisi))

    stato = stato_beni(db, [e.id for _, e, *_ in abbinati if e is not None])
    gruppi: Dict[tuple, int] = {}
    proposte: List[TerrenoProposta] = []
    for t, existing, ambiguo, nome_comune, provincia, cap, avvisi in abbinati:
        bene_id = existing.id if existing is not None else None
        piu_recente = piu_recente_di(stato, bene_id, visura)
        porzioni = _porzioni(t)
        modifiche: List[CampoModifica] = []
        if existing is not None:
            if t.partita and existing.partita != t.partita:
                modifiche.append(CampoModifica(campo="partita", attuale=existing.partita, nuovo=t.partita))
            if _firma(existing.porzioni) != _firma(porzioni):
                modifiche.append(CampoModifica(campo="porzioni", attuale=_porzioni_attuali(existing),
                                               nuovo=[p.model_dump(mode="json") for p in porzioni]))
            if piu_recente is not None and modifiche:
                for m in modifiche:
                    m.selezionato = False
                avvisi.append(f"Esiste una visura più recente ({piu_recente.strftime('%d/%m/%Y')}): "
                              "le modifiche sono deselezionate")
        diritti, chiusure = proponi_diritti(db, visura, t.intestati, bene_id, stato, piu_recente,
                                            soggetti, soggetti_by_key, avvisi)
        if existing is None:
            azione = "crea"
        elif modifiche or chiusure or any(d.azione == "crea" for d in diritti):
            azione = "aggiorna"
        else:
            azione = "invariato"
        firma = tuple((_intestato_key(i), i.tipo_diritto.value, i.quota) for i in t.intestati)
        proposte.append(TerrenoProposta(
            key=f"t{len(proposte)}",
            azione=azione,
            terreno_id=bene_id,
            comune=existing.comune if existing is not None else nome_comune,
            comune_codice=t.codice_catastale_comune or None,
            provincia=provincia,
            cap=cap,
            sezione=t.sezione,
            foglio=t.foglio,
            particella=t.particella,
            denominatore=t.denominatore,
            subalterno=t.subalterno,
            partita=t.partita,
            porzioni=porzioni,
            superficie_mq=float(t.superficie_mq),
            reddito_dominicale=sum((p.reddito_dominicale or Decimal(0) for p in t.porzioni), Decimal(0)),
            reddito_agrario=sum((p.reddito_agrario or Decimal(0) for p in t.porzioni), Decimal(0)),
            gruppo=gruppi.setdefault(firma, len(gruppi)),
            modifiche=modifiche,
            diritti=diritti,
            chiusure=chiusure,
            data_visura_piu_recente=piu_recente,
            avvisi=avvisi,
            selezionato=not ambiguo,
        ))
    return proposte


def scegli_terreni(server: VisuraProposta, client: VisuraProposta) -> None:
    client_terreni = {t.key: t for t in client.terreni}
    for t in server.terreni:
        c = client_terreni.get(t.key)
        if c is None or (c.azione, c.terreno_id, c.data_visura_piu_recente) != \
                (t.azione, t.terreno_id, t.data_visura_piu_recente):
            raise VisuraImportError(STALE_MSG)
        scegli_bene(t, c)


def valida_terreni(db: Session, proposta: VisuraProposta, soggetti: Dict[str, SoggettoProposta]) -> Dict[str, Terreno]:
    esistenti: Dict[str, Terreno] = {}
    for t in proposta.terreni:
        if not t.selezionato:
            continue
        valida_diritti(t, soggetti, proposta.data_visura)
        if t.azione == "crea":
            if not t.comune.strip():
                raise VisuraImportError(f"Comune mancante per il terreno {_label(t)}")
            continue
        terreno = db.get(Terreno, t.terreno_id) if t.terreno_id else None
        if terreno is None or chiave_bene("TERRENO", terreno.foglio, terreno.particella, terreno.denominatore,
                                          terreno.subalterno) != \
                chiave_bene("TERRENO", t.foglio, t.particella, t.denominatore, t.subalterno):
            raise VisuraImportError(f"Terreno {_label(t)} non più corrispondente: ricarica la visura")
        esistenti[t.key] = terreno
    return esistenti


def _nuove_porzioni(t: TerrenoProposta) -> List[TerrenoPorzione]:
    return [TerrenoPorzione(**p.model_dump()) for p in t.porzioni]


def scrivi_terreni(db: Session, proposta: VisuraProposta, esistenti: Dict[str, Terreno], generator, service,
                   soggetto_ids: Dict[str, int], tenant_schema: str, user_id: Optional[int], pdf_bytes: bytes,
                   filename: str, saved_files: List[str], result: ImportResult) -> Dict[str, int]:
    """Writes the selected parcels; returns their ids by proposal key."""
    ids: Dict[str, int] = {}
    for t in proposta.terreni:
        if not t.selezionato:
            continue
        if t.azione == "crea":
            terreno = Terreno(
                codice=generator.generate_codice(t.provincia, Bene),
                comune=t.comune.strip(),
                comune_codice=t.comune_codice,
                provincia=t.provincia,
                cap=t.cap,
                sezione=t.sezione,
                foglio=t.foglio,
                particella=t.particella,
                denominatore=t.denominatore,
                subalterno=t.subalterno,
                partita=t.partita,
                porzioni=_nuove_porzioni(t),
            )
            terreno.ricalcola_superficie()
            db.add(terreno)
            db.flush()
            result.terreni_creati.append(terreno.id)
        else:
            terreno = esistenti[t.key]
            documento = visura_documento(db, service, terreno.id, proposta, pdf_bytes, filename, saved_files, result)
            scelte = {m.campo for m in t.modifiche if m.selezionato}
            if "porzioni" in scelte:
                registra_variazioni(
                    db, terreno, {"superficie_mq": float(sum(p.superficie_mq for p in t.porzioni))},
                    origine="VISURA", documento_id=documento.id if documento else None,
                    data_riferimento=proposta.data_visura, utente_id=user_id,
                )
                terreno.porzioni = _nuove_porzioni(t)
                terreno.ricalcola_superficie()
            if "partita" in scelte:
                terreno.partita = t.partita
            if scelte:
                result.terreni_aggiornati.append(terreno.id)
        scritti = scrivi_diritti(db, tenant_schema, user_id, terreno.id, t, soggetto_ids, result)
        if scritti and t.azione != "crea" and terreno.id not in result.terreni_aggiornati:
            result.terreni_aggiornati.append(terreno.id)
        if t.azione == "crea":
            visura_documento(db, service, terreno.id, proposta, pdf_bytes, filename, saved_files, result)
        ids[t.key] = terreno.id
    return ids
