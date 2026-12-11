"""
Import of beni (unità immobiliari and land parcels), anagrafiche and diritti
from a parsed catasto visura.

build_proposal() diffs a VisuraParsed against the tenant DB and returns an
editable proposal; nothing is written. The proposal has one section per
"tipo di bene": unità here, terreni in visura_import_terreni; anagrafiche,
rights and the visura document are shared (visura_import_comune).

Matching rules (spec docs/superpowers/specs/2026-10-30-import-visure-catastali-design.md):
- soggetto: by codice fiscale; without CF, PERSONA_GIURIDICA by
  case-insensitive ragione_sociale, PERSONA_FISICA by name + birth date
  (several candidates: none is matched, creation deselected)
- bene: by comune (catastal code when both have it, else name) + sezione (only
  when both have it) + foglio + particella + denominatore + subalterno,
  leading zeros ignored; a unit and a land parcel are never the same bene
- diritto: same bene + same soggetto + same relation type (open relations of the
  diritti_reali family; co-owner and owner are both 'proprieta')
"""
import dataclasses
import logging
import re
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.file_storage import file_storage
from app.core.platform_services.documento_service import DocumentoService

from ..models import Bene, CategoriaCatastale, TipoImmobileCategoriaMap, UnitaImmobiliare
from ..schemas.immobili import RURALITA
from ..schemas.visura_import import CampoModifica, UnitaProposta, VisuraProposta
from .codice_generator_service import CodiceGeneratorService
from .tipo_immobile_default import TIPO_PER_CATEGORIA, tipi_suggeriti
from .variazioni_catastali import registra_variazioni
from .visura.models import FabbricatoParsed, VisuraParsed
from .visura.text import menziona_ruralita, strip_zeros
from .visura_import_comune import (  # noqa: F401  (re-exported: routes, lettura_documenti, tests)
    STALE_MSG,
    ImportResult,
    IndiceBeni,
    VisuraImportError,
    _resolve_comune,
    _unisci_intestati,
    build_soggetti,
    deseleziona_soggetti_superati,
    normalize_nome,
    piu_recente_di,
    proponi_diritti,
    scegli_bene,
    scrive_il_bene,
    scrivi_diritti,
    scrivi_soggetti,
    seleziona_soggetti_dei_superati,
    stato_beni,
    valida_diritti,
    visura_documento,
)
from .visura_import_collegamenti import (
    collegamenti_da_scrivere,
    proponi_collegamenti,
    scegli_collegamenti,
    scrivi_collegamenti,
)
from .visura_import_terreni import _label as _label_terreno
from .visura_import_terreni import carica_terreni, e_ente_urbano, proponi_terreni, scegli_terreni, scrivi_terreni, valida_terreni

logger = logging.getLogger(__name__)

NOTE_BLOCK_RE = re.compile(r"--- Dati catastali \(da visura [^\n]*\) ---\n.*?--- fine dati catastali ---", re.S)

DEFAULT_TIPO_BY_CATEGORIA = {
    "A/10": "Ufficio",
    "C/1": "Negozio",
    "C/2": "Magazzino",
    "C/6": "Box",
    "C/7": "Posto auto",
}
APPARTAMENTO_CATEGORIE = {f"A/{n}" for n in (1, 2, 3, 4, 5, 6, 7, 8, 9, 11)}


def note_block(f: FabbricatoParsed, numero: str, data_visura) -> str:
    righe = [f"--- Dati catastali (da visura {numero} del {data_visura.strftime('%d/%m/%Y')}) ---"]
    classamento = [f"Categoria {f.categoria}"]
    if f.classe:
        classamento.append(f"Classe {f.classe}")
    if f.consistenza:
        classamento.append(f"Consistenza {f.consistenza}")
    righe.append(", ".join(classamento))
    zona = []
    if f.zona_censuaria:
        zona.append(f"Zona censuaria {f.zona_censuaria}")
    if f.micro_zona:
        zona.append(f"Micro zona {f.micro_zona}")
    if f.sezione_urbana:
        zona.append(f"Sezione urbana {f.sezione_urbana}")
    if zona:
        righe.append(", ".join(zona))
    if f.annotazione_testo:
        righe.append(f"Annotazioni: {f.annotazione_testo}")
    righe.append("--- fine dati catastali ---")
    return "\n".join(righe)


