"""
Integration tests for the "import unità immobiliari da visura catastale" flow.

Calls services/route functions directly (db=pg_session) rather than through
TestClient/HTTP/JWT — same established pattern as test_proprietari.py.
Real PostgreSQL (pg_session), not the SQLite db_session fixture.
"""
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from anagrafica_italiana.models import SoggettoAnagrafico, TipoSoggetto, TipoDocumento
from app.core.platform_services.document_type_sync import sync_document_types
from immobili.__manifest__ import manifest as immobili_manifest

from immobili.models import UnitaImmobiliare
from immobili.services.relazioni_bene import crea_relazione_bene, relazioni_del_bene
from immobili.models.tipo_diritto import TipoDiritto
from immobili.services.visura import parse_visura
from immobili.services.visura_import_service import (
    VisuraImportError,
    apply_proposal,
    build_proposal,
)
from app.core.platform.models import Documento, EntityType, TipoDocumentoEnum

TENANT = "tenant_qa_test"


@pytest.fixture(autouse=True)
def override_get_db():
    """Shadow conftest.py's autouse override_get_db(db_session) for this module only — see test_notifica_model.py for rationale."""
    yield


@pytest.fixture
def pg_session():
    """Real PostgreSQL session wrapped in an outer transaction: service-level
    commit() only releases a SAVEPOINT, and everything is rolled back at the
    end, so tests never leave rows behind in tenant_qa_test."""
    from app.core.database import engine
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        session.execute(text(f"SET LOCAL search_path TO {TENANT}, public"))
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "visure"


@pytest.fixture(scope="module")
def sintetica():
    return parse_visura((FIXTURES / "sintetica.pdf").read_bytes())


@pytest.fixture(scope="module")
def analitica():
    return parse_visura((FIXTURES / "analitica.pdf").read_bytes())


def _unita(proposta, foglio, particella, sub):
    return next(
        u for u in proposta.unita
        if (u.foglio, u.particella, u.subalterno) == (foglio, particella, sub)
    )


def _soggetto(pg_session, **kwargs):
    s = SoggettoAnagrafico(**kwargs)
    pg_session.add(s)
    pg_session.flush()
    return s


def seed_tipi_documento(db):
    sync_document_types(db, {"immobili": immobili_manifest})


def test_tipo_documento_visura_catastale_seeded(pg_session):
    seed_tipi_documento(pg_session)
    tipo = pg_session.query(TipoDocumento).filter_by(codice="VISURA_CATASTALE").first()
    assert tipo is not None
    assert tipo.richiede_scadenza is False


# --- Task 4: build_proposal -------------------------------------------------

def test_proposal_empty_db_creates_all(pg_session, sintetica):
    proposta = build_proposal(pg_session, sintetica)
    assert len(proposta.unita) == 9
    assert all(u.azione == "crea" for u in proposta.unita)
    assert len(proposta.soggetti) == 3
    assert all(s.azione == "crea" for s in proposta.soggetti)
    cfs = {s.codice_fiscale for s in proposta.soggetti}
    assert cfs == {"ZNDLMT73E17F205F", "ZNDLCN38R19F205K", None}
    demanio = next(s for s in proposta.soggetti if s.codice_fiscale is None)
    assert demanio.persona_giuridica is True

    u = _unita(proposta, "99", "592", "2")
    assert u.tipo == "Magazzino"
    assert u.citta.upper() == "BOLOGNA"
    assert u.provincia == "BO"
    assert [d.tipo_diritto for d in u.diritti] == [TipoDiritto.PROPRIETARIO, TipoDiritto.USO]
    assert all(d.azione == "crea" for d in u.diritti)
    assert "--- Dati catastali (da visura T234664/2025 del 16/12/2025) ---" in u.note_catastali
    assert "Categoria C/2, Classe 2, Consistenza 113 m2" in u.note_catastali


