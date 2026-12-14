from datetime import date
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field


class IntestatarioIn(BaseModel):
    soggetto_id: int
    quota: Optional[str] = None  # "1/2"; all None → equal shares


class ContoIn(BaseModel):
    nome: str = Field(..., min_length=1, max_length=150)
    tipo: str = Field("BANCA", pattern="^(BANCA|CASSA|CARTA|ALTRO)$")
    iban: Optional[str] = None
    banca: Optional[str] = Field(None, max_length=150)
    saldo_iniziale: Decimal = Decimal("0")
    data_saldo_iniziale: Optional[date] = None
    attivo: bool = True
    note: Optional[str] = None
    intestatari: List[IntestatarioIn] = []
