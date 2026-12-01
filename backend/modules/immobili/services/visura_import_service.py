"""
Import of unità immobiliari, anagrafiche and diritti from a parsed catasto
visura.

build_proposal() diffs a VisuraParsed against the tenant DB and returns an
editable proposal; nothing is written. The proposal is organised per "tipo
di bene" (only fabbricati today) so terreni can be added as a new section.

Matching rules (spec docs/superpowers/specs/2026-10-30-import-visure-catastali-design.md):
- soggetto: by codice fiscale; without CF, PERSONA_GIURIDICA by
  case-insensitive ragione_sociale, PERSONA_FISICA by name + birth date
  (several candidates: none is matched, creation deselected)
- unità: by città + foglio + particella + subalterno (leading zeros ignored)
- diritto: same unità + same soggetto + same relation type (open relations of the
  diritti_reali family; co-owner and owner are both 'proprieta')
"""
import dataclasses
from datetime import date
import io
import logging
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from math import lcm
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from anagrafica_italiana.models import ComuneItalia, SoggettoAnagrafico, TipoSoggetto
from app.core.file_storage import file_storage
from app.core.platform.models import Documento, EntityType, TipoDocumento, TipoDocumentoEnum
from app.core.platform_services.documento_service import DocumentoService, FileInput
from app.core.platform_services.relazione_service import RelazioneService

from ..models import (
    CategoriaCatastale,
    TipoImmobileCategoriaMap,
    UnitaImmobiliare,
)
from ..models.tipo_diritto import TipoDiritto
from ..schemas.visura_import import (
    CampoModifica,
    ChiusuraProposta,
    DirittoProposta,
    SoggettoProposta,
    UnitaProposta,
    VisuraProposta,
)
from .codice_generator_service import CodiceGeneratorService
from .visura.models import FabbricatoParsed, IntestatoParsed, VisuraParsed
from .visura.text import strip_zeros
from .relazioni_bene import MAPPA_TIPO_DIRITTO, crea_relazione_bene, relazioni_del_bene
from .variazioni_catastali import registra_variazioni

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

SOGGETTO_CAMPI_COMPLETABILI = ("cognome", "nome", "data_nascita", "luogo_nascita")


def normalize_nome(value: Optional[str]) -> str:
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[^a-zA-Z0-9 ]", " ", value)
    return re.sub(r"\s+", " ", value).strip().lower()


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


def _unit_key(citta: Optional[str], foglio, particella, sub) -> Tuple:
    return (normalize_nome(citta), strip_zeros(foglio), strip_zeros(particella), strip_zeros(sub))


def _resolve_comune(db: Session, codice: Optional[str], nome: Optional[str],
                    provincia: Optional[str] = None) -> Optional[ComuneItalia]:
    if codice:
        c = db.query(ComuneItalia).filter(ComuneItalia.codice_catastale == codice).first()
        if c:
            return c
    if not nome:
        return None
    candidates = db.query(ComuneItalia).filter(ComuneItalia.nome_normalized == normalize_nome(nome)).all()
    if provincia:
        same_prov = [c for c in candidates if c.provincia_sigla == provincia]
        candidates = same_prov or candidates
    return candidates[0] if len(candidates) == 1 else None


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
    return DEFAULT_TIPO_BY_CATEGORIA.get(categoria)


def _soggetto_display(s: SoggettoAnagrafico) -> str:
    if s.ragione_sociale:
        return s.ragione_sociale
    return " ".join(p for p in (s.cognome, s.nome) if p) or f"Soggetto {s.id}"


def _intestato_key(i: IntestatoParsed) -> str:
    if i.codice_fiscale:
        return i.codice_fiscale
    nascita = f":{i.data_nascita.isoformat()}" if i.data_nascita else ""
    return f"nome:{normalize_nome(i.nominativo)}{nascita}"


def _candidati_persona(db: Session, i: IntestatoParsed) -> List[SoggettoAnagrafico]:
    """Persons without a CF in the visura: same name and birth date."""
    stessa_nascita = db.query(SoggettoAnagrafico).filter(
        SoggettoAnagrafico.tipo_soggetto == TipoSoggetto.PERSONA_FISICA,
        SoggettoAnagrafico.data_nascita == i.data_nascita,
    ).all()
    nome = normalize_nome(i.nominativo)
    return [s for s in stessa_nascita if normalize_nome(f"{s.cognome or ''} {s.nome or ''}") == nome]