def test_soggetto_matched_by_cf(pg_session, sintetica):
    existing = _soggetto(
        pg_session, tipo_soggetto=TipoSoggetto.PERSONA_FISICA,
        nome="Luciano", cognome="Zanderighi", codice_fiscale="ZNDLCN38R19F205K",
    )
    proposta = build_proposal(pg_session, sintetica)
    p = next(s for s in proposta.soggetti if s.codice_fiscale == "ZNDLCN38R19F205K")
    assert p.azione == "aggiorna"
    assert p.soggetto_id == existing.id
    assert "data_nascita" in p.campi_da_completare
    assert "nome" not in p.campi_da_completare


def test_ente_senza_cf_matched_by_ragione_sociale(pg_session, sintetica):
    existing = _soggetto(
        pg_session, tipo_soggetto=TipoSoggetto.PERSONA_GIURIDICA,
        ragione_sociale="Demanio dello Stato - Ramo Ferrovia",
    )
    proposta = build_proposal(pg_session, sintetica)
    p = next(s for s in proposta.soggetti if s.codice_fiscale is None)
    assert p.soggetto_id == existing.id
    assert p.azione == "invariato"


def test_unit_matched_shows_diff(pg_session, sintetica):
    unit = UnitaImmobiliare(
        codice="TEST-VIS-019", tipo="Villa", indirizzo="VIA EMILIA PONENTE n. 354", piano="S1-T - 1",
        citta="Bologna", foglio="99", particella="666", subalterno="19",
        rendita_catastale=1000.0, superficie_mq=294, classe_energetica="B",
    )
    pg_session.add(unit)
    pg_session.flush()
    proposta = build_proposal(pg_session, sintetica)
    u = _unita(proposta, "99", "666", "19")
    assert u.azione == "aggiorna"
    assert u.unita_id == unit.id
    rendita = next(m for m in u.modifiche if m.campo == "rendita_catastale")
    assert (rendita.attuale, rendita.nuovo) == (1000.0, 1316.97)
    assert not any(m.campo in ("tipo", "classe_energetica", "superficie_mq", "indirizzo") for m in u.modifiche)


def _unita_592(pg_session):
    unit = UnitaImmobiliare(
        codice="TEST-VIS-592", tipo="Magazzino", indirizzo="VIA EMILIA PONENTE n. 2",
        citta="Bologna", foglio="99", particella="592", subalterno="2",
    )
    pg_session.add(unit)
    pg_session.flush()
    return unit


def _demanio(pg_session):
    return _soggetto(
        pg_session, tipo_soggetto=TipoSoggetto.PERSONA_GIURIDICA,
        ragione_sociale="DEMANIO DELLO STATO - RAMO FERROVIA",
    )


def _quota_demanio(pg_session, sintetica, quota):
    s, unit = _demanio(pg_session), _unita_592(pg_session)
    crea_relazione_bene(pg_session, TENANT, None, unit.id, s.id, "proprieta", quota=quota)
    pg_session.flush()
    return _unita(build_proposal(pg_session, sintetica), "99", "592", "2")


def test_quota_mismatch_warning(pg_session, sintetica):
    u = _quota_demanio(pg_session, sintetica, "1/3")
    assert any("Quota diversa" in a and "1/3" in a and "1/1" in a for a in u.avvisi)
    # The newest visura proposes closing the old share and creating the new one (plan 2026-12-01).
    demanio_diritto = next(d for d in u.diritti if d.tipo_diritto == TipoDiritto.PROPRIETARIO)
    assert demanio_diritto.azione == "crea"
    assert [c.motivo for c in u.chiusure] == ["quota_cambiata"]


def test_quota_equivalente_nessun_avviso(pg_session, sintetica):
    u = _quota_demanio(pg_session, sintetica, "2/2")
    assert not any("Quota diversa" in a for a in u.avvisi)


# --- Task 5: apply_proposal -------------------------------------------------

@pytest.fixture
def storage(tmp_path, monkeypatch):
    from app.core.file_storage import file_storage
    monkeypatch.setattr(file_storage, "base_path", tmp_path)
    return file_storage


@pytest.fixture
def pdf_sintetica():
    return (FIXTURES / "sintetica.pdf").read_bytes()


