"""
Land parcels imported from a visura (plan 2026-12-01, 4c-2): proposal, choices
and writing on PostgreSQL, rolled back at the end. The visura is the invented
farm of fixtures/visure/compatta_fondo.txt (a D/10 and four parcels in two
groups of intestati, one of them a company).
"""
import copy
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from anagrafica_italiana.models import SoggettoAnagrafico, TipoSoggetto
from app.core.platform.models import Documento, EntityType
from app.core.platform_services.document_type_sync import sync_document_types
from immobili.__manifest__ import manifest as immobili_manifest
from immobili.models import Terreno, TerrenoPorzione, UnitaImmobiliare, VariazioneCatastale
from immobili.services.relazioni_bene import relazioni_del_bene
from immobili.services.visura.parser import parse_testo
from immobili.services.visura_import_service import (
    VisuraImportError,
    apply_proposal,
    build_proposal,
    merge_client_choices,
    permessi_necessari,
)

TENANT = "tenant_qa_test"
PDF = b"%PDF-1.4 prova"
FONDO = (Path(__file__).resolve().parents[3] / "fixtures" / "visure" / "compatta_fondo.txt").read_text()


@pytest.fixture(autouse=True)
def override_get_db():
    yield


@pytest.fixture
def storage(tmp_path, monkeypatch):
    from app.core.file_storage import file_storage
    monkeypatch.setattr(file_storage, "base_path", tmp_path)
    return tmp_path


@pytest.fixture
def pg_session(storage):
    from app.core.database import engine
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


def _fondo(testo: str = FONDO):
    return parse_testo(testo)


def _prepara(proposta):
    for u in proposta.unita:
        u.tipo = u.tipo or "Fabbricato rurale"
    return proposta


def _importa(db, visura):
    return apply_proposal(db, _prepara(build_proposal(db, visura)), PDF, "visura.pdf", TENANT)


def _terreno(db, particella) -> Terreno:
    return db.query(Terreno).filter(Terreno.foglio == "7", Terreno.particella == particella).one()


def _proposta_terreno(proposta, particella):
    return next(t for t in proposta.terreni if t.particella.lstrip("0") == particella)


def _diritti(db, bene_id):
    return sorted(
        (r["soggetto_nome"], r["tipo"], r["quota_numeratore"], r["quota_denominatore"])
        for r in relazioni_del_bene(db, None, bene_id, solo_correnti=True)["diritti_reali"]
    )


def _terreno_a_mano(db, particella="0025", superficie=9000.0, **campi):
    t = Terreno(codice=campi.pop("codice", "PROVA-T1"), comune=campi.pop("comune", "Carpi"), provincia="MO",
                foglio="7", particella=particella, porzioni=[TerrenoPorzione(qualita="SEMINATIVO", classe="3",
                                                                             superficie_mq=superficie)], **campi)
    t.ricalcola_superficie()
    db.add(t)
    db.flush()
    return t


