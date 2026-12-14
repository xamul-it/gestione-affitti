"""
contabilita as gestore of the economic obligations of the other modules (spec §1, §2 Regole).

The core forwards each changed key here (`ricevi`); the obligation is read again from its module
(pull model: receiving the same key twice does no harm). Obligation and partita are compared on
their data, not on a version number: equal data → nothing; a free partita (nothing matched, never
edited by hand) is updated; otherwise the amount proposed by the module is kept aside in
`differenza_origine` until someone accepts it. Flush only, never commit.
"""
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Optional

from sqlalchemy.orm import Session

from app.core.platform_services import obbligazioni
from app.core.platform_services.obbligazioni import Obbligazione

from .models import Partita, Voce
from .schemas.partite import BeneIn, PartitaIn
from .services import conti, movimenti, partite
from .services.quote import CENT

NOTA_ANNULLATA = "Annullata dal modulo: verificare"
_ALTRO = {"ENTRATA": "ALTRO_RICAVO", "USCITA": "ALTRO_COSTO"}


def _voce(db: Session, o: Obbligazione) -> str:
    return o.voce if db.get(Voce, o.voce) is not None else _ALTRO[o.direzione]


def _dati(db: Session, o: Obbligazione) -> PartitaIn:
    return PartitaIn(direzione=o.direzione, voce_codice=_voce(db, o), descrizione=o.descrizione[:300],
                     importo=Decimal(o.importo).quantize(CENT), data_scadenza=o.data_scadenza,
                     competenza_dal=o.competenza_dal, competenza_al=o.competenza_al,
                     controparte_soggetto_id=o.controparte_soggetto_id, controparte_testo=o.controparte_testo,
                     beni=[BeneIn(bene_id=b.bene_id, importo=Decimal(b.importo).quantize(CENT)) for b in o.beni])


def _quote_modulo(o: Obbligazione):
    return None if o.titolari is None else [(t.soggetto_id, t.ruolo, Fraction(t.quota)) for t in o.titolari]


def _firma_descrittiva(p) -> tuple:
    return (p.direzione, p.voce_codice, p.descrizione, p.data_scadenza, p.competenza_dal, p.competenza_al,
            p.controparte_soggetto_id, p.controparte_testo)


def _differenze(db: Session, p: Partita, o: Obbligazione) -> tuple:
    """(amount differs, anything else differs) between a partita and the obligation of its module."""
    d = _dati(db, o)
    importo_diverso = Decimal(p.importo) != d.importo
    quote_o = _quote_modulo(o)
    quote_p = None if quote_o is None else sorted((q.soggetto_id, q.ruolo, Fraction(q.numeratore, q.denominatore))
                                                  for q in p.quote)
    beni_p = sorted((b.bene_id, Decimal(b.importo)) for b in p.beni)
    beni_o = sorted((b.bene_id, b.importo) for b in d.beni)
    beni_diversi = ([b for b, _ in beni_p] != [b for b, _ in beni_o]
                    or (not importo_diverso and beni_p != beni_o))
    altro = (_firma_descrittiva(p) != _firma_descrittiva(d) or beni_diversi
             or (quote_o is not None and quote_p != sorted(quote_o)) or p.scadenza_propria != o.scadenza_propria)
    return importo_diverso, altro


def _applica_tutto(db: Session, p: Partita, o: Obbligazione, user_id: Optional[int]) -> None:
    d = _dati(db, o)
    p.annullata = False
    p.link_origine, p.scadenza_propria = o.link, o.scadenza_propria
    p.differenza_origine, p.dati_origine_diversi = None, False
    partite._applica(db, p, d)
    partite.imposta_quote(db, p, _quote_modulo(o))
    partite.ricalcola_stato(db, p, user_id)


def _segnala(db: Session, p: Partita, o: Obbligazione, importo_diverso: bool, altro: bool) -> bool:
    """A partita paid in part or edited by hand is never overwritten (spec §2): what the module
    proposes is kept aside until someone accepts it. True when something changed."""
    prima = (p.differenza_origine, p.dati_origine_diversi, p.link_origine)
    p.differenza_origine = Decimal(o.importo).quantize(CENT) if importo_diverso else None
    p.dati_origine_diversi = altro
    p.link_origine = o.link
    db.flush()
    return prima != (p.differenza_origine, p.dati_origine_diversi, p.link_origine)


def _annulla_da_modulo(db: Session, p: Partita, user_id: Optional[int]) -> str:
    if p.annullata:
        return "nessuna"
    if not partite.ha_abbinamenti(db, p):
        partite.annulla_partita(db, p, user_id, "Annullata dal modulo", dal_modulo=True)
        return "aggiornata"
    if NOTA_ANNULLATA in (p.note or ""):
        return "nessuna"
    p.note = f"{p.note}\n{NOTA_ANNULLATA}" if p.note else NOTA_ANNULLATA
    db.flush()
    return "aggiornata"