@pytest.fixture
def pdf_analitica():
    return (FIXTURES / "analitica.pdf").read_bytes()


def _apply(pg_session, proposta, pdf):
    seed_tipi_documento(pg_session)
    return apply_proposal(pg_session, proposta, pdf, "visura.pdf", TENANT)


def _find_unit(pg_session, particella, sub):
    return pg_session.query(UnitaImmobiliare).filter_by(
        foglio="99", particella=particella, subalterno=sub
    ).one_or_none()


def test_apply_creates_everything(pg_session, storage, sintetica, pdf_sintetica):
    result = _apply(pg_session, build_proposal(pg_session, sintetica), pdf_sintetica)
    assert len(result.unita_create) == 9
    assert result.soggetti_creati == 3
    assert result.diritti_creati == 18
    assert result.documenti_allegati == 9

    u = _find_unit(pg_session, "666", "19")
    assert u.rendita_catastale == 1316.97
    assert u.superficie_mq == 294
    assert u.codice
    assert "--- Dati catastali (da visura T234664/2025 del 16/12/2025) ---" in u.note
    docs = pg_session.query(Documento).filter_by(entity_type=EntityType.IMMOBILE, entity_id=u.id).all()
    assert len(docs) == 1
    assert docs[0].tipo_documento == TipoDocumentoEnum.VISURA_CATASTALE
    assert docs[0].metadata_parsato["numero_visura"] == "T234664/2025"
    assert (storage.base_path / docs[0].file_path).exists()

    luigi = pg_session.query(SoggettoAnagrafico).filter_by(codice_fiscale="ZNDLMT73E17F205F").one()
    assert (luigi.cognome, luigi.nome) == ("ZANDERIGHI", "Luigi Matteo Massimiliano")
    u592 = _find_unit(pg_session, "592", "2")
    tipi = sorted(r["tipo"] for r in relazioni_del_bene(pg_session, TENANT, u592.id)["diritti_reali"])
    assert tipi == ["proprieta", "uso"]


def test_reimport_is_noop(pg_session, storage, sintetica, pdf_sintetica):
    _apply(pg_session, build_proposal(pg_session, sintetica), pdf_sintetica)
    proposta = build_proposal(pg_session, sintetica)
    assert all(u.azione == "invariato" for u in proposta.unita)
    assert all(s.azione == "invariato" for s in proposta.soggetti)
    assert all(d.azione == "invariato" for u in proposta.unita for d in u.diritti)
    result = _apply(pg_session, proposta, pdf_sintetica)
    assert result.diritti_creati == 0
    assert result.documenti_allegati == 0
    assert result.unita_create == []


def test_analitica_after_sintetica_attaches_new_document_only(
    pg_session, storage, sintetica, analitica, pdf_sintetica, pdf_analitica
):
    _apply(pg_session, build_proposal(pg_session, sintetica), pdf_sintetica)
    proposta = build_proposal(pg_session, analitica)
    assert not any(u.azione == "crea" for u in proposta.unita)
    result = _apply(pg_session, proposta, pdf_analitica)
    assert result.unita_create == []
    assert result.documenti_allegati == 9


def test_apply_rejects_missing_tipo(pg_session, storage, sintetica, pdf_sintetica):
    proposta = build_proposal(pg_session, sintetica)
    proposta.unita[0].tipo = None
    with pytest.raises(VisuraImportError):
        _apply(pg_session, proposta, pdf_sintetica)
    assert _find_unit(pg_session, "666", "19") is None


