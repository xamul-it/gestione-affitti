"""Helpers of the contabilita tests: soggetti, beni and users created through the owner modules' models."""
import uuid
from types import SimpleNamespace

ADMIN = SimpleNamespace(id=1, is_superuser=True, get_permissions=lambda: {"*"})


def utente(*permessi):
    return SimpleNamespace(id=2, is_superuser=False, get_permissions=lambda: set(permessi))


def soggetto(db, nome="Mario", cognome="Rossi"):
    from anagrafica_italiana.models import SoggettoAnagrafico
    s = SoggettoAnagrafico(tipo_soggetto="PERSONA_FISICA", nome=nome, cognome=cognome,
                           codice_fiscale=uuid.uuid4().hex[:16].upper(), attivo=True)
    db.add(s)
    db.flush()
    return s


def unita(db, codice=None):
    from immobili.models import UnitaImmobiliare
    u = UnitaImmobiliare(codice=codice or f"CONT-T-{uuid.uuid4().hex[:8]}", tipo="Appartamento",
                         indirizzo="Via Test 1", citta="Bologna")
    db.add(u)
    db.flush()
    return u


def terreno(db):
    from immobili.models import Terreno, TerrenoPorzione
    t = Terreno(codice=f"CONT-TT-{uuid.uuid4().hex[:8]}", comune="Forlì", provincia="FC", foglio="1",
                particella=uuid.uuid4().hex[:6], porzioni=[TerrenoPorzione(qualita="SEMINATIVO", superficie_mq=10)])
    db.add(t)
    db.flush()
    return t
