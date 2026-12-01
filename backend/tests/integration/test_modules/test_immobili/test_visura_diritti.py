"""
Rights imported from visure of different dates (plan 2026-12-01, 4c-1).

Visure are built in code with invented people, so no real cadastral data is
needed; the flow is the real one (build_proposal -> merge_client_choices ->
apply_proposal) on PostgreSQL, rolled back at the end.
"""
import copy
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from anagrafica_italiana.models import SoggettoAnagrafico, TipoSoggetto
from app.core.platform_services.document_type_sync import sync_document_types
from immobili.__manifest__ import manifest as immobili_manifest
from immobili.services.relazioni_bene import relazioni_del_bene
from immobili.services.visura.models import FabbricatoParsed, FormatoVisura, VisuraParsed
from immobili.services.visura.text import build_intestato
from immobili.services.visura_import_service import (
    VisuraImportError,
    apply_proposal,
    build_proposal,
    merge_client_choices,
)

TENANT = "tenant_qa_test"
PDF = b"%PDF-1.4 prova"

ROSSI = ("ROSSI Mario", "RSSMRA50A01H501U")
BIANCHI = ("BIANCHI Anna", "BNCNNA60A41H501X")
NERI = ("NERI Paolo", "NREPLA80A01H501Z")


@pytest.fixture(autouse=True)
def override_get_db():
    yield


@pytest.fixture
def pg_session(tmp_path, monkeypatch):
    from app.core.database import engine
    from app.core.file_storage import file_storage
    monkeypatch.setattr(file_storage, "base_path", tmp_path)
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        session.execute(text(f"SET LOCAL search_path TO {TENANT}, public"))
        sync_document_types(session, {"immobili": immobili_manifest})
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


def _intestato(persona, diritto, nascita=None):
    nominativo, cf = persona
    return build_intestato(nominativo, cf, nascita, "ROMA (RM)" if nascita else None, diritto)


def _visura(numero, data_visura, intestati):
    fabbricato = FabbricatoParsed(
        comune="ZZPROVA", codice_catastale_comune="Z999", provincia=None, sezione_urbana=None,
        foglio="7", particella="77", subalterno="3", zona_censuaria=None, micro_zona=None,
        categoria="A/2", classe="1", consistenza="5 vani", vani=Decimal("5"), superficie_totale=None,
        superficie_escluse_aree=None, rendita=Decimal("500.00"), indirizzo="VIA PROVA n. 1", piano="1",
        intestati=intestati,
    )
    return VisuraParsed(
        formato=FormatoVisura.ANALITICA, numero=numero, data=data_visura, soggetto_cf=None,
        fabbricati=[fabbricato], terreni_count=0,
    )


VECCHIA = lambda: _visura("T000001/2017", date(2017, 5, 10), [  # noqa: E731
    _intestato(ROSSI, "Usufrutto per 1/1"),
    _intestato(BIANCHI, "Nuda proprieta' per 1/1"),
])
NUOVA = lambda: _visura("T000002/2025", date(2025, 3, 1), [  # noqa: E731
    _intestato(NERI, "Usufrutto per 1/1"),
    _intestato(BIANCHI, "Nuda proprieta' per 1/1"),
])


def _importa(db, visura, scegli=None):
    """Preview, optional user choices on a copy (as the client does), apply."""
    server = build_proposal(db, visura)
    for u in server.unita:
        if u.azione == "crea":
            u.tipo = "Appartamento"
    client = copy.deepcopy(server)
    if scegli:
        scegli(client)
    proposta = merge_client_choices(build_proposal(db, visura), client)
    return apply_proposal(db, proposta, PDF, "visura.pdf", TENANT)


def _unita_id(db):
    from immobili.models import UnitaImmobiliare
    return db.query(UnitaImmobiliare).filter_by(foglio="7", particella="77", subalterno="3").one().id


def _diritti(db, solo_correnti=True):
    righe = relazioni_del_bene(db, TENANT, _unita_id(db), solo_correnti=solo_correnti)["diritti_reali"]
    nomi = {s.id: s.cognome for s in db.query(SoggettoAnagrafico).all()}
    return sorted((nomi[r["soggetto_id"]], r["tipo"], r["data_fine"]) for r in righe)


# --- order of the visure ---------------------------------------------------------