def test_apply_respects_deselection(pg_session, storage, sintetica, pdf_sintetica):
    unit = UnitaImmobiliare(
        codice="TEST-VIS-020", tipo="Appartamento", indirizzo="x", citta="Bologna",
        foglio="99", particella="666", subalterno="20", rendita_catastale=1.0,
    )
    pg_session.add(unit)
    pg_session.flush()
    proposta = build_proposal(pg_session, sintetica)
    skip = next(u for u in proposta.unita if u.subalterno == "21")
    skip.selezionato = False
    upd = next(u for u in proposta.unita if u.subalterno == "20")
    for m in upd.modifiche:
        if m.campo == "rendita_catastale":
            m.selezionato = False
    _apply(pg_session, proposta, pdf_sintetica)
    assert _find_unit(pg_session, "666", "21") is None
    pg_session.refresh(unit)
    assert unit.rendita_catastale == 1.0
    assert unit.indirizzo == "VIA EMILIA PONENTE n. 356"


def test_apply_rolls_back_on_error(pg_session, storage, sintetica, pdf_sintetica, monkeypatch):
    saved, deleted = [], []
    real_save = storage.save_file

    def flaky_save(*args, **kwargs):
        if len(saved) == 2:
            raise OSError("disk full")
        path = real_save(*args, **kwargs)
        saved.append(path)
        return path

    monkeypatch.setattr(storage, "save_file", flaky_save)
    monkeypatch.setattr(storage, "delete_file", lambda path, *a, **k: deleted.append(path) or True)
    proposta = build_proposal(pg_session, sintetica)
    with pytest.raises(OSError):
        _apply(pg_session, proposta, pdf_sintetica)
    assert _find_unit(pg_session, "666", "19") is None
    assert pg_session.query(SoggettoAnagrafico).filter_by(codice_fiscale="ZNDLMT73E17F205F").first() is None
    assert sorted(deleted) == sorted(saved)


def test_existing_user_fields_untouched(pg_session, storage, sintetica, pdf_sintetica):
    unit = UnitaImmobiliare(
        codice="TEST-VIS-018", tipo="Villa", indirizzo="vecchio", citta="Bologna",
        foglio="99", particella="666", subalterno="18",
        classe_energetica="B", descrizione="mia", note="nota utente",
    )
    pg_session.add(unit)
    pg_session.flush()
    _apply(pg_session, build_proposal(pg_session, sintetica), pdf_sintetica)
    pg_session.refresh(unit)
    assert (unit.tipo, unit.classe_energetica, unit.descrizione, unit.codice) == ("Villa", "B", "mia", "TEST-VIS-018")
    assert unit.note.startswith("nota utente")
    assert "--- Dati catastali" in unit.note


# --- Task 6: routes -------------------------------------------------------------

import asyncio
import inspect
import io

from fastapi import HTTPException, UploadFile

from immobili.routes.visura_import import apply_import_visura, preview_import_visura
from immobili.schemas.visura_import import VisuraApplyRequest


def _upload(name: str) -> UploadFile:
    return UploadFile(filename=name, file=io.BytesIO((FIXTURES / name).read_bytes()))


def _call(fn, **kwargs):
    result = fn(**kwargs)
    return asyncio.run(result) if inspect.isawaitable(result) else result


def _preview(pg_session, name):
    return _call(
        preview_import_visura, file=_upload(name), tipo_documento="VISURA_CATASTALE",
        db=pg_session, tenant_schema=TENANT, current_user=None,
    )


def test_preview_returns_token_and_proposal(pg_session, storage):
    proposta = _preview(pg_session, "sintetica.pdf")
    assert len(proposta.unita) == 9
    assert len(proposta.upload_token) == 32
    assert all(c in "0123456789abcdef" for c in proposta.upload_token)


def test_preview_rejects_riepilogo_imu(pg_session, storage):
    with pytest.raises(HTTPException) as exc:
        _preview(pg_session, "riepilogo_imu.pdf")
    assert exc.value.status_code == 422
    assert "Formato non supportato" in exc.value.detail


def test_preview_rejects_other_tipo_documento(pg_session, storage):
    with pytest.raises(HTTPException) as exc:
        _call(
            preview_import_visura, file=_upload("sintetica.pdf"), tipo_documento="CARTA_IDENTITA",
            db=pg_session, tenant_schema=TENANT, current_user=None,
        )
    assert exc.value.status_code == 422


