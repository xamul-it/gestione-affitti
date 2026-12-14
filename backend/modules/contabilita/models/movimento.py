from sqlalchemy import CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, func

from app.core.database import Base


class Movimento(Base):
    """Money in (+) or out (−) of an account. Only here the amount has a sign."""
    __tablename__ = "cont_movimenti"
    __table_args__ = (CheckConstraint("origine IN ('MANUALE', 'IMPORT')", name="cont_movimenti_origine_check"),)

    id = Column(Integer, primary_key=True, index=True)
    conto_id = Column(Integer, ForeignKey("cont_conti.id", ondelete="RESTRICT"), nullable=False, index=True)
    data = Column(Date, nullable=False, index=True)
    importo = Column(Numeric(12, 2), nullable=False)
    descrizione = Column(String(300), nullable=False)
    controparte_testo = Column(String(200), nullable=True)
    origine = Column(String(10), nullable=False, default="MANUALE", server_default="MANUALE")
    note = Column(Text, nullable=True)
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Abbinamento(Base):
    """Part of a movement that pays a partita (one movement on many partite and vice versa)."""
    __tablename__ = "cont_abbinamenti"
    __table_args__ = (CheckConstraint("importo > 0", name="cont_abbinamenti_importo_check"),)

    id = Column(Integer, primary_key=True, index=True)
    movimento_id = Column(Integer, ForeignKey("cont_movimenti.id", ondelete="CASCADE"), nullable=False, index=True)
    partita_id = Column(Integer, ForeignKey("cont_partite.id", ondelete="RESTRICT"), nullable=False, index=True)
    importo = Column(Numeric(12, 2), nullable=False)
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