def test_visura_vecchia_dopo_la_nuova(pg_session):
    _importa(pg_session, NUOVA())
    u = build_proposal(pg_session, VECCHIA()).unita[0]
    rossi = next(d for d in u.diritti if d.nominativo == "ROSSI Mario")
    assert (rossi.azione, rossi.superato, rossi.selezionato) == ("crea", True, False)
    assert u.data_visura_piu_recente == date(2025, 3, 1)
    bianchi = next(d for d in u.diritti if d.nominativo == "BIANCHI Anna")
    assert (bianchi.azione, bianchi.superato) == ("invariato", False)

    _importa(pg_session, VECCHIA())
    assert _diritti(pg_session) == [("BIANCHI", "nuda_proprieta", None), ("NERI", "usufrutto", None)]


def test_visura_vecchia_non_avvisa_sui_diritti_nuovi(pg_session):
    _importa(pg_session, NUOVA())
    u = build_proposal(pg_session, VECCHIA()).unita[0]
    assert not any("presente a sistema ma non in visura" in a for a in u.avvisi)


def _seleziona_superato(data_fine):
    def scegli(client):
        d = next(x for x in client.unita[0].diritti if x.nominativo == "ROSSI Mario")
        d.selezionato, d.data_fine = True, data_fine
    return scegli


def test_diritto_superato_come_storico(pg_session):
    _importa(pg_session, NUOVA())
    _importa(pg_session, VECCHIA(), _seleziona_superato(date(2020, 6, 30)))
    assert ("ROSSI", "usufrutto", date(2020, 6, 30)) in _diritti(pg_session, solo_correnti=False)
    assert _diritti(pg_session) == [("BIANCHI", "nuda_proprieta", None), ("NERI", "usufrutto", None)]


def test_diritto_superato_senza_data_fine(pg_session):
    _importa(pg_session, NUOVA())
    with pytest.raises(VisuraImportError, match="Indica la data di fine del diritto superato di ROSSI Mario"):
        _importa(pg_session, VECCHIA(), _seleziona_superato(None))


@pytest.mark.parametrize("data_fine", [date(2017, 5, 9), date(2025, 3, 2)])
def test_diritto_superato_data_fuori_dal_periodo(pg_session, data_fine):
    _importa(pg_session, NUOVA())
    with pytest.raises(VisuraImportError, match="tra il 10/05/2017 e il 01/03/2025"):
        _importa(pg_session, VECCHIA(), _seleziona_superato(data_fine))


def test_data_fine_ignorata_se_il_diritto_non_e_superato(pg_session):
    def scegli(client):
        for d in client.unita[0].diritti:
            d.data_fine = date(2020, 1, 1)
    _importa(pg_session, NUOVA(), scegli)
    assert _diritti(pg_session) == [("BIANCHI", "nuda_proprieta", None), ("NERI", "usufrutto", None)]


# --- same soggetto, same right on several rows -------------------------------------

def test_stesso_soggetto_due_righe(pg_session):
    visura = _visura("T000003/2025", date(2025, 3, 1), [
        _intestato(ROSSI, "Proprieta' per 1/2 in regime di separazione dei beni"),
        _intestato(ROSSI, "Proprieta' per 1/4 bene personale"),
        _intestato(BIANCHI, "Proprieta' per 1/4"),
    ])
    u = build_proposal(pg_session, visura).unita[0]
    rossi = [d for d in u.diritti if d.nominativo == "ROSSI Mario"]
    assert len(rossi) == 1
    assert (rossi[0].quota_numeratore, rossi[0].quota_denominatore) == (3, 4)
    assert "1/2 in regime di separazione dei beni" in rossi[0].note
    assert "1/4 bene personale" in rossi[0].note
    assert any("ROSSI Mario" in a and "2 righe" in a for a in u.avvisi)

    _importa(pg_session, visura)
    righe = relazioni_del_bene(pg_session, TENANT, _unita_id(pg_session))["diritti_reali"]
    assert sorted((r["quota_numeratore"], r["quota_denominatore"]) for r in righe) == [(1, 4), (3, 4)]