def test_apply_unknown_token_404(pg_session, storage):
    proposta = _preview(pg_session, "sintetica.pdf")
    with pytest.raises(HTTPException) as exc:
        apply_import_visura(
            body=VisuraApplyRequest(upload_token="0" * 32, proposta=proposta),
            db=pg_session, tenant_schema=TENANT, current_user=None,
        )
    assert exc.value.status_code == 404


def test_apply_token_must_be_hex(pg_session, storage):
    proposta = _preview(pg_session, "sintetica.pdf")
    with pytest.raises(HTTPException) as exc:
        apply_import_visura(
            body=VisuraApplyRequest(upload_token="../../etc", proposta=proposta),
            db=pg_session, tenant_schema=TENANT, current_user=None,
        )
    assert exc.value.status_code == 404


def test_apply_end_to_end(pg_session, storage):
    seed_tipi_documento(pg_session)
    proposta = _preview(pg_session, "sintetica.pdf")
    result = apply_import_visura(
        body=VisuraApplyRequest(upload_token=proposta.upload_token, proposta=proposta),
        db=pg_session, tenant_schema=TENANT, current_user=None,
    )
    assert len(result.unita_create) == 9
    assert not (storage.base_path / TENANT / "temp_uploads" / proposta.upload_token).exists()


# --- Final review fixes ---------------------------------------------------------

import copy
import inspect
from datetime import date as _date

from immobili.routes import visura_import as visura_import_routes
from immobili.services.visura.models import FabbricatoParsed, FormatoVisura, VisuraParsed
from immobili.services.visura.text import build_intestato
from immobili.services.visura_import_service import merge_client_choices


def test_apply_ignores_tampered_values(pg_session, storage, sintetica, pdf_sintetica):
    server = build_proposal(pg_session, sintetica)
    client = copy.deepcopy(server)
    u = next(x for x in client.unita if x.subalterno == "19")
    u.rendita_catastale = 1.0
    u.foglio = "1"
    u.note_catastali = "hacked"
    u.tipo = "Villa"
    client.soggetti[0].codice_fiscale = "XXXXXX00X00X000X"
    merged = merge_client_choices(build_proposal(pg_session, sintetica), client)
    _apply(pg_session, merged, pdf_sintetica)
    unit = _find_unit(pg_session, "666", "19")
    assert unit.rendita_catastale == 1316.97
    assert unit.tipo == "Villa"
    assert "hacked" not in unit.note
    assert pg_session.query(SoggettoAnagrafico).filter_by(codice_fiscale="XXXXXX00X00X000X").first() is None


def test_apply_ignores_tampered_modifica(pg_session, storage, sintetica, pdf_sintetica):
    unit = UnitaImmobiliare(
        codice="TEST-VIS-T20", tipo="Appartamento", indirizzo="x", citta="Bologna",
        foglio="99", particella="666", subalterno="20", rendita_catastale=1.0,
    )
    pg_session.add(unit)
    pg_session.flush()
    client = build_proposal(pg_session, sintetica)
    upd = next(x for x in client.unita if x.subalterno == "20")
    next(m for m in upd.modifiche if m.campo == "rendita_catastale").nuovo = "not a number"
    merged = merge_client_choices(build_proposal(pg_session, sintetica), client)
    _apply(pg_session, merged, pdf_sintetica)
    pg_session.refresh(unit)
    assert unit.rendita_catastale == 499.67


def test_stale_proposal_rejected(pg_session, storage, sintetica, pdf_sintetica):
    stale = build_proposal(pg_session, sintetica)
    _apply(pg_session, merge_client_choices(build_proposal(pg_session, sintetica), stale), pdf_sintetica)
    with pytest.raises(VisuraImportError, match="ricarica la visura"):
        merge_client_choices(build_proposal(pg_session, sintetica), stale)


