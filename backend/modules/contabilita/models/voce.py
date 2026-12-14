import enum

from sqlalchemy import Boolean, CheckConstraint, Column, String

from app.core.database import Base


class NaturaVoce(str, enum.Enum):
    """Who bears a cost or is entitled to a revenue by default (spec §2 Voci)."""
    IMPOSTA_BENE = "IMPOSTA_BENE"
    ORDINARIA = "ORDINARIA"
    STRAORDINARIA = "STRAORDINARIA"
    PICCOLA_MANUTENZIONE = "PICCOLA_MANUTENZIONE"
    RICAVO_GODIMENTO = "RICAVO_GODIMENTO"
    IMPOSTA_SOGGETTO = "IMPOSTA_SOGGETTO"
    ALTRO = "ALTRO"


class Voce(Base):
    __tablename__ = "cont_voci"
    __table_args__ = (
        CheckConstraint("tipo IN ('COSTO', 'RICAVO')", name="cont_voci_tipo_check"),
    )

    codice = Column(String(50), primary_key=True)
    nome = Column(String(150), nullable=False)
    tipo = Column(String(10), nullable=False)
    natura = Column(String(30), nullable=False)
    modulo = Column(String(100), nullable=True)
    attivo = Column(Boolean, nullable=False, default=True, server_default="true")