def extract_note_block(note: Optional[str]) -> Optional[str]:
    if not note:
        return None
    m = NOTE_BLOCK_RE.search(note)
    return m.group(0) if m else None


def _block_body(block: Optional[str]) -> Optional[str]:
    """Block content without its header line, so a newer visura with the
    same data does not count as a change."""
    if not block:
        return None
    return block.split("\n", 1)[1] if "\n" in block else ""


def replace_note_block(note: Optional[str], block: str) -> str:
    if note and NOTE_BLOCK_RE.search(note):
        return NOTE_BLOCK_RE.sub(lambda _: block, note, count=1)
    if note and note.strip():
        return f"{note.rstrip()}\n\n{block}"
    return block


def _default_tipo(db: Session, categoria: str, categoria_id: Optional[int]) -> Optional[str]:
    if categoria_id is not None:
        mapping = (
            db.query(TipoImmobileCategoriaMap)
            .filter(
                TipoImmobileCategoriaMap.categoria_catastale_id == categoria_id,
                TipoImmobileCategoriaMap.is_user_defined.is_(True),
            )
            .order_by(TipoImmobileCategoriaMap.confidence_score.desc())
            .first()
        )
        if mapping:
            return mapping.tipo_immobile.capitalize()
    if categoria in APPARTAMENTO_CATEGORIE:
        return "Appartamento"
    return DEFAULT_TIPO_BY_CATEGORIA.get(categoria) or TIPO_PER_CATEGORIA.get(categoria)


def proponi_ruralita(f: FabbricatoParsed, existing: Optional[UnitaImmobiliare], avvisi: List[str]):
    """(value for a new unit, modifica for one on file) from the rurality annotation (plan 2026-12-01,
    Task 7). Only "ruralità accertata" gives a value; a request does not prove the requirement. A D/10 is
    rural by category: no field, a warning only when rurality was refused or not understood. A value on
    file that the visura would change is proposed deselected."""
    stato, testo = f.annotazione_ruralita, f.annotazione_testo
    if not menziona_ruralita(testo):
        return None, None
    d10 = f.categoria == "D/10"
    attuale = existing.ruralita if existing is not None else None
    if stato == "ACCERTATA":
        if d10:
            return None, None
        valore = "ABITATIVA" if f.categoria.startswith("A/") and f.categoria != "A/10" else "STRUMENTALE"
        if existing is None:
            return valore, None
        if attuale == valore:
            return None, None
        return valore, CampoModifica(campo="ruralita", attuale=attuale, nuovo=valore, selezionato=attuale is None)
    if stato == "RICHIESTA":
        if not d10:
            avvisi.append(f"Annotazione catastale «{testo}»: indica solo una richiesta di ruralità, "
                          "non un riconoscimento: la ruralità non viene registrata")
        return None, None
    if stato == "RESPINTA":
        if d10:
            avvisi.append(f"Annotazione catastale «{testo}»: ruralità respinta, classamento D/10 da verificare")
            return None, None
        if attuale is None:
            avvisi.append(f"Annotazione catastale «{testo}»: ruralità respinta")
            return None, None
        avvisi.append(f"Annotazione catastale «{testo}»: ruralità respinta, valuta se togliere "
                      "l'annotazione di ruralità registrata")
        return None, CampoModifica(campo="ruralita", attuale=attuale, nuovo=None, selezionato=False)
    avvisi.append(f"Annotazione catastale «{testo}»: testo sulla ruralità non riconosciuto, "
                  "la ruralità non viene registrata")
    return None, None


def _existing_units(db: Session) -> List[UnitaImmobiliare]:
    return db.query(UnitaImmobiliare).filter(
        UnitaImmobiliare.foglio.isnot(None), UnitaImmobiliare.particella.isnot(None)
    ).all()


