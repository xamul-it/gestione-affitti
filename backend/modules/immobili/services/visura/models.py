"""
Parsed representation of an Agenzia delle Entrate catasto visura.

Fabbricati and terreni are kept apart: a terreno has no category or rendita
but one or more portions, each with quality, class, surface and incomes.
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import List, Literal, Optional, Tuple

from immobili.models.tipo_diritto import TipoDiritto


class FormatoVisura(str, Enum):
    SINTETICA = "SINTETICA"
    ANALITICA = "ANALITICA"


class VisuraFormatError(ValueError):
    """Unreadable or unsupported document; message is shown to the user."""


@dataclass
class IntestatoParsed:
    nominativo: str
    cognome: Optional[str]
    nome: Optional[str]
    ragione_sociale: Optional[str]
    codice_fiscale: Optional[str]
    persona_giuridica: bool
    data_nascita: Optional[date]
    luogo_nascita: Optional[str]
    diritto_testo: str
    tipo_diritto: TipoDiritto
    quota: Optional[Tuple[int, int]]  # (numerator, denominator) as written
    # The deed the right derives from; no date for cadastral-only operations (see text.leggi_atto).
    atto_data: Optional[date] = None
    atto_testo: Optional[str] = None


@dataclass
class FabbricatoParsed:
    comune: str
    codice_catastale_comune: str
    provincia: Optional[str]
    sezione_urbana: Optional[str]
    foglio: str
    particella: str
    subalterno: Optional[str]
    zona_censuaria: Optional[str]
    micro_zona: Optional[str]
    categoria: str
    classe: Optional[str]
    consistenza: Optional[str]
    vani: Optional[Decimal]
    superficie_totale: Optional[Decimal]
    superficie_escluse_aree: Optional[Decimal]
    rendita: Optional[Decimal]
    indirizzo: Optional[str]
    piano: Optional[str]
    intestati: List[IntestatoParsed] = field(default_factory=list)
    # The cadastral annotations of the unit as written, and the rurality they state (text.classifica_ruralita).
    annotazione_testo: Optional[str] = None
    annotazione_ruralita: Optional[Literal["ACCERTATA", "RICHIESTA", "RESPINTA"]] = None
    # "Particelle corrispondenti al catasto terreni": (comune code, foglio, particella) of the parcels
    # the building stands on; empty in the layouts that do not give them (sintetica).
    particelle_terreni: List[Tuple[str, str, str]] = field(default_factory=list)


@dataclass
class PorzioneParsed:
    porzione: Optional[str]  # None for a parcel that is not divided
    qualita: str
    classe: Optional[str]
    superficie_mq: int
    reddito_dominicale: Optional[Decimal]
    reddito_agrario: Optional[Decimal]
    deduzioni: Optional[str]  # codes without the legend letter, sorted: "AF, AM, CF3"


@dataclass
class TerrenoParsed:
    comune: str
    codice_catastale_comune: str
    provincia: Optional[str]
    sezione: Optional[str]
    foglio: str
    particella: str
    denominatore: Optional[str]
    subalterno: Optional[str]
    partita: Optional[str]
    porzioni: List[PorzioneParsed]
    intestati: List[IntestatoParsed] = field(default_factory=list)

    @property
    def superficie_mq(self) -> int:
        return sum(p.superficie_mq for p in self.porzioni)


@dataclass
class VisuraParsed:
    formato: FormatoVisura
    numero: str
    data: date
    soggetto_cf: Optional[str]
    fabbricati: List[FabbricatoParsed]
    terreni_count: int  # blocks of terreni found, read or not
    warnings: List[str] = field(default_factory=list)
    # Totals declared by the visura, checked by verifica_totali (None = not declared).
    fabbricati_dichiarati: Optional[int] = None
    terreni_dichiarati: Optional[int] = None
    terreni_presenti: bool = False  # a block of terreni, even when its rows are not recognised
    immobili_dichiarati: Optional[int] = None  # fabbricati + terreni
    rendita_dichiarata: Optional[Decimal] = None
    errori: List[str] = field(default_factory=list)  # incomplete reading: blocks the import
    # Terreni read (compact analitica only); all or none: one unreadable parcel leaves the list empty.
    terreni: List[TerrenoParsed] = field(default_factory=list)
    terreni_reddito_dominicale_dichiarato: Optional[Decimal] = None
    terreni_reddito_agrario_dichiarato: Optional[Decimal] = None
    terreni_superficie_dichiarata: Optional[int] = None