def test_fondo_completo(pg_session):
    proposta = build_proposal(pg_session, _fondo())
    assert [(t.particella, t.azione, t.gruppo) for t in proposta.terreni] == [
        ("25", "crea", 0), ("21", "crea", 0), ("24", "crea", 0), ("68", "crea", 1)]
    assert [s.nominativo for s in proposta.soggetti] == ["VERDI Carlo", "VERDI Anna", "SOCIETA' AGRICOLA ESEMPIO S.S."]
    divisa = _proposta_terreno(proposta, "21")
    assert [(p.porzione, p.qualita, p.superficie_mq) for p in divisa.porzioni] == [
        ("AA", "BOSCO CEDUO", 363.0), ("AB", "PASCOLO", 63.0)]
    assert permessi_necessari(proposta) == {"immobile.create", "terreno.create"}

    result = _importa(pg_session, _fondo())
    assert (len(result.unita_create), len(result.terreni_creati), result.soggetti_creati) == (1, 4, 3)
    assert result.diritti_creati == 10
    assert result.documenti_allegati == 5

    t25 = _terreno(pg_session, "25")
    assert (t25.comune_codice, t25.partita, t25.superficie_mq, t25.codice) == ("B819", "5001", 10463.0, t25.codice)
    assert [(p.qualita, p.deduzioni) for p in t25.porzioni] == [("SEMINATIVO", "AF, AM, CF3")]
    assert _diritti(pg_session, t25.id) == [("VERDI Anna", "nuda_proprieta", 1, 1), ("VERDI Carlo", "usufrutto", 1, 1)]
    t68 = _terreno(pg_session, "68")
    assert ("SOCIETA' AGRICOLA ESEMPIO S.S.", "usufrutto", 1, 1) in _diritti(pg_session, t68.id)
    societa = pg_session.query(SoggettoAnagrafico).filter_by(codice_fiscale="01234567890").one()
    assert (societa.tipo_soggetto, societa.partita_iva) == (TipoSoggetto.PERSONA_GIURIDICA, "01234567890")
    for bene_id in [*result.unita_create, *result.terreni_creati]:
        assert pg_session.query(Documento).filter_by(entity_type=EntityType.IMMOBILE, entity_id=bene_id).count() == 1

    unita = pg_session.get(UnitaImmobiliare, result.unita_create[0])
    assert unita.comune_codice == "B819"
    codici = [b.codice for b in [unita, *[pg_session.get(Terreno, i) for i in result.terreni_creati]]]
    assert len(set(codici)) == 5


def test_reimport_nessuna_modifica(pg_session):
    _importa(pg_session, _fondo())
    proposta = build_proposal(pg_session, _fondo())
    assert {t.azione for t in proposta.terreni} == {"invariato"}
    assert all(not t.modifiche for t in proposta.terreni)
    assert permessi_necessari(proposta) == set()
    result = _importa(pg_session, _fondo())
    assert (result.terreni_creati, result.terreni_aggiornati, result.diritti_creati, result.documenti_allegati) == (
        [], [], 0, 0)


def test_terreno_esistente_con_zeri_e_superficie_diversa(pg_session):
    """Review Focus 4: updated, not duplicated; user fields untouched."""
    esistente = _terreno_a_mano(pg_session, nome="Campo grande", note="mie note", edificabile=True,
                                esente_imu_montano=True, servitu="passaggio")
    proposta = build_proposal(pg_session, _fondo())
    t = _proposta_terreno(proposta, "25")
    assert (t.azione, t.terreno_id) == ("aggiorna", esistente.id)
    assert [m.campo for m in t.modifiche] == ["partita", "porzioni"]
    assert permessi_necessari(proposta) == {"immobile.create", "terreno.create", "terreno.edit"}

    result = apply_proposal(pg_session, _prepara(proposta), PDF, "visura.pdf", TENANT)
    assert result.terreni_aggiornati == [esistente.id]
    assert len(result.terreni_creati) == 3
    pg_session.expire_all()
    assert pg_session.query(Terreno).filter(Terreno.foglio == "7").count() == 4
    t25 = pg_session.get(Terreno, esistente.id)
    assert (t25.particella, t25.superficie_mq, t25.partita) == ("0025", 10463.0, "5001")
    assert [(p.qualita, float(p.reddito_dominicale)) for p in t25.porzioni] == [("SEMINATIVO", 64.31)]
    assert (t25.nome, t25.note, t25.edificabile, t25.esente_imu_montano, t25.servitu) == (
        "Campo grande", "mie note", True, True, "passaggio")
    variazioni = pg_session.query(VariazioneCatastale).filter_by(bene_id=esistente.id).all()
    assert [(v.campo, v.valore_precedente, v.valore_nuovo, v.origine) for v in variazioni] == [
        ("superficie_mq", "9000.0", "10463.0", "VISURA")]


def test_porzioni_scritte_a_mano_uguali_non_sono_una_modifica(pg_session):
    esistente = _terreno_a_mano(pg_session, superficie=10463.0, partita="5001")
    esistente.porzioni[0].reddito_dominicale = 64.31
    esistente.porzioni[0].reddito_agrario = 54.04
    esistente.porzioni[0].deduzioni = "cf3,af am"
    pg_session.flush()
    t = _proposta_terreno(build_proposal(pg_session, _fondo()), "25")
    assert (t.azione, t.modifiche) == ("aggiorna", [])  # only the new rights