def _float(value) -> Optional[float]:
    return float(value) if value is not None else None


def build_proposal(db: Session, visura: VisuraParsed, includi_terreni: bool = True) -> VisuraProposta:
    """includi_terreni=False (user without terreno.view): parcels are left out with a warning."""
    avvisi_globali = list(visura.warnings)
    if not includi_terreni and visura.terreni:
        avvisi_globali.append(f"{len(visura.terreni)} terreni nella visura non mostrati: "
                              "serve il permesso di vedere i terreni")
        visura = dataclasses.replace(visura, terreni=[])
    elif visura.terreni_count and not visura.terreni:
        avvisi_globali.append(f"{visura.terreni_count} terreni trovati nella visura: non importati")
    if any(e_ente_urbano(t) for t in visura.terreni):
        # Not created: the site of a building, no incomes; its intestati are not proposed either.
        for t in visura.terreni:
            if e_ente_urbano(t):
                avvisi_globali.append(f"Particella {_label_terreno(t)}: ente urbano, non creata come terreno")
        visura = dataclasses.replace(visura, terreni=[t for t in visura.terreni if not e_ente_urbano(t)])
    soggetti, soggetti_by_key = build_soggetti(db, visura, avvisi_globali)
    con_particelle = includi_terreni and any(f.particelle_terreni for f in visura.fabbricati)
    indice = IndiceBeni([*_existing_units(db), *(carica_terreni(db) if visura.terreni or con_particelle else [])])
    categorie = {c.codice: c.id for c in db.query(CategoriaCatastale).all()}

    abbinate = []
    for f in visura.fabbricati:
        avvisi: List[str] = []
        comune = _resolve_comune(db, f.codice_catastale_comune, f.comune, f.provincia)
        if comune:
            citta, provincia = comune.nome, comune.provincia_sigla
            cap = re.split(r"[,\-\s]+", comune.cap.strip())[0] if comune.cap else None
        else:
            citta, provincia, cap = f.comune.title(), f.provincia, None
            avvisi.append(f"Comune {f.comune} ({f.codice_catastale_comune}) non trovato nell'anagrafica comuni")
        trovate = indice.trova("UNITA", f.codice_catastale_comune, [citta, f.comune], f.sezione_urbana,
                               f.foglio, f.particella, None, f.subalterno)
        if len(trovate) > 1:
            avvisi.append(f"{len(trovate)} unità a sistema corrispondono a {_label(f)}: nessuna abbinata, "
                          "la creazione è deselezionata")
        abbinate.append((f, trovate[0] if len(trovate) == 1 else None, len(trovate) > 1, citta, provincia, cap, avvisi))
    stato = stato_beni(db, [e.id for _, e, *_ in abbinate if e is not None])

    unita: List[UnitaProposta] = []
    for f, existing, ambigua, citta, provincia, cap, avvisi in abbinate:
        categoria_id = categorie.get(f.categoria)
        superficie = f.superficie_escluse_aree if f.superficie_escluse_aree is not None else f.superficie_totale
        locali = int(f.vani) if f.vani is not None and f.vani == f.vani.to_integral_value() else None
        block = note_block(f, visura.numero, visura.data)

        nuovi = {
            "categoria_catastale_id": categoria_id,
            "rendita_catastale": _float(f.rendita),
            "superficie_mq": _float(superficie),
            "indirizzo": f.indirizzo,
            "piano": f.piano,
        }
        modifiche: List[CampoModifica] = []
        piu_recente = piu_recente_di(stato, existing.id if existing is not None else None, visura)
        ruralita, modifica_ruralita = proponi_ruralita(f, existing, avvisi)
        if existing is not None:
            for campo, nuovo in nuovi.items():
                attuale = getattr(existing, campo)
                if nuovo is not None and attuale != nuovo:
                    modifiche.append(CampoModifica(campo=campo, attuale=attuale, nuovo=nuovo))
            attuale_block = extract_note_block(existing.note)
            if _block_body(attuale_block) != _block_body(block):
                modifiche.append(CampoModifica(campo="note_catastali", attuale=attuale_block, nuovo=block))
            if modifica_ruralita is not None:
                modifiche.append(modifica_ruralita)
            if piu_recente is not None and modifiche:
                # Importing an older visura (e.g. for history) must not revert newer data by default.
                for m in modifiche:
                    m.selezionato = False
                avvisi.append(
                    f"Esiste una visura più recente ({piu_recente.strftime('%d/%m/%Y')}): "
                    "le modifiche sono deselezionate"
                )

        diritti, chiusure = proponi_diritti(
            db, visura, f.intestati, existing.id if existing is not None else None, stato, piu_recente,
            soggetti, soggetti_by_key, avvisi,
        )

        if existing is None:
            azione = "crea"
        elif modifiche or chiusure or any(d.azione == "crea" for d in diritti):
            azione = "aggiorna"
        else:
            azione = "invariato"

        unita.append(UnitaProposta(
            key=f"u{len(unita)}",
            azione=azione,
            unita_id=existing.id if existing is not None else None,
            foglio=f.foglio,
            particella=f.particella,
            subalterno=f.subalterno,
            sezione_urbana=f.sezione_urbana,
            tipo=existing.tipo if existing is not None else _default_tipo(db, f.categoria, categoria_id),
            indirizzo=f.indirizzo or (existing.indirizzo if existing is not None else ""),
            citta=existing.citta if existing is not None else citta,
            comune_codice=f.codice_catastale_comune or None,
            provincia=provincia,
            cap=cap,
            piano=f.piano,
            superficie_mq=_float(superficie),
            locali=locali,
            rendita_catastale=_float(f.rendita),
            categoria_catastale_id=categoria_id,
            categoria=f.categoria,
            note_catastali=block,
            ruralita=ruralita,
            modifiche=modifiche,
            diritti=diritti,
            chiusure=chiusure,
            data_visura_piu_recente=piu_recente,
            avvisi=avvisi,
            selezionato=not ambigua,
        ))

    terreni = proponi_terreni(db, visura, indice, soggetti, soggetti_by_key, avvisi_globali) if visura.terreni else []
    deseleziona_soggetti_superati(soggetti, [*unita, *terreni])
    collegamenti = proponi_collegamenti(
        db, visura.fabbricati, unita, terreni, indice,
        avvisa_assenti=bool(visura.terreni_count or visura.terreni_presenti or visura.terreni),
    ) if con_particelle else []

    return VisuraProposta(
        formato=visura.formato,
        numero_visura=visura.numero,
        data_visura=visura.data,
        soggetti=soggetti,
        unita=unita,
        terreni=terreni,
        collegamenti=collegamenti,
        tipi_suggeriti=tipi_suggeriti(db, [u.tipo for u in unita if u.tipo]),
        avvisi=avvisi_globali,
    )