def test_company_matched_by_partita_iva(pg_session):
    existing = _soggetto(
        pg_session, tipo_soggetto=TipoSoggetto.PERSONA_GIURIDICA,
        ragione_sociale="Immobiliare Test Srl", partita_iva="01234567890",
    )
    intestato = build_intestato("IMMOBILIARE TEST SRL", "01234567890", None, None, "Proprieta' 1/1")
    visura = VisuraParsed(
        formato=FormatoVisura.SINTETICA, numero="T1/2025", data=_date(2025, 1, 1), soggetto_cf=None,
        fabbricati=[FabbricatoParsed(
            comune="BOLOGNA", codice_catastale_comune="A944", provincia=None, sezione_urbana=None,
            foglio="1", particella="2", subalterno="3", zona_censuaria=None, micro_zona=None,
            categoria="A/3", classe=None, consistenza=None, vani=None, superficie_totale=None,
            superficie_escluse_aree=None, rendita=None, indirizzo="VIA X n. 1", piano=None,
            intestati=[intestato],
        )],
        terreni_count=0,
    )
    proposta = build_proposal(pg_session, visura)
    assert proposta.soggetti[0].soggetto_id == existing.id


def test_routes_require_anagrafica_permissions():
    assert {"documenti.write", "soggetto.create", "soggetto.edit"} <= set(visura_import_routes.REQUIRED_PERMISSIONS)


def test_preview_does_not_block_event_loop():
    assert not inspect.iscoroutinefunction(visura_import_routes.preview_import_visura)


# --- Visure per immobile, imported one after the other (upload queue) --------

def _fill_tipo(proposta):
    for u in proposta.unita:
        if u.azione == "crea":
            u.tipo = "Appartamento"
    return proposta


def test_visure_per_immobile_in_sequence_share_soggetto(pg_session, storage):
    seed_tipi_documento(pg_session)

    first = _fill_tipo(_preview(pg_session, "immobile_tabellare.pdf"))
    assert [u.azione for u in first.unita] == ["crea"]
    r1 = apply_import_visura(
        body=VisuraApplyRequest(upload_token=first.upload_token, proposta=first),
        db=pg_session, tenant_schema=TENANT, current_user=None,
    )
    assert len(r1.unita_create) == 1
    assert r1.soggetti_creati == 1

    # Previewed only after the first import: the shared owner is now known.
    second = _fill_tipo(_preview(pg_session, "immobile_attuale.pdf"))
    azioni = {s.codice_fiscale: s.azione for s in second.soggetti}
    assert azioni["ZNDLMT73E17F205F"] != "crea"
    assert azioni["BRSSFN72L45F205G"] == "crea"
    r2 = apply_import_visura(
        body=VisuraApplyRequest(upload_token=second.upload_token, proposta=second),
        db=pg_session, tenant_schema=TENANT, current_user=None,
    )
    assert len(r2.unita_create) == 1
    assert r2.soggetti_creati == 1
    assert r2.diritti_creati == 2


# --- Catastal changes log + history (spec 2026-11-09) ----------------------

def _seed_unit_019(pg_session, rendita=1000.0):
    unit = UnitaImmobiliare(
        codice="TEST-VIS-019", tipo="Villa", indirizzo="VIA EMILIA PONENTE n. 354", piano="S1-T - 1",
        citta="Bologna", foglio="99", particella="666", subalterno="19",
        rendita_catastale=rendita, superficie_mq=294,
    )
    pg_session.add(unit)
    pg_session.flush()
    return unit


def test_apply_logs_variazioni(pg_session, storage, sintetica, pdf_sintetica):
    from immobili.models import VariazioneCatastale
    unit = _seed_unit_019(pg_session)
    _apply(pg_session, build_proposal(pg_session, sintetica), pdf_sintetica)
    doc = pg_session.query(Documento).filter_by(entity_type=EntityType.IMMOBILE, entity_id=unit.id).one()
    rows = pg_session.query(VariazioneCatastale).filter_by(bene_id=unit.id, campo="rendita_catastale").all()
    assert len(rows) == 1
    v = rows[0]
    assert (v.valore_precedente, v.valore_nuovo) == ("1000.0", "1316.97")
    assert v.origine == "VISURA" and v.documento_id == doc.id
    assert v.data_riferimento == sintetica.data
    assert doc.data_riferimento == sintetica.data and doc.stato == "CORRENTE"