def test_porzioni_cambiate_una_sola_modifica(pg_session):
    _importa(pg_session, _fondo())
    testo = FONDO.replace("Superficie m2 363          63", "Superficie m2 360          66")
    proposta = build_proposal(pg_session, _fondo(testo))
    t = _proposta_terreno(proposta, "21")
    assert [m.campo for m in t.modifiche] == ["porzioni"]
    apply_proposal(pg_session, proposta, PDF, "visura.pdf", TENANT)
    pg_session.expire_all()
    assert [(p.porzione, p.superficie_mq) for p in _terreno(pg_session, "21").porzioni] == [("AA", 360.0), ("AB", 66.0)]


@pytest.mark.parametrize("campi", [{"sezione": "B"}, {"comune_codice": "Z999"}, {"comune": "Modena"}])
def test_sezione_o_comune_diversi_sono_beni_diversi(pg_session, campi):
    """Review Focus 5."""
    _terreno_a_mano(pg_session, **campi)
    testo = FONDO.replace("Foglio 7 Particella 25\n", "Sezione A Foglio 7 Particella 25\n") if "sezione" in campi else FONDO
    assert _proposta_terreno(build_proposal(pg_session, _fondo(testo)), "25").azione == "crea"


def test_sezione_scritta_solo_a_sistema_non_conta(pg_session):
    esistente = _terreno_a_mano(pg_session, sezione="B")
    assert _proposta_terreno(build_proposal(pg_session, _fondo()), "25").terreno_id == esistente.id


def test_unita_e_terreno_con_la_stessa_chiave_non_si_confondono(pg_session):
    particella = _terreno_a_mano(pg_session, particella="154")
    proposta = build_proposal(pg_session, _fondo())
    assert (proposta.unita[0].azione, proposta.unita[0].unita_id) == ("crea", None)
    result = apply_proposal(pg_session, _prepara(proposta), PDF, "visura.pdf", TENANT)
    assert pg_session.get(UnitaImmobiliare, result.unita_create[0]).id != particella.id
    assert particella.id not in result.terreni_aggiornati


def test_codici_unici_tra_tutti_i_beni(pg_session):
    """A land parcel with a code of the generated format no longer makes the import fail."""
    _terreno_a_mano(pg_session, particella="999", codice="MO00001")
    result = _importa(pg_session, _fondo())
    codici = [pg_session.get(UnitaImmobiliare, result.unita_create[0]).codice,
              *(pg_session.get(Terreno, i).codice for i in result.terreni_creati)]
    assert "MO00001" not in codici and len(set(codici)) == 5


def test_visura_vecchia_modifiche_deselezionate(pg_session):
    _importa(pg_session, _fondo())
    vecchia = FONDO.replace("02/03/2025", "02/03/2020").replace("T200/2025", "T150/2020").replace(
        "Partita: 5001", "Partita: 4000")
    t = _proposta_terreno(build_proposal(pg_session, _fondo(vecchia)), "25")
    assert [(m.campo, m.selezionato) for m in t.modifiche] == [("partita", False)]
    assert t.data_visura_piu_recente is not None


def test_terreno_deselezionato_non_scritto(pg_session):
    client = build_proposal(pg_session, _fondo())
    for t in client.terreni:
        t.selezionato = False
    proposta = merge_client_choices(_prepara(build_proposal(pg_session, _fondo())), _prepara(client))
    assert permessi_necessari(proposta) == {"immobile.create"}  # only fabbricati: no terreno.* needed
    result = apply_proposal(pg_session, proposta, PDF, "visura.pdf", TENANT)
    assert (len(result.unita_create), result.terreni_creati) == (1, [])


def test_terreno_cambiato_dopo_anteprima(pg_session):
    from immobili.services.visura_import_service import STALE_MSG
    client = build_proposal(pg_session, _fondo())
    _terreno_a_mano(pg_session)
    with pytest.raises(VisuraImportError, match=STALE_MSG):
        merge_client_choices(build_proposal(pg_session, _fondo()), client)