def _match_soggetto(db: Session, i: IntestatoParsed) -> Optional[SoggettoAnagrafico]:
    if not i.codice_fiscale and not i.persona_giuridica:
        candidati = _candidati_persona(db, i)
        return candidati[0] if len(candidati) == 1 else None
    if i.codice_fiscale:
        q = db.query(SoggettoAnagrafico)
        if i.codice_fiscale.isdigit():
            # Companies: the 11-digit CF often equals the P.IVA, and manually
            # entered companies may have only partita_iva set.
            return q.filter(or_(
                SoggettoAnagrafico.codice_fiscale == i.codice_fiscale,
                SoggettoAnagrafico.partita_iva == i.codice_fiscale,
            )).first()
        return q.filter(SoggettoAnagrafico.codice_fiscale == i.codice_fiscale).first()
    return (
        db.query(SoggettoAnagrafico)
        .filter(
            SoggettoAnagrafico.tipo_soggetto == TipoSoggetto.PERSONA_GIURIDICA,
            func.lower(SoggettoAnagrafico.ragione_sociale) == i.nominativo.lower(),
        )
        .first()
    )


def _build_soggetti(db: Session, visura: VisuraParsed, avvisi: List[str]
                    ) -> Tuple[List[SoggettoProposta], Dict[str, SoggettoProposta]]:
    proposte: List[SoggettoProposta] = []
    by_key: Dict[str, SoggettoProposta] = {}
    for f in visura.fabbricati:
        for i in f.intestati:
            k = _intestato_key(i)
            if k in by_key:
                continue
            existing = _match_soggetto(db, i)
            ambiguo = False
            if existing is None and not i.codice_fiscale and not i.persona_giuridica:
                n = len(_candidati_persona(db, i))
                if n > 1:
                    ambiguo = True
                    avvisi.append(
                        f"{n} anagrafiche corrispondono a {i.nominativo} nato/a il "
                        f"{i.data_nascita.strftime('%d/%m/%Y')}: nessuna abbinata, la creazione è deselezionata"
                    )
            campi: List[str] = []
            if existing is None:
                azione = "crea"
            else:
                if not i.persona_giuridica:
                    campi = [c for c in SOGGETTO_CAMPI_COMPLETABILI
                             if getattr(existing, c) in (None, "") and getattr(i, c) not in (None, "")]
                azione = "aggiorna" if campi else "invariato"
            p = SoggettoProposta(
                key=f"s{len(proposte)}",
                azione=azione,
                soggetto_id=existing.id if existing else None,
                persona_giuridica=i.persona_giuridica,
                nominativo=i.nominativo,
                cognome=i.cognome,
                nome=i.nome,
                ragione_sociale=i.ragione_sociale,
                codice_fiscale=i.codice_fiscale,
                data_nascita=i.data_nascita,
                luogo_nascita=i.luogo_nascita,
                campi_da_completare=campi,
                ambiguo=ambiguo,
                selezionato=not ambiguo,
            )
            proposte.append(p)
            by_key[k] = p
    return proposte, by_key


def _existing_units(db: Session) -> Dict[Tuple, UnitaImmobiliare]:
    units = db.query(UnitaImmobiliare).filter(
        UnitaImmobiliare.foglio.isnot(None), UnitaImmobiliare.particella.isnot(None)
    ).all()
    return {_unit_key(u.citta, u.foglio, u.particella, u.subalterno): u for u in units}


def _float(value) -> Optional[float]:
    return float(value) if value is not None else None


def _tipo_relazione(tipo_diritto) -> str:
    return MAPPA_TIPO_DIRITTO[tipo_diritto.name]


def _diritti_esistenti(db: Session, unita_id: int) -> List[Tuple[dict, int]]:
    """(open relation, soggetto_id) pairs of the diritti_reali of a unit."""
    righe = relazioni_del_bene(db, None, unita_id, solo_correnti=True)["diritti_reali"]
    return [(r, r["soggetto_id"]) for r in righe]


def _diritti_storici(db: Session, unita_id: int) -> set:
    """(soggetto_id, tipo) of the rights of a unit already closed: an older visura does not propose them again."""
    righe = relazioni_del_bene(db, None, unita_id)["diritti_reali"]
    return {(r["soggetto_id"], r["tipo"]) for r in righe if r["data_fine"] is not None and r["data_fine"] < date.today()}


def _frazione(numeratore: Optional[int], denominatore: Optional[int]) -> Optional[Fraction]:
    return Fraction(numeratore, denominatore) if numeratore and denominatore else None


def _testo_quota(numeratore: Optional[int], denominatore: Optional[int]) -> str:
    return f"{numeratore}/{denominatore}" if numeratore is not None and denominatore else "-"


QUOTA_MAX = 2**31 - 1