def test_apply_visura_older_than_current_goes_storico(
    pg_session, storage, sintetica, analitica, pdf_sintetica, pdf_analitica
):
    from datetime import date
    _apply(pg_session, build_proposal(pg_session, sintetica), pdf_sintetica)
    proposta = build_proposal(pg_session, analitica)
    proposta.data_visura = date(2020, 1, 1)
    _apply(pg_session, proposta, pdf_analitica)
    u = _find_unit(pg_session, "666", "19")
    docs = {d.metadata_parsato["numero_visura"]: d for d in
            pg_session.query(Documento).filter_by(entity_type=EntityType.IMMOBILE, entity_id=u.id)}
    assert docs["T234664/2025"].stato == "CORRENTE"
    assert [d.stato for n, d in docs.items() if n != "T234664/2025"] == ["SOSTITUITO"]


def test_older_visura_changes_deselected(pg_session, storage, sintetica, pdf_sintetica):
    import dataclasses
    from datetime import date
    unit = _seed_unit_019(pg_session)
    _apply(pg_session, build_proposal(pg_session, sintetica), pdf_sintetica)
    unit.rendita_catastale = 900.0
    pg_session.flush()
    older = dataclasses.replace(sintetica, data=date(2019, 1, 1), numero="T000001/2019")
    u = _unita(build_proposal(pg_session, older), "99", "666", "19")
    rendita = next(m for m in u.modifiche if m.campo == "rendita_catastale")
    assert rendita.selezionato is False
    assert any("più recente" in a for a in u.avvisi)


# --- Relations instead of owner and right tables ------------------------------

def _diritti(pg_session, unita_id):
    return relazioni_del_bene(pg_session, TENANT, unita_id)["diritti_reali"]


def test_reimport_non_duplica(pg_session, storage, sintetica, pdf_sintetica):
    r1 = _apply(pg_session, build_proposal(pg_session, sintetica), pdf_sintetica)
    u592 = _find_unit(pg_session, "592", "2")
    prima = _diritti(pg_session, u592.id)
    # Force the second import to try again every right.
    proposta = build_proposal(pg_session, sintetica)
    for u in proposta.unita:
        for d in u.diritti:
            d.azione = "crea"
    r2 = apply_proposal(pg_session, proposta, pdf_sintetica, "visura.pdf", TENANT)
    assert r1.diritti_creati == 18 and r2.diritti_creati == 0
    assert len(_diritti(pg_session, u592.id)) == len(prima)
    assert len([r for r in prima if r["tipo"] == "proprieta"]) == 1


def test_comproprietario_diventa_proprieta(pg_session, storage, sintetica, pdf_sintetica):
    proposta = build_proposal(pg_session, sintetica)
    u = next(x for x in proposta.unita if x.diritti)
    for altro in proposta.unita:
        altro.selezionato = altro is u
    d = next(x for x in u.diritti if x.tipo_diritto == TipoDiritto.PROPRIETARIO)
    d.tipo_diritto, d.quota_numeratore, d.quota_denominatore = TipoDiritto.COMPROPRIETARIO, 1, 2
    _apply(pg_session, proposta, pdf_sintetica)
    unit = _find_unit(pg_session, u.particella, u.subalterno)
    r = next(x for x in _diritti(pg_session, unit.id) if x["tipo"] == "proprieta")
    assert (r["quota_numeratore"], r["quota_denominatore"]) == (1, 2)


def test_quota_della_visura_come_frazione(pg_session):
    from immobili.services.visura.text import parse_diritto
    assert parse_diritto("Proprieta' per 1/3") == (TipoDiritto.COMPROPRIETARIO, (1, 3))
    assert parse_diritto("Proprieta' per 2/4") == (TipoDiritto.COMPROPRIETARIO, (2, 4))
    assert parse_diritto("Proprieta' 1/1") == (TipoDiritto.PROPRIETARIO, (1, 1))


