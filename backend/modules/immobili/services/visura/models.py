"""
Parsed representation of an Agenzia delle Entrate catasto visura.

Fabbricati and terreni are kept apart so terreni import can be added later
without reshaping the fabbricati flow (only counted for now).
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import List, Optional, Tuple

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


@dataclass
class VisuraParsed:
    formato: FormatoVisura
    numero: str
    data: date
    soggetto_cf: Optional[str]
    fabbricati: List[FabbricatoParsed]
    terreni_count: int
    warnings: List[str] = field(default_factory=list)
    # Totals declared by the visura, checked by verifica_totali (None = not declared).
    fabbricati_dichiarati: Optional[int] = None
    terreni_dichiarati: Optional[int] = None
    terreni_presenti: bool = False  # a block of terreni, even when its rows are not recognised
    immobili_dichiarati: Optional[int] = None  # fabbricati + terreni
    rendita_dichiarata: Optional[Decimal] = None
    errori: List[str] = field(default_factory=list)  # incomplete reading: blocks the import
