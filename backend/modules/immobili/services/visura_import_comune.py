"""
Parts of the visura import shared by units and land parcels: anagrafiche,
the key of a bene, rights (proposal, choices, checks, writing) and the
visura document attached to each bene.

A bene proposal (UnitaProposta, TerrenoProposta) has key, azione,
selezionato, diritti, chiusure and data_visura_piu_recente: the functions
below work on either.
"""
import dataclasses
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from math import lcm
from typing import Dict, Iterable, List, Optional, Tuple

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from anagrafica_italiana.models import ComuneItalia, SoggettoAnagrafico, TipoSoggetto
from app.core.platform.models import Documento, EntityType, TipoDocumento
from app.core.platform_services.documento_service import FileInput
from app.core.platform_services.relazione_service import RelazioneService, e_corrente

from ..models import Bene
from ..models.tipo_diritto import TipoDiritto
from ..schemas.visura_import import ChiusuraProposta, DirittoProposta, SoggettoProposta, VisuraProposta
from .relazioni_bene import MAPPA_TIPO_DIRITTO, crea_relazione_bene, diritti_reali_dei_beni
from .visura.models import IntestatoParsed, VisuraParsed
from .visura.text import strip_zeros

SOGGETTO_CAMPI_COMPLETABILI = ("cognome", "nome", "data_nascita", "luogo_nascita")
STALE_MSG = "La situazione è cambiata dall'anteprima: ricarica la visura"
QUOTA_MAX = 2**31 - 1


class VisuraImportError(ValueError):
    """The confirmed proposal cannot be applied; message is shown to the user."""


@dataclass
class ImportResult:
    soggetti_creati: int = 0
    soggetti_aggiornati: int = 0
    unita_create: List[int] = field(default_factory=list)
    unita_aggiornate: List[int] = field(default_factory=list)
    terreni_creati: List[int] = field(default_factory=list)
    terreni_aggiornati: List[int] = field(default_factory=list)
    diritti_creati: int = 0
    diritti_chiusi: int = 0
    collegamenti_creati: int = 0
    documenti_allegati: int = 0


def normalize_nome(value: Optional[str]) -> str:
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[^a-zA-Z0-9 ]", " ", value)
    return re.sub(r"\s+", " ", value).strip().lower()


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


# --- key of a bene ------------------------------------------------------------

def chiave_bene(tipo_bene: str, foglio, particella, denominatore, subalterno) -> Tuple:
    """Cadastral identification without the comune (checked apart), leading zeros ignored. A unit and a
    land parcel with the same identification are two beni (the D/10 and its parcel)."""
    return (tipo_bene, strip_zeros(foglio), strip_zeros(particella), strip_zeros(denominatore),
            strip_zeros(subalterno))


def _stesso_comune(bene: Bene, codice: Optional[str], nomi: set) -> bool:
    if codice and bene.comune_codice:
        return bene.comune_codice.upper() == codice.upper()
    return normalize_nome(bene.comune) in nomi


def _stessa_sezione(a: Optional[str], b: Optional[str]) -> bool:
    """Compared only when both have one: the import did not write it on older units."""
    if a and b:
        return (strip_zeros(a) or "").upper() == (strip_zeros(b) or "").upper()
    return True


class IndiceBeni:
    """Beni on file by cadastral key, loaded once for the whole visura."""

    def __init__(self, beni: Iterable[Bene]):
        self._per_chiave: Dict[Tuple, List[Bene]] = defaultdict(list)
        for b in beni:
            if b.foglio and b.particella:
                self._per_chiave[chiave_bene(b.tipo_bene, b.foglio, b.particella, b.denominatore,
                                             b.subalterno)].append(b)

    def trova(self, tipo_bene: str, codice_comune: Optional[str], nomi_comune: Iterable[Optional[str]],
              sezione, foglio, particella, denominatore, subalterno) -> List[Bene]:
        nomi = {normalize_nome(n) for n in nomi_comune if n}
        return [
            b for b in self._per_chiave.get(chiave_bene(tipo_bene, foglio, particella, denominatore, subalterno), [])
            if _stesso_comune(b, codice_comune, nomi) and _stessa_sezione(b.sezione, sezione)
        ]


# --- anagrafiche --------------------------------------------------------------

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


def build_soggetti(db: Session, visura: VisuraParsed, avvisi: List[str]
                   ) -> Tuple[List[SoggettoProposta], Dict[str, SoggettoProposta]]:
    """One proposal per intestato of the visura, fabbricati first, then terreni."""
    proposte: List[SoggettoProposta] = []
    by_key: Dict[str, SoggettoProposta] = {}
    for bene in [*visura.fabbricati, *visura.terreni]:
        for i in bene.intestati:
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


def create_soggetto(s: SoggettoProposta) -> SoggettoAnagrafico:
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


def scrivi_soggetti(db: Session, proposta: VisuraProposta, result: ImportResult) -> Dict[str, int]:
    soggetto_ids: Dict[str, int] = {}
    for s in proposta.soggetti:
        if s.azione == "crea":
            if not s.selezionato:
                continue
            nuovo = create_soggetto(s)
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
    return soggetto_ids