def test_quota_salvata_non_ridotta(pg_session, storage, sintetica, pdf_sintetica):
    proposta = build_proposal(pg_session, sintetica)
    u = next(x for x in proposta.unita if x.diritti)
    d = u.diritti[0]
    d.quota_numeratore, d.quota_denominatore = 2, 4
    for altro in proposta.unita:
        altro.selezionato = altro is u
    _apply(pg_session, proposta, pdf_sintetica)
    unit = _find_unit(pg_session, u.particella, u.subalterno)
    r = next(x for x in _diritti(pg_session, unit.id))
    assert (r["quota_numeratore"], r["quota_denominatore"]) == (2, 4)


def test_reimport_quota_cambiata(pg_session, sintetica):
    s, unit = _demanio(pg_session), _unita_592(pg_session)
    crea_relazione_bene(pg_session, TENANT, None, unit.id, s.id, "proprieta", quota="1/2")
    pg_session.flush()
    u = _unita(build_proposal(pg_session, sintetica), "99", "592", "2")
    assert any("Quota diversa" in a and "1/2" in a for a in u.avvisi)
    assert len(_diritti(pg_session, unit.id)) == 1
    assert _diritti(pg_session, unit.id)[0]["quota_denominatore"] == 2


# --- Compact analitica (one line per datum) and declared totals --------------

from immobili.services.visura.parser import parse_testo

COMPATTA = (FIXTURES / "compatta.txt").read_text()


def test_compatta_importa_fabbricati_e_terreni(pg_session, storage):
    seed_tipi_documento(pg_session)
    proposta = build_proposal(pg_session, parse_testo(COMPATTA))
    assert not any("non importati" in a for a in proposta.avvisi)
    assert [(t.particella, t.azione) for t in proposta.terreni] == [("20", "crea"), ("21", "crea")]
    assert [s.nominativo for s in proposta.soggetti] == ["VERDI Carlo", "VERDI Anna", "SOCIETA' AGRICOLA ESEMPIO S.S."]
    d10 = _unita(proposta, "12", "345", None)
    assert d10.categoria_catastale_id is not None
    assert d10.tipo == "Fabbricato agricolo"
    d10.tipo = "Fabbricato rurale"
    result = apply_proposal(pg_session, proposta, b"%PDF-1.4 prova", "visura.pdf", TENANT)
    assert (len(result.unita_create), len(result.terreni_creati)) == (2, 2)
    unita = pg_session.get(UnitaImmobiliare, result.unita_create[0])
    assert (unita.foglio, unita.particella, unita.subalterno, unita.rendita_catastale) == ("12", "345", None, 1500.0)
    diritti = relazioni_del_bene(pg_session, None, unita.id, solo_correnti=True)["diritti_reali"]
    assert {(d["tipo"], d["quota_numeratore"], d["quota_denominatore"]) for d in diritti} == {
        ("usufrutto", 1, 1), ("nuda_proprieta", 1, 1),
    }


def test_preview_lettura_incompleta_422(pg_session, storage, monkeypatch):
    testo = COMPATTA.replace("di catasto fabbricati 2", "di catasto fabbricati 3")
    monkeypatch.setattr("immobili.services.visura.parser.pdf_to_text", lambda _: testo)
    with pytest.raises(HTTPException) as exc:
        _preview(pg_session, "analitica.pdf")
    assert exc.value.status_code == 422
    assert "dichiara 3 fabbricati, letti 2" in exc.value.detail


def test_tipi_suggeriti_include_tipi_in_uso(pg_session, sintetica):
    pg_session.add(UnitaImmobiliare(codice="TEST-VIS-RUD", tipo="Rudere", indirizzo="Via X 1", citta="Bologna",
                                    provincia="BO", cap="40100"))
    pg_session.flush()
    proposta = build_proposal(pg_session, sintetica)
    assert "Rudere" in proposta.tipi_suggeriti
    assert "Appartamento" in proposta.tipi_suggeriti
    assert proposta.tipi_suggeriti == sorted(set(proposta.tipi_suggeriti), key=str.casefold)