def _ricevi(db: Session, tenant_schema: Optional[str], chiave: str, user_id: Optional[int]) -> str:
    o = obbligazioni.leggi(db, tenant_schema, chiave)
    if o is None:
        return "nessuna"
    p = db.query(Partita).filter(Partita.chiave_origine == chiave).one_or_none()
    if p is None:
        if o.annullata:
            return "nessuna"
        partite.crea_partita(db, _dati(db, o), user_id, origine="MODULO", chiave_origine=chiave, link_origine=o.link,
                             quote_modulo=_quote_modulo(o), scadenza_propria=o.scadenza_propria)
        return "creata"
    if o.annullata:
        return _annulla_da_modulo(db, p, user_id)
    if p.annullata and p.modificata_a_mano:
        return "nessuna"  # annulled by hand: the module no longer updates it
    importo_diverso, altro = _differenze(db, p, o)
    libera = not partite.ha_abbinamenti(db, p) and not p.modificata_a_mano
    if libera:
        if not importo_diverso and not altro and not p.annullata and p.link_origine == o.link:
            return "nessuna"
        _applica_tutto(db, p, o, user_id)
        return "aggiornata"
    return "aggiornata" if _segnala(db, p, o, importo_diverso, altro) else "nessuna"


def ricevi(db: Session, tenant_schema: Optional[str], chiave: str) -> None:
    """Gestore hook of the core contract: an obligation of a module was created, changed or cancelled."""
    _ricevi(db, tenant_schema, chiave, None)


def accetta_differenza(db: Session, tenant_schema: Optional[str], partita: Partita,
                       user_id: Optional[int]) -> Partita:
    """Takes the module's current data for a partita kept apart (paid in part or edited by hand).
    Shares edited by hand stay; 409 when the new amount is below what is already matched."""
    if partita.differenza_origine is None and not partita.dati_origine_diversi:
        return partita
    o = obbligazioni.leggi(db, tenant_schema, partita.chiave_origine) if partita.chiave_origine else None
    if o is None or o.annullata:
        raise partite.ErrorePartita("Il modulo di origine non propone più questa partita", 409)
    if Decimal(o.importo) < partite.pagato(db, partita):
        raise partite.ErrorePartita("Il nuovo importo è minore di quanto già incassato o pagato", 409)
    d = _dati(db, o)
    partita.link_origine, partita.scadenza_propria = o.link, o.scadenza_propria
    partita.differenza_origine, partita.dati_origine_diversi = None, False
    partite._applica(db, partita, d)
    partite.imposta_quote(db, partita, None if any(q.manuale for q in partita.quote) else _quote_modulo(o))
    partite.ricalcola_stato(db, partita, user_id)
    return partita


def _importa_pagamento(db: Session, tenant_schema, o: Obbligazione, report: dict, user_id) -> None:
    p = db.query(Partita).filter(Partita.chiave_origine == o.chiave).one_or_none()
    if p is None or p.annullata:
        return
    pagato = partite.pagato(db, p)
    if o.pagato_importo and o.pagato_importo > 0 and pagato == 0:
        importo = Decimal(o.pagato_importo).quantize(CENT)
        movimenti.registra(db, conti.conto_tecnico(db).id, o.pagato_il or o.data_scadenza or date.today(), importo,
                           "Pagamento segnato nel modulo prima della contabilità",
                           [(p.id, min(importo, partite.residuo(db, p)))], user_id)
        report["pagamenti_importati"] += 1
    elif o.pagato_importo and pagato and Decimal(o.pagato_importo).quantize(CENT) != pagato:
        report["conflitti"].append(o.chiave)
    elif p.stato == "PAGATA" and not o.pagato_importo:
        # contabilita prevails (spec, choice 9): the module learns again what is paid.
        obbligazioni.esito(db, tenant_schema, obbligazioni.Esito(o.chiave, p.stato, pagato,
                                                                 partite._ultimo_pagamento(db, p)))


def riallinea(db: Session, tenant_schema: Optional[str], user_id: Optional[int]) -> dict:
    """Creates or updates the partite of every obligation of the enabled modules and turns the simple
    payments recorded by the modules into movements on the technical account. Idempotent."""
    report = {"create": 0, "aggiornate": 0, "pagamenti_importati": 0, "conflitti": []}
    for modulo in obbligazioni.moduli_con_obbligazioni(db, tenant_schema):
        elenco = obbligazioni.elenca(db, tenant_schema, modulo)
        for o in elenco:
            esito = _ricevi(db, tenant_schema, o.chiave, user_id)
            if esito == "creata":
                report["create"] += 1
            elif esito == "aggiornata":
                report["aggiornate"] += 1
        for o in elenco:
            if not o.annullata:
                _importa_pagamento(db, tenant_schema, o, report, user_id)
        # Partite whose obligation is gone (deleted while contabilita was off): annulled, or flagged.
        presenti = {o.chiave for o in elenco}
        orfane = (db.query(Partita).filter(Partita.origine == "MODULO", Partita.annullata.is_(False),
                                           Partita.chiave_origine.startswith(f"{modulo}:", autoescape=True)).all())
        for p in orfane:
            if p.chiave_origine not in presenti and _annulla_da_modulo(db, p, user_id) == "aggiornata":
                report["aggiornate"] += 1
    return report