# --- apply ------------------------------------------------------------------

UPDATABLE_FIELDS = {"categoria_catastale_id", "rendita_catastale", "superficie_mq", "indirizzo", "piano", "ruralita"}
EDITABLE_MAX_LEN = {"tipo": 50, "indirizzo": 255, "piano": 20}


def merge_client_choices(server: VisuraProposta, client: VisuraProposta) -> VisuraProposta:
    """Apply the user's choices onto a proposal re-derived server-side from
    the uploaded PDF. Only selection flags and, for new units, tipo /
    indirizzo / piano are taken from the client; every other value comes
    from the server. A proposal whose actions no longer match the DB state
    (already imported, soggetto created meanwhile...) is rejected."""
    if (client.numero_visura, client.formato) != (server.numero_visura, server.formato):
        raise VisuraImportError("La proposta non corrisponde alla visura caricata")

    client_soggetti = {s.key: s for s in client.soggetti}
    for s in server.soggetti:
        c = client_soggetti.get(s.key)
        if c is None or (c.azione, c.soggetto_id) != (s.azione, s.soggetto_id):
            raise VisuraImportError(STALE_MSG)
        s.selezionato = c.selezionato

    client_unita = {u.key: u for u in client.unita}
    for u in server.unita:
        c = client_unita.get(u.key)
        if c is None or (c.azione, c.unita_id, c.data_visura_piu_recente) != \
                (u.azione, u.unita_id, u.data_visura_piu_recente):
            raise VisuraImportError(STALE_MSG)
        scegli_bene(u, c)
        _scegli_ruralita(u, c)
        if u.azione == "crea":
            for campo, max_len in EDITABLE_MAX_LEN.items():
                value = getattr(c, campo)
                value = value.strip() if isinstance(value, str) else None
                if value and len(value) > max_len:
                    raise VisuraImportError(f"{campo.capitalize()} troppo lungo per l'unità {_label(u)}")
                setattr(u, campo, value or None if campo != "indirizzo" else value or "")
    scegli_terreni(server, client)
    scegli_collegamenti(server, client)
    seleziona_soggetti_dei_superati(server, [*server.unita, *server.terreni])
    return server