def test_righe_con_denominatori_diversi_sul_minimo_comune_multiplo(pg_session):
    from immobili.services.visura_import_service import _unisci_intestati
    uniti = _unisci_intestati([
        _intestato(ROSSI, "Proprieta' per 1/6"),
        _intestato(ROSSI, "Proprieta' per 1/4"),
        _intestato(ROSSI, "Usufrutto per 1/2"),
    ])
    assert [(i.tipo_diritto.name, i.quota) for i in uniti] == [("COMPROPRIETARIO", (5, 12)), ("USUFRUTTUARIO", (1, 2))]
    stessi = _unisci_intestati([_intestato(ROSSI, "Proprieta' per 2/8"), _intestato(ROSSI, "Proprieta' per 2/8")])
    assert stessi[0].quota == (4, 8)


# --- person without codice fiscale ---------------------------------------------------

SENZA_CF = ("VERDI Carla", None)


def _visura_senza_cf():
    return _visura("T000004/2025", date(2025, 3, 1), [
        _intestato(SENZA_CF, "Proprieta' per 1/1", nascita=date(1940, 2, 3)),
    ])


def test_persona_senza_cf_e_una_persona_fisica(pg_session):
    s = build_proposal(pg_session, _visura_senza_cf()).soggetti[0]
    assert (s.persona_giuridica, s.cognome, s.nome, s.data_nascita) == (False, "VERDI", "Carla", date(1940, 2, 3))
    assert s.azione == "crea"


def _verdi(db, nascita=date(1940, 2, 3)):
    s = SoggettoAnagrafico(tipo_soggetto=TipoSoggetto.PERSONA_FISICA, cognome="Verdi", nome="Carla",
                           data_nascita=nascita)
    db.add(s)
    db.flush()
    return s


def test_persona_senza_cf_abbinata_per_nome_e_nascita(pg_session):
    esistente = _verdi(pg_session)
    _verdi(pg_session, nascita=date(1970, 1, 1))
    s = build_proposal(pg_session, _visura_senza_cf()).soggetti[0]
    assert (s.azione, s.soggetto_id) == ("aggiorna", esistente.id)
    assert s.campi_da_completare == ["luogo_nascita"]


def test_persona_senza_cf_piu_candidati(pg_session):
    _verdi(pg_session)
    _verdi(pg_session)
    proposta = build_proposal(pg_session, _visura_senza_cf())
    s = proposta.soggetti[0]
    assert (s.azione, s.soggetto_id, s.selezionato) == ("crea", None, False)
    assert any("VERDI Carla" in a and "2 anagrafiche" in a for a in proposta.avvisi)


def test_ente_senza_cf_resta_un_ente(pg_session):
    visura = _visura("T000005/2025", date(2025, 3, 1), [_intestato(("COMUNE DI PROVA", None), "Proprieta' per 1/1")])
    s = build_proposal(pg_session, visura).soggetti[0]
    assert (s.persona_giuridica, s.ragione_sociale) == (True, "COMUNE DI PROVA")


# --- choices on a proposal that changed meanwhile, absurd shares --------------------

def test_superato_cambiato_dopo_anteprima(pg_session):
    from immobili.services.visura_import_service import STALE_MSG
    _importa(pg_session, NUOVA())
    client = build_proposal(pg_session, VECCHIA())
    # As seen before the newer visura was on file (or as a tampered client would send it).
    client.unita[0].data_visura_piu_recente = None
    for d in client.unita[0].diritti:
        d.superato = False
    with pytest.raises(VisuraImportError, match=STALE_MSG):
        merge_client_choices(build_proposal(pg_session, VECCHIA()), client)


def test_righe_con_somma_oltre_l_intero_senza_quota(pg_session):
    visura = _visura("T000006/2025", date(2025, 3, 1), [
        _intestato(ROSSI, "Proprieta' per 3/4"),
        _intestato(ROSSI, "Proprieta' per 1/2"),
    ])
    u = build_proposal(pg_session, visura).unita[0]
    assert (u.diritti[0].quota_numeratore, u.diritti[0].quota_denominatore) == (None, None)
    assert any("superano l'intero" in a for a in u.avvisi)


def test_righe_con_denominatore_enorme_senza_quota(pg_session):
    from immobili.services.visura_import_service import _unisci_intestati
    uniti = _unisci_intestati([
        _intestato(ROSSI, "Proprieta' per 1/999999937"),
        _intestato(ROSSI, "Proprieta' per 1/999999929"),
    ])
    assert uniti[0].quota is None