def test_rollback_toglie_terreni_e_file(pg_session, storage, monkeypatch):
    import immobili.services.visura_import_comune as comune
    originale = comune.crea_relazione_bene
    chiamate = {"n": 0}

    def guasto(*args, **kwargs):
        chiamate["n"] += 1
        if chiamate["n"] > 4:  # after the unit and the first parcel
            raise RuntimeError("guasto")
        return originale(*args, **kwargs)

    monkeypatch.setattr(comune, "crea_relazione_bene", guasto)
    with pytest.raises(RuntimeError):
        _importa(pg_session, _fondo())
    assert pg_session.query(Terreno).filter(Terreno.foglio == "7").count() == 0
    assert not [p for p in storage.rglob("*") if p.is_file()]


def test_ente_urbano_non_creato(pg_session):
    testo = FONDO.replace("Particella con qualità: SEMIN IRRIG di classe U", "Particella con qualità: ENTE URBANO")
    proposta = build_proposal(pg_session, _fondo(testo))
    assert [t.particella for t in proposta.terreni] == ["25", "21", "68"]
    assert any("particella 24: ente urbano" in a for a in proposta.avvisi)


def test_senza_permesso_di_vedere_i_terreni(pg_session):
    proposta = build_proposal(pg_session, _fondo(), includi_terreni=False)
    assert proposta.terreni == []
    assert any("4 terreni nella visura non mostrati" in a for a in proposta.avvisi)
    assert len(proposta.soggetti) == 2  # the company is only in the parcels


def test_permessi_terreni_alla_conferma(pg_session, monkeypatch):
    from fastapi import HTTPException
    import io
    from app.core.file_storage import file_storage
    from immobili.routes import visura_import as rotte
    from immobili.schemas.visura_import import VisuraApplyRequest

    monkeypatch.setattr(rotte, "parse_visura", lambda _: _fondo())
    token = "b" * 32
    file_storage.save_temp_file(io.BytesIO(PDF), token, "visura.pdf", TENANT)

    class Utente:
        id = None

        def __init__(self, permessi):
            self.permessi = permessi

        def has_permission(self, nome):
            return nome in self.permessi

    body = VisuraApplyRequest(upload_token=token, proposta=_prepara(build_proposal(pg_session, _fondo())))
    with pytest.raises(HTTPException) as exc:
        rotte.apply_import_visura(body=copy.deepcopy(body), db=pg_session, tenant_schema=TENANT,
                                  current_user=Utente({"immobile.create", "terreno.view"}))
    assert exc.value.status_code == 403 and "terreno.create" in exc.value.detail
    result = rotte.apply_import_visura(body=body, db=pg_session, tenant_schema=TENANT,
                                       current_user=Utente({"immobile.create", "terreno.view", "terreno.create"}))
    assert len(result.terreni_creati) == 4


# --- code review of 4c-2 ---------------------------------------------------------------

def test_porzioni_a_mano_senza_codice_e_classe(pg_session):
    """Portions compared with missing values: no TypeError sorting None against text."""
    esistente = _terreno_a_mano(pg_session)
    esistente.porzioni = [TerrenoPorzione(qualita="SEMINATIVO", classe="3", superficie_mq=5000),
                          TerrenoPorzione(qualita="SEMINATIVO", classe=None, superficie_mq=4000)]
    pg_session.flush()
    t = _proposta_terreno(build_proposal(pg_session, _fondo()), "25")
    assert "porzioni" in [m.campo for m in t.modifiche]


def test_intestatario_solo_di_un_ente_urbano_non_proposto(pg_session):
    testo = FONDO.replace("Particella con qualità: FRUTTETO di classe 1", "Particella con qualità: ENTE URBANO")
    proposta = build_proposal(pg_session, _fondo(testo))
    assert "SOCIETA' AGRICOLA ESEMPIO S.S." not in [s.nominativo for s in proposta.soggetti]
    assert any("particella 68: ente urbano" in a for a in proposta.avvisi)