def _scegli_ruralita(server: UnitaProposta, client: UnitaProposta) -> None:
    """The user may switch a proposed rurality (ABITATIVA/STRUMENTALE) or clear it; never add one the
    visura does not give."""
    if server.ruralita is None:
        return
    if client.ruralita is not None and client.ruralita not in RURALITA:
        raise VisuraImportError(f"Annotazione di ruralità non valida per l'unità {_label(server)}")
    server.ruralita = client.ruralita
    for m in server.modifiche:
        if m.campo == "ruralita":
            m.nuovo = client.ruralita
            m.selezionato = m.selezionato and client.ruralita is not None


# Reading and confirming an import: anagrafiche, documents, and the data of the beni already on file.
PERMESSI_IMPORT = ("documenti.write", "soggetto.view", "soggetto.create", "soggetto.edit", "immobile.view")


def permessi_necessari(proposta: VisuraProposta) -> set:
    """Permissions of the beni the confirmed proposal writes, as from their own pages: creating a unit
    or a land parcel, or changing one on file (catastal fields, new or closed rights)."""
    permessi = set()
    for beni, prefisso in ((proposta.unita, "immobile"), (proposta.terreni, "terreno")):
        for b in beni:
            if not b.selezionato:
                continue
            if b.azione == "crea":
                permessi.add(f"{prefisso}.create")
            elif scrive_il_bene(b):
                permessi.add(f"{prefisso}.edit")
    unita = {u.key: u for u in proposta.unita}
    if any(unita[c.unita_key].azione != "crea" for c in collegamenti_da_scrivere(proposta)):
        permessi.add("immobile.edit")  # a link to a unit on file, as from its page
    return permessi


def _label(u) -> str:
    return f"foglio {u.foglio} particella {u.particella} sub {u.subalterno or '-'}"


def _validate(db: Session, proposta: VisuraProposta) -> Dict[str, UnitaImmobiliare]:
    """Check everything before writing anything; returns existing units by key."""
    from anagrafica_italiana.models import SoggettoAnagrafico
    for s in proposta.soggetti:
        if s.azione != "crea" and (s.soggetto_id is None or db.get(SoggettoAnagrafico, s.soggetto_id) is None):
            raise VisuraImportError(f"Anagrafica {s.nominativo} non più presente: ricarica la visura")
    existing: Dict[str, UnitaImmobiliare] = {}
    soggetti = {s.key: s for s in proposta.soggetti}
    for u in proposta.unita:
        if not u.selezionato:
            continue
        valida_diritti(u, soggetti, proposta.data_visura)
        if u.azione == "crea":
            missing = [c for c in ("tipo", "indirizzo", "citta") if not (getattr(u, c) or "").strip()]
            if missing:
                raise VisuraImportError(f"{', '.join(missing).capitalize()} mancante per l'unità {_label(u)}")
            continue
        unit = db.get(UnitaImmobiliare, u.unita_id) if u.unita_id else None
        if unit is None or [strip_zeros(x) for x in (unit.foglio, unit.particella, unit.subalterno)] != \
                [strip_zeros(x) for x in (u.foglio, u.particella, u.subalterno)]:
            raise VisuraImportError(f"Unità {_label(u)} non più corrispondente: ricarica la visura")
        existing[u.key] = unit
    return existing


