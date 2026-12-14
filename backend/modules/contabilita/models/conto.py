from sqlalchemy import (Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, Numeric, String,
                        Text, func)
from sqlalchemy.orm import relationship

from app.core.database import Base


class Conto(Base):
    """A bank account, cash box or card; owners with exact shares. `tecnico` = the service account
    of the payments recorded by the modules before the accounting was enabled."""
    __tablename__ = "cont_conti"
    __table_args__ = (
        CheckConstraint("tipo IN ('BANCA', 'CASSA', 'CARTA', 'ALTRO')", name="cont_conti_tipo_check"),
    )

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String(150), nullable=False)
    tipo = Column(String(10), nullable=False, default="BANCA", server_default="BANCA")
    iban = Column(String(34), nullable=True)
    banca = Column(String(150), nullable=True)
    saldo_iniziale = Column(Numeric(12, 2), nullable=False, default=0, server_default="0")
    data_saldo_iniziale = Column(Date, nullable=True)
    tecnico = Column(Boolean, nullable=False, default=False, server_default="false")
    attivo = Column(Boolean, nullable=False, default=True, server_default="true")
    note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    intestatari = relationship("ContoIntestatario", cascade="all, delete-orphan", lazy="selectin")


class ContoIntestatario(Base):
    __tablename__ = "cont_conti_intestatari"

    conto_id = Column(Integer, ForeignKey("cont_conti.id", ondelete="CASCADE"), primary_key=True)
    soggetto_id = Column(Integer, ForeignKey("anag_soggetti_anagrafici.id", ondelete="RESTRICT"), primary_key=True)
    numeratore = Column(Integer, nullable=False)
    denominatore = Column(Integer, nullable=False)
