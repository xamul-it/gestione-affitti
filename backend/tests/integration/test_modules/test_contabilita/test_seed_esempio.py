"""Example data of contabilita (seed_test_data=True): one account, a partita half collected."""
import pytest
from sqlalchemy import text

from contabilita.seeds import seed_tenant

pytestmark = pytest.mark.integration

TABELLE = ("cont_voci", "cont_conti", "cont_conti_intestatari", "cont_partite", "cont_partite_beni",
           "cont_partite_quote", "cont_movimenti", "cont_abbinamenti")


def _conta(db):
    return {t: db.execute(text(f"SELECT count(*) FROM {t}")).scalar() for t in TABELLE}


def _pulisci_esempi(db):
    """The dev tenant may already hold the examples: start from a tenant without them."""
    from contabilita.seeds import cancella_esempi
    cancella_esempi(db)


def test_esempi_contabilita(db_session):
    _pulisci_esempi(db_session)
    prima = _conta(db_session)
    seed_tenant(db_session, tenant_schema="tenant_qa_test", seed_test_data=True)
    dopo = _conta(db_session)
    assert all(dopo[t] > prima[t] for t in TABELLE if t != "cont_voci"), (prima, dopo)
    assert dopo["cont_voci"] >= 1
    stato = db_session.execute(text(
        "SELECT p.stato, p.importo FROM cont_partite p JOIN cont_abbinamenti a ON a.partita_id = p.id "
        "JOIN cont_movimenti m ON m.id = a.movimento_id JOIN cont_conti c ON c.id = m.conto_id "
        "WHERE c.nome = 'CONT-ESEMPIO Conto corrente'")).one()
    assert stato.stato == "PARZIALE" and float(stato.importo) == 500.0
    seed_tenant(db_session, tenant_schema="tenant_qa_test", seed_test_data=True)
    assert _conta(db_session) == dopo


def test_senza_esempi(db_session):
    _pulisci_esempi(db_session)
    prima = _conta(db_session)
    seed_tenant(db_session, tenant_schema="tenant_qa_test")
    dopo = _conta(db_session)
    assert {t: v for t, v in dopo.items() if t != "cont_voci"} == {t: v for t, v in prima.items() if t != "cont_voci"}
