"""Who bears / is entitled, by nature of the voce, and rounding of shares (spec §2 Voci, Regole)."""
from decimal import Decimal
from fractions import Fraction

import pytest

from contabilita.services.quote import ripartisci, soggetti_per_natura
from immobili.services.ruoli_bene import RuoliBene, Soggetto

pytestmark = pytest.mark.unit


def _s(sid, ruolo, q=1):
    return Soggetto(soggetto_id=sid, nome=f"S{sid}", ruolo=ruolo, quota=None, quota_esatta=Fraction(q))


USUFRUTTO = RuoliBene(titolari_godimento=[_s(1, "usufrutto")], proprietari=[_s(2, "nuda_proprieta")],
                      conduttori=[], usufrutto=True, straordinarie_ai_proprietari=True)
LOCATO = RuoliBene(titolari_godimento=[_s(1, "proprieta")], proprietari=[_s(1, "proprieta")],
                   conduttori=[_s(3, "conduttore")], usufrutto=False)
LIBERO = RuoliBene(titolari_godimento=[_s(1, "proprieta")], proprietari=[_s(1, "proprieta")],
                   conduttori=[], usufrutto=False)


def _ids(soggetti):
    return [s.soggetto_id for s in soggetti]


def test_imposta_bene_va_all_usufruttuario():
    assert _ids(soggetti_per_natura(USUFRUTTO, "IMPOSTA_BENE")) == [1]
    assert _ids(soggetti_per_natura(USUFRUTTO, "RICAVO_GODIMENTO")) == [1]


def test_straordinaria_al_nudo_proprietario_con_usufrutto():
    assert _ids(soggetti_per_natura(USUFRUTTO, "STRAORDINARIA")) == [2]
    assert _ids(soggetti_per_natura(LIBERO, "STRAORDINARIA")) == [1]


def test_ordinaria_al_conduttore():
    assert _ids(soggetti_per_natura(LOCATO, "ORDINARIA")) == [3]
    assert _ids(soggetti_per_natura(LOCATO, "PICCOLA_MANUTENZIONE")) == [3]


def test_ordinaria_senza_conduttore_ai_titolari():
    assert _ids(soggetti_per_natura(LIBERO, "ORDINARIA")) == [1]


def test_imposta_soggetto_e_altro_a_mano():
    assert soggetti_per_natura(LIBERO, "IMPOSTA_SOGGETTO") == []
    assert soggetti_per_natura(LIBERO, "ALTRO") == []


def test_ripartisci_resto_sulla_quota_maggiore():
    r = ripartisci(Decimal("100.00"), [(1, "x", Fraction(1, 3)), (2, "x", Fraction(2, 3))])
    assert [x[3] for x in r] == [Decimal("33.33"), Decimal("66.67")]
    r = ripartisci(Decimal("100.00"), [(1, "x", Fraction(1, 3)), (2, "x", Fraction(1, 3)), (3, "x", Fraction(1, 3))])
    assert [x[3] for x in r] == [Decimal("33.34"), Decimal("33.33"), Decimal("33.33")]
    assert sum(x[3] for x in r) == Decimal("100.00")


def test_ripartisci_quote_incomplete_non_inventa_resto():
    r = ripartisci(Decimal("100.00"), [(1, "x", Fraction(1, 2))])
    assert [x[3] for x in r] == [Decimal("50.00")]
