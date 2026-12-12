"""
"Applica a tutti i beni del raggruppamento" (service), phase 5b of
docs/superpowers/plans/2026-12-12-beni-fase5-selettore-applica-a-tutti.md, Task 4.
"""
from datetime import date

import pytest

from anagrafica_italiana.models import SoggettoAnagrafico
from anagrafica_italiana.models.soggetto_anagrafico import TipoSoggetto
from app.core.platform.models import Relazione
from immobili.models import Terreno, TerrenoPorzione, UnitaImmobiliare
from immobili.services.applica_a_tutti import AnteprimaSuperata, anteprima_applica, applica_a_tutti
from immobili.services.raggruppamenti import crea_raggruppamento, sposta_bene
from immobili.services.relazioni_bene import crea_relazione_bene
from tests.integration.conftest import TEST_TENANT

pytestmark = pytest.mark.integration


@pytest.fixture
def ctx(db_session, unique_suffix):
    """A (Fondo) ⊃ B (archived); U1 in A, U2 and T in B; two soggetti."""
    s = unique_suffix
    a = crea_raggruppamento(db_session, "FONDO", f"AAT-A {s}")
    b = crea_raggruppamento(db_session, "EDIFICIO", f"AAT-B {s}", padre_id=a.id)
    u1 = UnitaImmobiliare(codice=f"AAT-U1-{s}", tipo="Appartamento", indirizzo="Via A 1", citta="Forlì")
    u2 = UnitaImmobiliare(codice=f"AAT-U2-{s}", tipo="Appartamento", indirizzo="Via A 2", citta="Forlì")
    t = Terreno(codice=f"AAT-T-{s}", comune="Forlì", provincia="FC",
                porzioni=[TerrenoPorzione(qualita="SEMINATIVO", superficie_mq=1000)])
    soggetti = [SoggettoAnagrafico(tipo_soggetto=TipoSoggetto.PERSONA_FISICA, nome=f"N{i}", cognome=f"AAT{i}-{s}")
                for i in range(2)]
    db_session.add_all([u1, u2, t, *soggetti])
    db_session.flush()
    sposta_bene(db_session, u1, a.id)
    sposta_bene(db_session, u2, b.id)
    sposta_bene(db_session, t, b.id)
    b.attivo = False
    db_session.flush()
    return db_session, a, b, (u1, u2, t), soggetti


def _anteprima(db, ramo, soggetto, tipo="proprieta", quota="1/1", data_inizio=None, data_fine=None):
    return anteprima_applica(db, ramo.id, soggetto.id, tipo, quota=quota, data_inizio=data_inizio, data_fine=data_fine)


def _per_bene(esiti):
    return {e.bene_id: e for e in esiti}


def test_anteprima_include_sotto_raggruppamenti_archiviati(ctx):
    db, a, b, (u1, u2, t), (s0, _) = ctx
    esiti = _anteprima(db, a, s0)
    assert [e.bene_id for e in esiti] == [u1.id, t.id, u2.id]  # by path, then code
    assert all(e.crea for e in esiti)
    assert _per_bene(esiti)[u2.id].percorso == f"{a.nome} › {b.nome}"
    assert _per_bene(esiti)[t.id].tipo_bene == "TERRENO"


def test_salta_bene_non_attivo(ctx):
    db, a, _, (u1, u2, t), (s0, _) = ctx
    u2.attivo = False
    db.flush()
    e = _per_bene(_anteprima(db, a, s0))[u2.id]
    assert not e.crea and e.motivo == "Bene non attivo"


def test_salta_se_diritto_sovrapposto(ctx):
    db, a, _, (u1, u2, t), (s0, _) = ctx
    crea_relazione_bene(db, TEST_TENANT, None, u1.id, s0.id, "proprieta", quota="1/1",
                        data_inizio=date(2020, 1, 1), data_fine=date(2022, 12, 31))
    e = _per_bene(_anteprima(db, a, s0, data_inizio=date(2022, 6, 1)))[u1.id]
    assert not e.crea and e.motivo == "Il soggetto ha già questo diritto nel periodo"
    assert _per_bene(_anteprima(db, a, s0, data_inizio=date(2023, 1, 1)))[u1.id].crea
    # Open start on the new one reaches back into the old period.
    assert not _per_bene(_anteprima(db, a, s0, data_inizio=None, data_fine=date(2021, 1, 1)))[u1.id].crea