def _unisci_intestati(intestati: List[IntestatoParsed]) -> List[IntestatoParsed]:
    """One row per soggetto and relation type: a visura may list the same right twice (1/2 + 1/4 by
    different titles). Shares are added as written, on the common denominator (least common multiple
    when they differ), never reduced; the texts are kept side by side."""
    gruppi: Dict[Tuple[str, str], List[IntestatoParsed]] = {}
    for i in intestati:
        gruppi.setdefault((_intestato_key(i), _tipo_relazione(i.tipo_diritto)), []).append(i)
    uniti: List[IntestatoParsed] = []
    for righe in gruppi.values():
        if len(righe) == 1:
            uniti.append(righe[0])
            continue
        quota = None
        tipo = righe[0].tipo_diritto
        if all(r.quota for r in righe):
            den = lcm(*(d for _, d in (r.quota for r in righe)))
            num = sum(n * (den // d) for n, d in (r.quota for r in righe))
            # A share above the whole or beyond the DB integers is not a share: left to the user.
            if num <= den <= QUOTA_MAX:
                quota = (num, den)
                if num == den and tipo == TipoDiritto.COMPROPRIETARIO:
                    tipo = TipoDiritto.PROPRIETARIO
        # One deed date only when every row derives from the same date; the texts are kept.
        date_atti = {r.atto_data for r in righe}
        testi_atti = list(dict.fromkeys(r.atto_testo for r in righe if r.atto_testo))
        uniti.append(dataclasses.replace(
            righe[0], quota=quota, tipo_diritto=tipo, diritto_testo=" + ".join(r.diritto_testo for r in righe),
            atto_data=date_atti.pop() if len(date_atti) == 1 else None,
            atto_testo=" + ".join(testi_atti) or None,
        ))
    return uniti


def _data_visura_corrente(db: Session, unit_id: int):
    """data_riferimento of the visura currently in force for the unit, if any."""
    return (
        db.query(Documento.data_riferimento)
        .join(TipoDocumento, TipoDocumento.id == Documento.tipo_documento_id)
        .filter(
            Documento.entity_type == EntityType.IMMOBILE,
            Documento.entity_id == unit_id,
            TipoDocumento.codice == "VISURA_CATASTALE",
            Documento.stato == "CORRENTE",
        )
        .order_by(Documento.data_riferimento.desc().nullslast())
        .limit(1)
        .scalar()
    )


def _iniziato_dopo(rel: dict, data_visura) -> bool:
    return rel["data_inizio"] is not None and rel["data_inizio"] > data_visura


def _proponi_chiusure(db: Session, visura: VisuraParsed, esistenti, visti, diritti: List[DirittoProposta],
                      soggetti: List[SoggettoProposta], atti, quote_cambiate, avvisi: List[str]
                      ) -> List[ChiusuraProposta]:
    """Open rights on file that this visura (the newest of the unit) no longer lists, or lists with
    another share. The end date is the date of the deed of the new right that replaces them: the
    soggetto's own new right, else the new rights of the same type, else all the new rights, when they
    agree on one date. No date (compact visure, cadastral-only operations): deselected, the user writes it.
    A right started after the visura (entered by hand) is never closed."""
    key_per_soggetto = {s.soggetto_id: s.key for s in soggetti if s.soggetto_id is not None}
    nuovi = [(d, atti[(d.soggetto_key, d.tipo_diritto)]) for d in diritti if d.azione == "crea"]

    def data_valida(data, rel):
        if data is None or data > visura.data or (rel["data_inizio"] and data < rel["data_inizio"]):
            return None
        return data

    candidati = [(rel, "quota_cambiata", d) for rel, d in quote_cambiate]
    for rel, soggetto_id in esistenti:
        if rel.get("provenienza") or (soggetto_id, rel["tipo"]) in visti:
            continue
        s = db.get(SoggettoAnagrafico, soggetto_id)
        nome = _soggetto_display(s) if s else f"soggetto {soggetto_id}"
        if _iniziato_dopo(rel, visura.data):
            avvisi.append(
                f"Diritto {rel['tipo_nome']} di {nome} iniziato il {rel['data_inizio'].strftime('%d/%m/%Y')}, "
                "dopo la visura: non chiuso"
            )
            continue
        key = key_per_soggetto.get(soggetto_id)
        collegato = next((d for d, _ in nuovi if key is not None and d.soggetto_key == key), None)
        candidati.append((rel, "assente", collegato))

    chiusure: List[ChiusuraProposta] = []
    for rel, motivo, collegato in candidati:
        if collegato is not None:
            fonti = [atti[(collegato.soggetto_key, collegato.tipo_diritto)]]
        else:
            fonti = [i for d, i in nuovi if _tipo_relazione(d.tipo_diritto) == rel["tipo"]] or [i for _, i in nuovi]
        date_valide = {data_valida(i.atto_data, rel) for i in fonti}
        data_fine = origine = None
        if len(date_valide) == 1 and None not in date_valide:
            data_fine = date_valide.pop()
            origine = next(i.atto_testo for i in fonti if i.atto_data == data_fine)
        if collegato is not None and data_fine is None:
            collegato.selezionato = False  # closure and new right go together
        s = db.get(SoggettoAnagrafico, rel["soggetto_id"])
        chiusure.append(ChiusuraProposta(
            relazione_id=rel["id"],
            soggetto_id=rel["soggetto_id"],
            nominativo=_soggetto_display(s) if s else f"soggetto {rel['soggetto_id']}",
            tipo=rel["tipo"],
            tipo_nome=rel["tipo_nome"],
            quota_numeratore=rel["quota_numeratore"],
            quota_denominatore=rel["quota_denominatore"],
            data_inizio=rel["data_inizio"],
            motivo=motivo,
            soggetto_key=collegato.soggetto_key if collegato is not None else None,
            tipo_diritto=collegato.tipo_diritto if collegato is not None else None,
            data_fine=data_fine,
            origine_data=origine,
            selezionato=data_fine is not None,
        ))
    if any(c.data_fine is None for c in chiusure):
        avvisi.append("Per alcuni diritti da chiudere la visura non indica l'atto: scrivi tu la data di fine")
    return chiusure


def build_proposal(db: Session, visura: VisuraParsed) -> VisuraProposta:
    avvisi_globali = list(visura.warnings)
    soggetti, soggetti_by_key = _build_soggetti(db, visura, avvisi_globali)
    existing_units = _existing_units(db)
    categorie = {c.codice: c.id for c in db.query(CategoriaCatastale).all()}
    if visura.terreni_count:
        avvisi_globali.append(f"{visura.terreni_count} terreni trovati nella visura: non importati")

    unita: List[UnitaProposta] = []
    for f in visura.fabbricati:
        avvisi: List[str] = []
        comune = _resolve_comune(db, f.codice_catastale_comune, f.comune, f.provincia)
        if comune:
            citta, provincia = comune.nome, comune.provincia_sigla
            cap = re.split(r"[,\-\s]+", comune.cap.strip())[0] if comune.cap else None
        else:
            citta, provincia, cap = f.comune.title(), f.provincia, None
            avvisi.append(f"Comune {f.comune} ({f.codice_catastale_comune}) non trovato nell'anagrafica comuni")

        categoria_id = categorie.get(f.categoria)
        superficie = f.superficie_escluse_aree if f.superficie_escluse_aree is not None else f.superficie_totale
        locali = int(f.vani) if f.vani is not None and f.vani == f.vani.to_integral_value() else None
        block = note_block(f, visura.numero, visura.data)

        existing = existing_units.get(_unit_key(citta, f.foglio, f.particella, f.subalterno))
        if existing is None and comune is None:
            existing = existing_units.get(_unit_key(f.comune, f.foglio, f.particella, f.subalterno))

        nuovi = {
            "categoria_catastale_id": categoria_id,
            "rendita_catastale": _float(f.rendita),
            "superficie_mq": _float(superficie),
            "indirizzo": f.indirizzo,
            "piano": f.piano,
        }
        modifiche: List[CampoModifica] = []
        piu_recente = _data_visura_corrente(db, existing.id) if existing is not None else None
        if piu_recente is not None and piu_recente <= visura.data:
            piu_recente = None
        if existing is not None:
            for campo, nuovo in nuovi.items():
                attuale = getattr(existing, campo)
                if nuovo is not None and attuale != nuovo:
                    modifiche.append(CampoModifica(campo=campo, attuale=attuale, nuovo=nuovo))
            attuale_block = extract_note_block(existing.note)
            if _block_body(attuale_block) != _block_body(block):
                modifiche.append(CampoModifica(campo="note_catastali", attuale=attuale_block, nuovo=block))
            if piu_recente is not None and modifiche:
                # Importing an older visura (e.g. for history) must not revert newer data by default.
                for m in modifiche:
                    m.selezionato = False
                avvisi.append(
                    f"Esiste una visura più recente ({piu_recente.strftime('%d/%m/%Y')}): "
                    "le modifiche sono deselezionate"
                )

        diritti: List[DirittoProposta] = []
        esistenti = _diritti_esistenti(db, existing.id) if existing is not None else []
        storici = _diritti_storici(db, existing.id) if existing is not None and piu_recente is not None else set()
        visti = set()
        atti: Dict[Tuple[str, TipoDiritto], IntestatoParsed] = {}  # rows of the new rights
        quote_cambiate: List[Tuple[dict, DirittoProposta]] = []
        righe = Counter((_intestato_key(i), _tipo_relazione(i.tipo_diritto)) for i in f.intestati)
        for i in _unisci_intestati(f.intestati):
            sp = soggetti_by_key[_intestato_key(i)]
            tipo_rel = _tipo_relazione(i.tipo_diritto)
            visti.add((sp.soggetto_id, tipo_rel))
            n_righe = righe[(_intestato_key(i), tipo_rel)]
            if n_righe > 1:
                avvisi.append(
                    f"{n_righe} righe di {tipo_rel.replace('_', ' ')} per {i.nominativo} "
                    + (f"unite in un'unica quota {_testo_quota(*i.quota)}" if i.quota else
                       "unite senza quota: le quote superano l'intero o non sono tutte indicate, da verificare")
                )
            azione = "crea"
            cambiata = None
            if sp.soggetto_id is not None:
                for d, soggetto_id in esistenti:
                    if soggetto_id == sp.soggetto_id and d["tipo"] == tipo_rel:
                        azione = "invariato"
                        quota_visura = _frazione(*i.quota) if i.quota else None
                        quota_sistema = _frazione(d["quota_numeratore"], d["quota_denominatore"])
                        if quota_visura is not None and quota_sistema != quota_visura:
                            avvisi.append(
                                f"Quota diversa per {i.nominativo}: sistema "
                                f"{_testo_quota(d['quota_numeratore'], d['quota_denominatore'])}, "
                                f"visura {_testo_quota(*i.quota)}"
                            )
                            # The newest visura wins: the old share is closed and the new one created.
                            if piu_recente is None and not _iniziato_dopo(d, visura.data):
                                azione, cambiata = "crea", d
                        break
            if azione == "crea" and piu_recente is not None and (sp.soggetto_id, tipo_rel) in storici:
                azione = "invariato"  # already on file as history
            superato = azione == "crea" and piu_recente is not None
            proposta_diritto = DirittoProposta(
                soggetto_key=sp.key,
                nominativo=i.nominativo,
                tipo_diritto=i.tipo_diritto,
                quota_numeratore=i.quota[0] if i.quota else None,
                quota_denominatore=i.quota[1] if i.quota else None,
                note=i.diritto_testo,
                azione=azione,
                superato=superato,
                selezionato=not superato,
            )
            diritti.append(proposta_diritto)
            if azione == "crea":
                atti[(sp.key, i.tipo_diritto)] = i
            if cambiata is not None:
                quote_cambiate.append((cambiata, proposta_diritto))
        if any(d.superato for d in diritti):
            avvisi.append(
                f"Esiste una visura più recente ({piu_recente.strftime('%d/%m/%Y')}): i diritti che non sono "
                "a sistema sono superati e deselezionati; per registrarli come storico indica la data di fine"
            )
        # The newer rights in force are missing from an older visura by definition: nothing to close.
        chiusure = [] if piu_recente is not None else _proponi_chiusure(
            db, visura, esistenti, visti, diritti, soggetti, atti, quote_cambiate, avvisi,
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
            provincia=provincia,
            cap=cap,
            piano=f.piano,
            superficie_mq=_float(superficie),
            locali=locali,
            rendita_catastale=_float(f.rendita),
            categoria_catastale_id=categoria_id,
            categoria=f.categoria,
            note_catastali=block,
            modifiche=modifiche,
            diritti=diritti,
            chiusure=chiusure,
            data_visura_piu_recente=piu_recente,
            avvisi=avvisi,
        ))

    # Someone who appears only in superseded rights is not created unless the user asks for it; the
    # rights of an ambiguous person are not written by default (no anagrafica to put them on).
    for s in soggetti:
        suoi = [d for u in unita for d in u.diritti if d.soggetto_key == s.key]
        if s.azione == "crea" and suoi and all(d.superato for d in suoi):
            s.selezionato = False
        if s.ambiguo:
            for d in suoi:
                d.selezionato = False

    return VisuraProposta(
        formato=visura.formato,
        numero_visura=visura.numero,
        data_visura=visura.data,
        soggetti=soggetti,
        unita=unita,
        avvisi=avvisi_globali,
    )


# --- apply ------------------------------------------------------------------

UPDATABLE_FIELDS = {"categoria_catastale_id", "rendita_catastale", "superficie_mq", "indirizzo", "piano"}


class VisuraImportError(ValueError):
    """The confirmed proposal cannot be applied; message is shown to the user."""


@dataclass
class ImportResult:
    soggetti_creati: int = 0
    soggetti_aggiornati: int = 0
    unita_create: List[int] = field(default_factory=list)
    unita_aggiornate: List[int] = field(default_factory=list)
    diritti_creati: int = 0
    diritti_chiusi: int = 0
    documenti_allegati: int = 0


STALE_MSG = "La situazione è cambiata dall'anteprima: ricarica la visura"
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
        stato_client = {(d.soggetto_key, d.tipo_diritto): (d.azione, d.superato) for d in c.diritti}
        if stato_client != {(d.soggetto_key, d.tipo_diritto): (d.azione, d.superato) for d in u.diritti}:
            raise VisuraImportError(STALE_MSG)
        u.selezionato = c.selezionato
        if u.azione == "crea":
            for campo, max_len in EDITABLE_MAX_LEN.items():
                value = getattr(c, campo)
                value = value.strip() if isinstance(value, str) else None
                if value and len(value) > max_len:
                    raise VisuraImportError(f"{campo.capitalize()} troppo lungo per l'unità {_label(u)}")
                setattr(u, campo, value or None if campo != "indirizzo" else value or "")
        scelte_modifiche = {m.campo: m.selezionato for m in c.modifiche}
        for m in u.modifiche:
            m.selezionato = scelte_modifiche.get(m.campo, False)
        scelte_diritti = {(d.soggetto_key, d.tipo_diritto): d for d in c.diritti}
        for d in u.diritti:
            scelta = scelte_diritti.get((d.soggetto_key, d.tipo_diritto))
            d.selezionato = scelta.selezionato if scelta is not None else False
            if d.superato and scelta is not None:
                d.data_fine = scelta.data_fine
        _scegli_chiusure(u, c)
    # A superseded right selected as history brings its soggetto, deselected by default (see build_proposal).
    soggetti = {s.key: s for s in server.soggetti}
    for u in server.unita:
        for d in u.diritti:
            if u.selezionato and d.selezionato and d.superato and not soggetti[d.soggetto_key].ambiguo:
                soggetti[d.soggetto_key].selezionato = True
    return server


def _stato_chiusure(u: UnitaProposta) -> set:
    return {(x.relazione_id, x.motivo, x.data_inizio, x.quota_numeratore, x.quota_denominatore,
             x.soggetto_key, x.tipo_diritto) for x in u.chiusure}


def _scegli_chiusure(server: UnitaProposta, client: UnitaProposta) -> None:
    """The relations to close come from the server; the client only selects them and writes the end
    date. A closure tied to a new right of the same soggetto follows that right's selection."""
    if _stato_chiusure(client) != _stato_chiusure(server):
        raise VisuraImportError(STALE_MSG)
    scelte = {x.relazione_id: x for x in client.chiusure}
    diritti = {(d.soggetto_key, d.tipo_diritto): d for d in server.diritti}
    for ch in server.chiusure:
        scelta = scelte[ch.relazione_id]
        ch.data_fine = scelta.data_fine
        collegato = diritti.get((ch.soggetto_key, ch.tipo_diritto)) if ch.soggetto_key else None
        ch.selezionato = collegato.selezionato if collegato is not None else scelta.selezionato


# Reading and confirming an import: anagrafiche, documents, and the data of the beni already on file.
PERMESSI_IMPORT = ("documenti.write", "soggetto.view", "soggetto.create", "soggetto.edit", "immobile.view")


def permessi_necessari(proposta: VisuraProposta) -> set:
    """Permissions of the beni the confirmed proposal writes, as from their own pages: creating a unit,
    or changing one on file (catastal fields, new or closed rights)."""
    permessi = set()
    for u in proposta.unita:
        if not u.selezionato:
            continue
        if u.azione == "crea":
            permessi.add("immobile.create")
        elif (any(m.selezionato for m in u.modifiche) or any(c.selezionato for c in u.chiusure)
              or any(d.selezionato and d.azione == "crea" for d in u.diritti)):
            permessi.add("immobile.edit")
    return permessi


def _label(u: UnitaProposta) -> str:
    return f"foglio {u.foglio} particella {u.particella} sub {u.subalterno or '-'}"


def _validate(db: Session, proposta: VisuraProposta) -> Dict[str, UnitaImmobiliare]:
    """Check everything before writing anything; returns existing units by key."""
    for s in proposta.soggetti:
        if s.azione != "crea" and (s.soggetto_id is None or db.get(SoggettoAnagrafico, s.soggetto_id) is None):
            raise VisuraImportError(f"Anagrafica {s.nominativo} non più presente: ricarica la visura")
    existing: Dict[str, UnitaImmobiliare] = {}
    soggetti = {s.key: s for s in proposta.soggetti}
    for u in proposta.unita:
        if not u.selezionato:
            continue
        for d in u.diritti:
            s = soggetti.get(d.soggetto_key)
            if d.selezionato and d.azione == "crea" and s is not None and s.ambiguo and not s.selezionato:
                raise VisuraImportError(
                    f"{d.nominativo} corrisponde a più anagrafiche esistenti: registra il suo diritto dalla "
                    "scheda dell'immobile scegliendo l'anagrafica giusta, oppure seleziona la creazione di una nuova"
                )
        for d in u.diritti:
            if d.selezionato and d.superato:
                _valida_fine_superato(d, proposta.data_visura, u.data_visura_piu_recente)
        for ch in u.chiusure:
            if ch.selezionato:
                _valida_chiusura(ch, proposta.data_visura)
        if u.azione == "crea":
            missing = [c for c in ("tipo", "indirizzo", "citta") if not (getattr(u, c) or "").strip()]
            if missing:
                raise VisuraImportError(f"{', '.join(missing).capitalize()} mancante per l'unità {_label(u)}")
            continue
        unit = db.get(UnitaImmobiliare, u.unita_id) if u.unita_id else None
        if unit is None or _unit_key("", unit.foglio, unit.particella, unit.subalterno)[1:] != \
                _unit_key("", u.foglio, u.particella, u.subalterno)[1:]:
            raise VisuraImportError(f"Unità {_label(u)} non più corrispondente: ricarica la visura")
        existing[u.key] = unit
    return existing


def _valida_fine_superato(d: DirittoProposta, dal, al) -> None:
    """A superseded right was in force on the date of its visura and over by the newer one."""
    if d.data_fine is None:
        raise VisuraImportError(f"Indica la data di fine del diritto superato di {d.nominativo}")
    if not (dal <= d.data_fine <= al):
        raise VisuraImportError(
            f"La data di fine del diritto superato di {d.nominativo} deve essere "
            f"tra il {dal.strftime('%d/%m/%Y')} e il {al.strftime('%d/%m/%Y')}"
        )
    if d.data_fine >= date.today():
        # A relation ending today still counts as open today (shares, rights in force).
        raise VisuraImportError(f"La data di fine del diritto superato di {d.nominativo} deve precedere oggi")


def _valida_chiusura(ch: ChiusuraProposta, data_visura) -> None:
    diritto = f"il diritto {ch.tipo_nome.lower()} di {ch.nominativo}"
    if ch.data_fine is None:
        raise VisuraImportError(f"Indica la data di fine per {diritto}")
    if ch.data_fine > data_visura:
        raise VisuraImportError(
            f"La data di fine per {diritto} non può essere successiva alla visura del {data_visura.strftime('%d/%m/%Y')}"
        )
    if ch.soggetto_key and ch.data_fine >= date.today():
        # Ending today it would still be open today, next to the new right of the same soggetto.
        raise VisuraImportError(f"La data di fine per {diritto} deve precedere oggi: il nuovo diritto è aperto da oggi")
    if ch.data_inizio and ch.data_fine < ch.data_inizio:
        raise VisuraImportError(
            f"La data di fine per {diritto} non può precedere l'inizio del diritto "
            f"({ch.data_inizio.strftime('%d/%m/%Y')})"
        )


def _create_soggetto(s: SoggettoProposta) -> SoggettoAnagrafico:
    if s.persona_giuridica:
        piva = s.codice_fiscale if s.codice_fiscale and s.codice_fiscale.isdigit() else None
        return SoggettoAnagrafico(
            tipo_soggetto=TipoSoggetto.PERSONA_GIURIDICA,
            ragione_sociale=s.ragione_sociale or s.nominativo,
            codice_fiscale=s.codice_fiscale,
            partita_iva=piva,
        )
    return SoggettoAnagrafico(
        tipo_soggetto=TipoSoggetto.PERSONA_FISICA,
        cognome=s.cognome,
        nome=s.nome,
        codice_fiscale=s.codice_fiscale,
        data_nascita=s.data_nascita,
        luogo_nascita=s.luogo_nascita,
    )


def _visura_esistente(db: Session, unit_id: int, numero: str) -> Optional[Documento]:
    docs = db.query(Documento).filter(
        Documento.entity_type == EntityType.IMMOBILE, Documento.entity_id == unit_id
    ).all()
    return next((d for d in docs if (d.metadata_parsato or {}).get("numero_visura") == numero), None)


def _has_visura(db: Session, unit_id: int, numero: str) -> bool:
    return _visura_esistente(db, unit_id, numero) is not None


def _visura_documento(db, service, unit_id, proposta, pdf_bytes, filename, saved_files, result) -> Documento:
    """The visura document of this unit: the existing one for this visura number, or a new one
    (history rules applied by DocumentoService: an older visura goes straight to history)."""
    esistente = _visura_esistente(db, unit_id, proposta.numero_visura)
    if esistente is not None:
        return esistente
    documento = service.crea(
        entity_type=EntityType.IMMOBILE,
        entity_id=unit_id,
        tipo_codice="VISURA_CATASTALE",
        files=[FileInput(content=pdf_bytes, filename=filename, mime_type="application/pdf")],
        data_riferimento=proposta.data_visura,
        descrizione=(
            f"Visura catastale {proposta.formato.value.lower()} n. {proposta.numero_visura} "
            f"del {proposta.data_visura.strftime('%d/%m/%Y')}"
        ),
        metadata_parsato={
            "numero_visura": proposta.numero_visura,
            "data_visura": proposta.data_visura.isoformat(),
            "formato": proposta.formato.value,
        },
    )
    saved_files.extend(f.file_path for f in documento.files)
    result.documenti_allegati += 1
    return documento


def apply_proposal(
    db: Session,
    proposta: VisuraProposta,
    pdf_bytes: bytes,
    filename: str,
    tenant_schema: str,
    user_id: Optional[int] = None,
) -> ImportResult:
    existing_units = _validate(db, proposta)
    result = ImportResult()
    saved_files: List[str] = []
    try:
        soggetto_ids: Dict[str, int] = {}
        for s in proposta.soggetti:
            if s.azione == "crea":
                if not s.selezionato:
                    continue
                nuovo = _create_soggetto(s)
                db.add(nuovo)
                db.flush()
                soggetto_ids[s.key] = nuovo.id
                result.soggetti_creati += 1
                continue
            soggetto_ids[s.key] = s.soggetto_id
            if s.azione == "aggiorna" and s.selezionato:
                target = db.get(SoggettoAnagrafico, s.soggetto_id)
                changed = False
                for campo in s.campi_da_completare:
                    if campo in SOGGETTO_CAMPI_COMPLETABILI and getattr(target, campo) in (None, ""):
                        setattr(target, campo, getattr(s, campo))
                        changed = True
                result.soggetti_aggiornati += int(changed)

        generator = CodiceGeneratorService(db)
        service = DocumentoService(db, tenant_schema, user_id)

        for u in proposta.unita:
            if not u.selezionato:
                continue
            if u.azione == "crea":
                unit = UnitaImmobiliare(
                    codice=generator.generate_codice(u.provincia, UnitaImmobiliare),
                    codice_auto_generated=True,
                    tipo=u.tipo.strip(),
                    indirizzo=u.indirizzo.strip(),
                    citta=u.citta.strip(),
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
                    note=u.note_catastali,
                )
                db.add(unit)
                db.flush()
                result.unita_create.append(unit.id)
            else:
                unit = existing_units[u.key]
                documento = _visura_documento(db, service, unit.id, proposta, pdf_bytes, filename, saved_files, result)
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
            # Closures first: the core refuses two open relations of the same soggetto and type.
            chiuse = 0
            for ch in u.chiusure:
                if ch.selezionato:
                    RelazioneService(db, tenant_schema, user_id).aggiorna(ch.relazione_id, data_fine=ch.data_fine)
                    chiuse += 1
            result.diritti_chiusi += chiuse
            if chiuse and u.azione != "crea" and unit.id not in result.unita_aggiornate:
                result.unita_aggiornate.append(unit.id)
            esistenti = {(sid, d["tipo"]) for d, sid in _diritti_esistenti(db, unit.id)}

            diritti_aggiunti = 0
            for d in u.diritti:
                soggetto_id = soggetto_ids.get(d.soggetto_key)
                if not d.selezionato or d.azione != "crea" or soggetto_id is None:
                    continue
                tipo_rel = _tipo_relazione(d.tipo_diritto)
                if (soggetto_id, tipo_rel) in esistenti:
                    continue
                quota = (d.quota_numeratore, d.quota_denominatore) if d.quota_numeratore and d.quota_denominatore else None
                crea_relazione_bene(
                    db, tenant_schema, user_id, unit.id, soggetto_id, tipo_rel, quota=quota, note=d.note[:500],
                    data_fine=d.data_fine if d.superato else None,
                )
                esistenti.add((soggetto_id, tipo_rel))
                diritti_aggiunti += 1
            result.diritti_creati += diritti_aggiunti
            if diritti_aggiunti and u.azione != "crea" and unit.id not in result.unita_aggiornate:
                result.unita_aggiornate.append(unit.id)

            if u.azione == "crea":
                _visura_documento(db, service, unit.id, proposta, pdf_bytes, filename, saved_files, result)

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
