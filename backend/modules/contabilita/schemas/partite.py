from datetime import date
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field


class BeneIn(BaseModel):
    bene_id: int
    importo: Optional[Decimal] = None  # one bene without amount → the whole amount


class QuotaIn(BaseModel):
    soggetto_id: int
    ruolo: str = Field(..., min_length=1, max_length=50)
    quota: str  # "a/b"


class PartitaIn(BaseModel):
    direzione: str = Field(..., pattern="^(ENTRATA|USCITA)$")
    voce_codice: str
    descrizione: str = Field(..., min_length=1, max_length=300)
    importo: Decimal = Field(..., ge=0)
    data_scadenza: Optional[date] = None
    competenza_dal: Optional[date] = None
    competenza_al: Optional[date] = None
    controparte_soggetto_id: Optional[int] = None
    controparte_testo: Optional[str] = Field(None, max_length=200)
    beni: List[BeneIn] = []
    quote: Optional[List[QuotaIn]] = None  # given → manual shares, must sum to 1
    note: Optional[str] = None
    documento_id: Optional[int] = None