# --- state of the beni on file -------------------------------------------------

@dataclass
class StatoBeni:
    """Rights and current visura of the beni matched by a visura, each read with one query."""
    aperti: Dict[int, List[Tuple[dict, int]]]  # open own diritti_reali: (relation, soggetto_id)
    storici: Dict[int, set]  # (soggetto_id, tipo) of rights already closed
    visure: Dict[int, date]  # data_riferimento of the visura in force


def stato_beni(db: Session, bene_ids: Iterable[int]) -> StatoBeni:
    ids = sorted(set(bene_ids))
    diritti = diritti_reali_dei_beni(db, ids)
    oggi = date.today()
    visure = dict(
        db.query(Documento.entity_id, func.max(Documento.data_riferimento))
        .join(TipoDocumento, TipoDocumento.id == Documento.tipo_documento_id)
        .filter(
            Documento.entity_type == EntityType.IMMOBILE,
            Documento.entity_id.in_(ids),
            TipoDocumento.codice == "VISURA_CATASTALE",
            Documento.stato == "CORRENTE",
        )
        .group_by(Documento.entity_id)
        .all()
    ) if ids else {}
    return StatoBeni(
        aperti={i: [(r, r["soggetto_id"]) for r in righe if e_corrente(r["data_fine"])] for i, righe in diritti.items()},
        storici={i: {(r["soggetto_id"], r["tipo"]) for r in righe if r["data_fine"] is not None and r["data_fine"] < oggi}
                 for i, righe in diritti.items()},
        visure={i: d for i, d in visure.items() if d is not None},
    )


def piu_recente_di(stato: StatoBeni, bene_id: Optional[int], visura: VisuraParsed) -> Optional[date]:
    """Date of a newer visura already in force on the bene, else None."""
    d = stato.visure.get(bene_id) if bene_id is not None else None
    return d if d is not None and d > visura.data else None


# --- rights -------------------------------------------------------------------

def _tipo_relazione(tipo_diritto) -> str:
    return MAPPA_TIPO_DIRITTO[tipo_diritto.name]


def _frazione(numeratore: Optional[int], denominatore: Optional[int]) -> Optional[Fraction]:
    return Fraction(numeratore, denominatore) if numeratore and denominatore else None


def _testo_quota(numeratore: Optional[int], denominatore: Optional[int]) -> str:
    return f"{numeratore}/{denominatore}" if numeratore is not None and denominatore else "-"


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


def _iniziato_dopo(rel: dict, data_visura) -> bool:
    return rel["data_inizio"] is not None and rel["data_inizio"] > data_visura