def apply_proposal(
    db: Session,
    proposta: VisuraProposta,
    pdf_bytes: bytes,
    filename: str,
    tenant_schema: str,
    user_id: Optional[int] = None,
) -> ImportResult:
    existing_units = _validate(db, proposta)
    existing_terreni = valida_terreni(db, proposta, {s.key: s for s in proposta.soggetti})
    result = ImportResult()
    saved_files: List[str] = []
    try:
        soggetto_ids = scrivi_soggetti(db, proposta, result)
        generator = CodiceGeneratorService(db)
        service = DocumentoService(db, tenant_schema, user_id)
        unita_ids: Dict[str, int] = {}

        for u in proposta.unita:
            if not u.selezionato:
                continue
            if u.azione == "crea":
                unit = UnitaImmobiliare(
                    # Codes are unique among all beni, units and land parcels.
                    codice=generator.generate_codice(u.provincia, Bene),
                    codice_auto_generated=True,
                    tipo=u.tipo.strip(),
                    indirizzo=u.indirizzo.strip(),
                    citta=u.citta.strip(),
                    comune_codice=u.comune_codice,
                    cap=u.cap,
                    provincia=u.provincia,
                    piano=u.piano,
                    superficie_mq=u.superficie_mq,
                    locali=u.locali,
                    rendita_catastale=u.rendita_catastale,
                    foglio=u.foglio,
                    particella=u.particella,
                    subalterno=u.subalterno,
                    categoria_catastale_id=u.categoria_catastale_id,
                    ruralita=u.ruralita,
                    note=u.note_catastali,
                )
                db.add(unit)
                db.flush()
                result.unita_create.append(unit.id)
            else:
                unit = existing_units[u.key]
                documento = visura_documento(db, service, unit.id, proposta, pdf_bytes, filename, saved_files, result)
                nuovi = {m.campo: m.nuovo for m in u.modifiche if m.selezionato and m.campo in UPDATABLE_FIELDS}
                registra_variazioni(
                    db, unit, nuovi, origine="VISURA", documento_id=documento.id if documento else None,
                    data_riferimento=proposta.data_visura, utente_id=user_id,
                )
                changed = bool(nuovi)
                for campo, valore in nuovi.items():
                    setattr(unit, campo, valore)
                if any(m.selezionato and m.campo == "note_catastali" for m in u.modifiche):
                    unit.note = replace_note_block(unit.note, u.note_catastali)
                    changed = True
                if changed:
                    result.unita_aggiornate.append(unit.id)
            unita_ids[u.key] = unit.id
            scritti = scrivi_diritti(db, tenant_schema, user_id, unit.id, u, soggetto_ids, result)
            if scritti and u.azione != "crea" and unit.id not in result.unita_aggiornate:
                result.unita_aggiornate.append(unit.id)
            if u.azione == "crea":
                visura_documento(db, service, unit.id, proposta, pdf_bytes, filename, saved_files, result)

        terreni_ids = scrivi_terreni(db, proposta, existing_terreni, generator, service, soggetto_ids,
                                     tenant_schema, user_id, pdf_bytes, filename, saved_files, result)
        scrivi_collegamenti(db, proposta, unita_ids, terreni_ids, result)
        db.commit()
    except Exception as exc:
        db.rollback()
        for path in saved_files:
            file_storage.delete_file(path, tenant_schema)
        logger.exception("Import visura %s fallito: rollback eseguito", proposta.numero_visura)
        if isinstance(exc, LookupError):
            raise VisuraImportError(STALE_MSG) from exc
        if isinstance(exc, ValueError) and not isinstance(exc, VisuraImportError):
            # Rules of the relations (e.g. two open rights of the same soggetto): shown to the user.
            raise VisuraImportError(str(exc)) from exc
        raise
    return result
