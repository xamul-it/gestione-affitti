"""
Schemas for the "import da visura catastale" proposal.

The proposal is built server-side (preview), edited/deselected in the UI and
sent back for apply; ids ("s0", "u0", "t0") are local to one proposal.
"""
from datetime import date
from decimal import Decimal
from typing import Any, List, Literal, Optional

from pydantic import BaseModel

from ..models.tipo_diritto import TipoDiritto
from ..services.visura.models import FormatoVisura

Azione = Literal["crea", "aggiorna", "invariato"]


class SoggettoProposta(BaseModel):
    key: str
    azione: Azione
    soggetto_id: Optional[int] = None
    persona_giuridica: bool
    nominativo: str
    cognome: Optional[str] = None
    nome: Optional[str] = None
    ragione_sociale: Optional[str] = None
    codice_fiscale: Optional[str] = None
    data_nascita: Optional[date] = None
    luogo_nascita: Optional[str] = None
    campi_da_completare: List[str] = []
    ambiguo: bool = False  # no CF and several anagrafiche match: none is used, nothing created by default
    selezionato: bool = True


class CampoModifica(BaseModel):
    campo: str
    attuale: Any = None
    nuovo: Any = None
    selezionato: bool = True


class DirittoProposta(BaseModel):
    soggetto_key: str
    nominativo: str
    tipo_diritto: TipoDiritto
    quota_numeratore: Optional[int] = None
    quota_denominatore: Optional[int] = None
    note: str
    azione: Literal["crea", "invariato"]
    # In an older visura, a right missing from the system was superseded by the newer one:
    # deselected, and created only as history with the end date the user writes.
    superato: bool = False
    data_fine: Optional[date] = None
    selezionato: bool = True


class ChiusuraProposta(BaseModel):
    """An open right on file that the newer visura no longer lists (motivo "assente") or lists with
    another share ("quota_cambiata"): proposed for closing with data_fine. When the same soggetto gets a
    new right in this visura (soggetto_key + tipo_diritto), closure and new right go together."""
    relazione_id: int
    soggetto_id: int
    nominativo: str
    tipo: str
    tipo_nome: str
    quota_numeratore: Optional[int] = None
    quota_denominatore: Optional[int] = None
    data_inizio: Optional[date] = None
    motivo: Literal["assente", "quota_cambiata"]
    soggetto_key: Optional[str] = None
    tipo_diritto: Optional[TipoDiritto] = None
    data_fine: Optional[date] = None
    origine_data: Optional[str] = None  # the deed the proposed date comes from
    selezionato: bool = True


class UnitaProposta(BaseModel):
    key: str
    azione: Azione
    unita_id: Optional[int] = None
    foglio: str
    particella: str
    subalterno: Optional[str] = None
    sezione_urbana: Optional[str] = None
    tipo: Optional[str] = None
    indirizzo: str
    citta: str
    comune_codice: Optional[str] = None
    provincia: Optional[str] = None
    cap: Optional[str] = None
    piano: Optional[str] = None
    superficie_mq: Optional[float] = None
    locali: Optional[int] = None
    rendita_catastale: Optional[float] = None
    categoria_catastale_id: Optional[int] = None
    categoria: str
    note_catastali: str
    # Rurality from a "ruralità accertata" annotation (ABITATIVA/STRUMENTALE, the user can switch it):
    # for a new unit it is written at creation, for one on file through the "ruralita" modifica.
    ruralita: Optional[str] = None
    modifiche: List[CampoModifica] = []
    diritti: List[DirittoProposta] = []
    chiusure: List[ChiusuraProposta] = []
    data_visura_piu_recente: Optional[date] = None
    avvisi: List[str] = []
    selezionato: bool = True


class PorzioneProposta(BaseModel):
    porzione: Optional[str] = None
    qualita: str
    classe: Optional[str] = None
    superficie_mq: float
    reddito_dominicale: Optional[Decimal] = None
    reddito_agrario: Optional[Decimal] = None
    deduzioni: Optional[str] = None


class TerrenoProposta(BaseModel):
    """A land parcel of the visura: created, or updated (partita, portions as a whole) with its rights.
    Parcels with the same intestati share `gruppo`, so the review shows them once."""
    key: str
    azione: Azione
    terreno_id: Optional[int] = None
    comune: str
    comune_codice: Optional[str] = None
    provincia: Optional[str] = None
    cap: Optional[str] = None
    sezione: Optional[str] = None
    foglio: str
    particella: str
    denominatore: Optional[str] = None
    subalterno: Optional[str] = None
    partita: Optional[str] = None
    porzioni: List[PorzioneProposta]
    superficie_mq: float
    reddito_dominicale: Optional[Decimal] = None
    reddito_agrario: Optional[Decimal] = None
    gruppo: int = 0
    modifiche: List[CampoModifica] = []
    diritti: List[DirittoProposta] = []
    chiusure: List[ChiusuraProposta] = []
    data_visura_piu_recente: Optional[date] = None
    avvisi: List[str] = []
    selezionato: bool = True


class CollegamentoProposta(BaseModel):
    """FABBRICATO_SU_PARTICELLA from the "Particelle corrispondenti" of a unit: the parcel is on file
    (terreno_id) or created by this import (terreno_key). Created only with the unit and the parcel."""
    key: str
    unita_key: str
    terreno_id: Optional[int] = None
    terreno_key: Optional[str] = None
    foglio: str
    particella: str
    selezionato: bool = True


class VisuraProposta(BaseModel):
    upload_token: Optional[str] = None
    formato: FormatoVisura
    numero_visura: str
    data_visura: date
    soggetti: List[SoggettoProposta]
    unita: List[UnitaProposta]
    terreni: List[TerrenoProposta] = []
    collegamenti: List[CollegamentoProposta] = []
    tipi_suggeriti: List[str] = []
    avvisi: List[str] = []


class VisuraApplyRequest(BaseModel):
    upload_token: str
    proposta: VisuraProposta


class VisuraImportResult(BaseModel):
    soggetti_creati: int
    soggetti_aggiornati: int
    unita_create: List[int]
    unita_aggiornate: List[int]
    terreni_creati: List[int] = []
    terreni_aggiornati: List[int] = []
    diritti_creati: int
    diritti_chiusi: int = 0
    collegamenti_creati: int = 0
    documenti_allegati: int