def _proponi_chiusure(db: Session, visura: VisuraParsed, esistenti, visti, diritti: List[DirittoProposta],
                      soggetti: List[SoggettoProposta], atti, quote_cambiate, avvisi: List[str]
                      ) -> List[ChiusuraProposta]:
    """Open rights on file that this visura (the newest of the bene) no longer lists, or lists with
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
        nome = rel.get("soggetto_nome") or f"soggetto {soggetto_id}"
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
        chiusure.append(ChiusuraProposta(
            relazione_id=rel["id"],
            soggetto_id=rel["soggetto_id"],
            nominativo=rel.get("soggetto_nome") or f"soggetto {rel['soggetto_id']}",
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


def proponi_diritti(db: Session, visura: VisuraParsed, intestati: List[IntestatoParsed], bene_id: Optional[int],
                    stato: StatoBeni, piu_recente: Optional[date], soggetti: List[SoggettoProposta],
                    soggetti_by_key: Dict[str, SoggettoProposta], avvisi: List[str]
                    ) -> Tuple[List[DirittoProposta], List[ChiusuraProposta]]:
    """Rights of one bene of the visura against those on file, and the closures they imply."""
    diritti: List[DirittoProposta] = []
    esistenti = stato.aperti.get(bene_id, []) if bene_id is not None else []
    storici = stato.storici.get(bene_id, set()) if bene_id is not None and piu_recente is not None else set()
    visti = set()
    atti: Dict[Tuple[str, TipoDiritto], IntestatoParsed] = {}  # rows of the new rights
    quote_cambiate: List[Tuple[dict, DirittoProposta]] = []
    righe = Counter((_intestato_key(i), _tipo_relazione(i.tipo_diritto)) for i in intestati)
    for i in _unisci_intestati(intestati):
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
    return diritti, chiusure


def deseleziona_soggetti_superati(soggetti: List[SoggettoProposta], beni) -> None:
    """Someone who appears only in superseded rights is not created unless the user asks for it; the
    rights of an ambiguous person are not written by default (no anagrafica to put them on)."""
    for s in soggetti:
        suoi = [d for b in beni for d in b.diritti if d.soggetto_key == s.key]
        if s.azione == "crea" and suoi and all(d.superato for d in suoi):
            s.selezionato = False
        if s.ambiguo:
            for d in suoi:
                d.selezionato = False


# --- client choices --------------------------------------------------------------

def scegli_bene(server, client) -> None:
    """Selections of the client on one bene; its rights must be those the server derived again."""
    stato_client = {(d.soggetto_key, d.tipo_diritto): (d.azione, d.superato) for d in client.diritti}
    if stato_client != {(d.soggetto_key, d.tipo_diritto): (d.azione, d.superato) for d in server.diritti}:
        raise VisuraImportError(STALE_MSG)
    server.selezionato = client.selezionato
    scelte_modifiche = {m.campo: m.selezionato for m in client.modifiche}
    for m in server.modifiche:
        m.selezionato = scelte_modifiche.get(m.campo, False)
    scelte_diritti = {(d.soggetto_key, d.tipo_diritto): d for d in client.diritti}
    for d in server.diritti:
        scelta = scelte_diritti.get((d.soggetto_key, d.tipo_diritto))
        d.selezionato = scelta.selezionato if scelta is not None else False
        if d.superato and scelta is not None:
            d.data_fine = scelta.data_fine
    _scegli_chiusure(server, client)


def _stato_chiusure(b) -> set:
    return {(x.relazione_id, x.motivo, x.data_inizio, x.quota_numeratore, x.quota_denominatore,
             x.soggetto_key, x.tipo_diritto) for x in b.chiusure}


def _scegli_chiusure(server, client) -> None:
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


def seleziona_soggetti_dei_superati(proposta: VisuraProposta, beni) -> None:
    """A superseded right selected as history brings its soggetto, deselected by default."""
    soggetti = {s.key: s for s in proposta.soggetti}
    for b in beni:
        for d in b.diritti:
            if b.selezionato and d.selezionato and d.superato and not soggetti[d.soggetto_key].ambiguo:
                soggetti[d.soggetto_key].selezionato = True


def scrive_il_bene(b) -> bool:
    """A bene on file changes: catastal fields, new or closed rights."""
    return (any(m.selezionato for m in b.modifiche) or any(c.selezionato for c in b.chiusure)
            or any(d.selezionato and d.azione == "crea" for d in b.diritti))


# --- checks before writing -------------------------------------------------------

def valida_diritti(b, soggetti: Dict[str, SoggettoProposta], data_visura) -> None:
    for d in b.diritti:
        s = soggetti.get(d.soggetto_key)
        if d.selezionato and d.azione == "crea" and s is not None and s.ambiguo and not s.selezionato:
            raise VisuraImportError(
                f"{d.nominativo} corrisponde a più anagrafiche esistenti: registra il suo diritto dalla "
                "scheda del bene scegliendo l'anagrafica giusta, oppure seleziona la creazione di una nuova"
            )
    for d in b.diritti:
        if d.selezionato and d.superato:
            _valida_fine_superato(d, data_visura, b.data_visura_piu_recente)
    for ch in b.chiusure:
        if ch.selezionato:
            _valida_chiusura(ch, data_visura)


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


# --- writing -----------------------------------------------------------------------

def scrivi_diritti(db: Session, tenant_schema: str, user_id: Optional[int], bene_id: int, b,
                   soggetto_ids: Dict[str, int], result: ImportResult) -> bool:
    """Closures first (the core refuses two open relations of the same soggetto and type), then the new
    rights. True when something was written."""
    chiuse = 0
    for ch in b.chiusure:
        if ch.selezionato:
            RelazioneService(db, tenant_schema, user_id).aggiorna(ch.relazione_id, data_fine=ch.data_fine)
            chiuse += 1
    result.diritti_chiusi += chiuse
    esistenti = {(sid, d["tipo"]) for d, sid in stato_beni(db, [bene_id]).aperti[bene_id]}
    aggiunti = 0
    for d in b.diritti:
        soggetto_id = soggetto_ids.get(d.soggetto_key)
        if not d.selezionato or d.azione != "crea" or soggetto_id is None:
            continue
        tipo_rel = _tipo_relazione(d.tipo_diritto)
        if (soggetto_id, tipo_rel) in esistenti:
            continue
        quota = (d.quota_numeratore, d.quota_denominatore) if d.quota_numeratore and d.quota_denominatore else None
        crea_relazione_bene(
            db, tenant_schema, user_id, bene_id, soggetto_id, tipo_rel, quota=quota, note=d.note[:500],
            data_fine=d.data_fine if d.superato else None,
        )
        esistenti.add((soggetto_id, tipo_rel))
        aggiunti += 1
    result.diritti_creati += aggiunti
    return bool(chiuse or aggiunti)


def _visura_esistente(db: Session, bene_id: int, numero: str) -> Optional[Documento]:
    docs = db.query(Documento).filter(
        Documento.entity_type == EntityType.IMMOBILE, Documento.entity_id == bene_id
    ).all()
    return next((d for d in docs if (d.metadata_parsato or {}).get("numero_visura") == numero), None)


def visura_documento(db, service, bene_id, proposta, pdf_bytes, filename, saved_files, result) -> Documento:
    """The visura document of this bene: the existing one for this visura number, or a new one
    (history rules applied by DocumentoService: an older visura goes straight to history)."""
    esistente = _visura_esistente(db, bene_id, proposta.numero_visura)
    if esistente is not None:
        return esistente
    documento = service.crea(
        entity_type=EntityType.IMMOBILE,
        entity_id=bene_id,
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