def test_salta_se_quote_oltre_intero(ctx):
    db, a, _, (u1, u2, t), (s0, s1) = ctx
    crea_relazione_bene(db, TEST_TENANT, None, u1.id, s1.id, "proprieta", quota="1/2")
    e = _per_bene(_anteprima(db, a, s0, quota="2/3"))[u1.id]
    assert not e.crea and e.motivo == "Le quote supererebbero l'intero (7/6)"
    assert _per_bene(_anteprima(db, a, s0, quota="1/2"))[u1.id].crea


def test_quote_valide_alla_data_di_inizio(ctx):
    db, a, _, (u1, u2, t), (s0, s1) = ctx
    crea_relazione_bene(db, TEST_TENANT, None, u1.id, s1.id, "proprieta", quota="1/1",
                        data_inizio=date(2020, 1, 1), data_fine=date(2022, 12, 31))
    assert _per_bene(_anteprima(db, a, s0, data_inizio=date(2023, 1, 1)))[u1.id].crea
    assert not _per_bene(_anteprima(db, a, s0, data_inizio=date(2022, 1, 1)))[u1.id].crea


def test_quote_di_tipo_diverso_non_contano(ctx):
    db, a, _, (u1, u2, t), (s0, s1) = ctx
    crea_relazione_bene(db, TEST_TENANT, None, u1.id, s1.id, "nuda_proprieta", quota="1/1")
    assert _per_bene(_anteprima(db, a, s0, quota="1/1"))[u1.id].crea


def test_tipo_non_diritto_reale_rifiutato(ctx):
    db, a, _, _, (s0, _) = ctx
    with pytest.raises(ValueError):
        _anteprima(db, a, s0, tipo="conduttore", quota=None)


def test_nessun_bene_da_creare_errore(ctx, unique_suffix):
    db, _, _, _, (s0, _) = ctx
    vuoto = crea_raggruppamento(db, "ALTRO", f"AAT-vuoto {unique_suffix}")
    assert anteprima_applica(db, vuoto.id, s0.id, "proprieta", quota="1/1", data_inizio=None, data_fine=None) == []
    with pytest.raises(ValueError, match="Nessun bene a cui applicare il diritto"):
        applica_a_tutti(db, TEST_TENANT, None, vuoto.id, s0.id, "proprieta", quota="1/1", data_inizio=None,
                        data_fine=None, note=None, beni_attesi=[])


def test_applica_crea_relazioni_normali_dei_beni(ctx):
    db, a, _, (u1, u2, t), (s0, s1) = ctx
    u2.attivo = False
    db.flush()
    creati, saltati, avvisi = applica_a_tutti(
        db, TEST_TENANT, None, a.id, s0.id, "proprieta", quota="1/1", data_inizio=date(2024, 1, 1),
        data_fine=None, note="da fondo", beni_attesi=[t.id, u1.id])
    assert [e.bene_id for e in saltati] == [u2.id]
    rel = db.query(Relazione).filter(Relazione.id.in_(creati)).all()
    assert sorted(r.entity_id for r in rel) == sorted([u1.id, t.id])
    assert all(r.entity_type == "IMMOBILE" and r.soggetto_id == s0.id and r.note == "da fondo" for r in rel)
    assert avvisi == []


def test_applica_anteprima_superata(ctx):
    db, a, _, (u1, u2, t), (s0, _) = ctx
    with pytest.raises(AnteprimaSuperata):
        applica_a_tutti(db, TEST_TENANT, None, a.id, s0.id, "proprieta", quota="1/1", data_inizio=None,
                        data_fine=None, note=None, beni_attesi=[u1.id])
    assert db.query(Relazione).filter(Relazione.soggetto_id == s0.id).count() == 0


def test_anteprima_superata_anche_se_ora_nessun_bene_da_creare(ctx):
    """The preview showed beni to create, and now none: the user must see a fresh preview (409), not 400."""
    db, a, _, (u1, u2, t), (s0, _) = ctx
    for b in (u1, u2, t):
        b.attivo = False
    db.flush()
    with pytest.raises(AnteprimaSuperata):
        applica_a_tutti(db, TEST_TENANT, None, a.id, s0.id, "proprieta", quota="1/1", data_inizio=None,
                        data_fine=None, note=None, beni_attesi=[u1.id])
