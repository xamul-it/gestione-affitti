"""
Default "tipo" of a unit by catastal category, the same table as the unit form
(frontend UnitaImmobiliareForm CATEGORIA_TIPO_MAP): keep the two aligned.
"""
from typing import List

from sqlalchemy.orm import Session

from ..models import UnitaImmobiliare

TIPO_PER_CATEGORIA = {
    "A/1": "Abitazione signorile", "A/2": "Abitazione civile", "A/3": "Abitazione economica",
    "A/4": "Abitazione popolare", "A/5": "Abitazione ultrapopolare", "A/6": "Abitazione rurale",
    "A/7": "Villino", "A/8": "Villa", "A/9": "Castello", "A/10": "Ufficio", "A/11": "Abitazione tipica",
    "B/1": "Collegio", "B/2": "Casa di cura", "B/3": "Prigione", "B/4": "Ufficio pubblico", "B/5": "Scuola",
    "B/6": "Biblioteca", "B/7": "Cappella", "B/8": "Magazzino sotterraneo",
    "C/1": "Negozio", "C/2": "Magazzino", "C/3": "Laboratorio", "C/4": "Fabbricato sportivo",
    "C/5": "Stabilimento balneare", "C/6": "Garage", "C/7": "Tettoia",
    "D/1": "Opificio", "D/2": "Albergo", "D/3": "Teatro", "D/4": "Casa di cura privata", "D/5": "Banca",
    "D/6": "Fabbricato sportivo", "D/7": "Fabbricato industriale", "D/8": "Fabbricato commerciale",
    "D/9": "Edificio galleggiante", "D/10": "Fabbricato agricolo",
    "E/1": "Stazione", "E/2": "Ponte privato", "E/3": "Costruzione cimiteriale",
    "E/4": "Fabbricato per esercizi sportivi", "E/5": "Fabbricato costituente fortificazione", "E/6": "Faro",
    "E/7": "Fabbricato per culto", "E/8": "Fabbricato cimiteriale", "E/9": "Edificio a destinazione particolare",
    "F/1": "Area urbana", "F/2": "Unità collabente", "F/3": "Unità in corso di costruzione",
    "F/4": "Unità in corso di definizione", "F/5": "Lastrici solari",
}

TIPI_COMUNI = ["Appartamento", "Ufficio", "Negozio", "Magazzino", "Box", "Posto auto", "Cantina", "Laboratorio"]


def tipi_suggeriti(db: Session, extra: List[str] = ()) -> List[str]:
    """Common types, the types already used on file and the given ones, without duplicates (case-insensitive)."""
    in_uso = [t for (t,) in db.query(UnitaImmobiliare.tipo).distinct() if t and t.strip()]
    unici = {}
    for t in [*TIPI_COMUNI, *in_uso, *extra]:
        if t:
            unici.setdefault(t.strip().casefold(), t.strip())
    return sorted(unici.values(), key=str.casefold)
