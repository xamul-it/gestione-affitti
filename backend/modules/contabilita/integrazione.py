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


def _firma_importi(beni, importo, quote) -> tuple:
    return (Decimal(importo).quantize(CENT), tuple(sorted((b, Decimal(i).quantize(CENT)) for b, i in beni)),
            None if quote is None else tuple(sorted(quote)))


def _uguale(db: Session, p: Partita, o: Obbligazione) -> bool:
    d = _dati(db, o)
    quote_o = _quote_modulo(o)
    quote_p = None if quote_o is None else [(q.soggetto_id, q.ruolo, Fraction(q.numeratore, q.denominatore))
                                            for q in p.quote]
    return (_firma_descrittiva(p) == _firma_descrittiva(d)
            and _firma_importi([(b.bene_id, b.importo) for b in p.beni], p.importo, quote_p)
            == _firma_importi([(b.bene_id, b.importo) for b in d.beni], d.importo, quote_o)
            and p.link_origine == o.link and p.scadenza_propria == o.scadenza_propria
            and not p.annullata and p.differenza_origine is None)


def _applica_tutto(db: Session, p: Partita, o: Obbligazione, user_id: Optional[int]) -> None:
    d = _dati(db, o)
    p.annullata = False
    p.link_origine, p.scadenza_propria, p.differenza_origine = o.link, o.scadenza_propria, None
    partite._applica(db, p, d)
    partite.imposta_quote(db, p, _quote_modulo(o))
    partite.ricalcola_stato(db, p, user_id)


def _applica_descrittivi(db: Session, p: Partita, o: Obbligazione, user_id: Optional[int]) -> None:
    d = _dati(db, o)
    for campo in ("direzione", "voce_codice", "descrizione", "data_scadenza", "competenza_dal", "competenza_al",
                  "controparte_soggetto_id", "controparte_testo"):
        setattr(p, campo, getattr(d, campo))
    p.link_origine = o.link
    p.differenza_origine = None if d.importo == Decimal(p.importo) else d.importo
    db.flush()
    partite.aggiorna_scadenza(db, p, user_id)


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
    libera = not partite.ha_abbinamenti(db, p) and not p.modificata_a_mano
    if o.annullata:
        if p.annullata:
            return "nessuna"
        if libera or not partite.ha_abbinamenti(db, p):
            partite.annulla_partita(db, p, user_id, "Annullata dal modulo")
            return "aggiornata"
        if NOTA_ANNULLATA in (p.note or ""):
            return "nessuna"
        p.note = f"{p.note}\n{NOTA_ANNULLATA}" if p.note else NOTA_ANNULLATA
        db.flush()
        return "aggiornata"
    if _uguale(db, p, o):
        return "nessuna"
    if libera:
        _applica_tutto(db, p, o, user_id)
        return "aggiornata"
    prima = (_firma_descrittiva(p), p.link_origine, p.differenza_origine)
    _applica_descrittivi(db, p, o, user_id)
    return "nessuna" if prima == (_firma_descrittiva(p), p.link_origine, p.differenza_origine) else "aggiornata"


def ricevi(db: Session, tenant_schema: Optional[str], chiave: str) -> None:
    """Gestore hook of the core contract: an obligation of a module was created, changed or cancelled."""
    _ricevi(db, tenant_schema, chiave, None)


def accetta_differenza(db: Session, tenant_schema: Optional[str], partita: Partita,
                       user_id: Optional[int]) -> Partita:
    """Takes the module's current data for a partita kept apart (paid in part or edited by hand).
    Shares edited by hand stay; 409 when the new amount is below what is already matched."""
    if partita.differenza_origine is None:
        return partita
    o = obbligazioni.leggi(db, tenant_schema, partita.chiave_origine) if partita.chiave_origine else None
    if o is None or o.annullata:
        raise partite.ErrorePartita("Il modulo di origine non propone più questa partita", 409)
    if Decimal(o.importo) < partite.pagato(db, partita):
        raise partite.ErrorePartita("Il nuovo importo è minore di quanto già incassato o pagato", 409)
    d = _dati(db, o)
    partita.link_origine, partita.differenza_origine = o.link, None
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
                           f"Pagamento registrato nel modulo: {p.descrizione}"[:300],
                           [(p.id, min(importo, partite.residuo(db, p)))], user_id)
        report["pagamenti_importati"] += 1
    elif o.pagato_importo and pagato and Decimal(o.pagato_importo).quantize(CENT) != pagato:
        report["conflitti"].append(o.chiave)
    elif pagato and not o.pagato_importo:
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
    return report
