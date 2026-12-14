from sqlalchemy import (Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, Numeric, String,
                        Text, func)
from sqlalchemy.orm import relationship

from app.core.database import Base


class Partita(Base):
    """An expected receipt (ENTRATA) or payment (USCITA): manual, or from a module obligation
    (origine MODULO, chiave_origine "<modulo>:<tipo>:<id>"). `stato` is kept by the services."""
    __tablename__ = "cont_partite"
    __table_args__ = (
        CheckConstraint("direzione IN ('ENTRATA', 'USCITA')", name="cont_partite_direzione_check"),
        CheckConstraint("origine IN ('MANUALE', 'MODULO')", name="cont_partite_origine_check"),
        CheckConstraint("stato IN ('APERTA', 'PARZIALE', 'PAGATA', 'ANNULLATA')", name="cont_partite_stato_check"),
        CheckConstraint("importo >= 0", name="cont_partite_importo_check"),
    )

    id = Column(Integer, primary_key=True, index=True)
    direzione = Column(String(10), nullable=False)
    voce_codice = Column(String(50), ForeignKey("cont_voci.codice", ondelete="RESTRICT"), nullable=False, index=True)
    descrizione = Column(String(300), nullable=False)
    importo = Column(Numeric(12, 2), nullable=False)
    data_scadenza = Column(Date, nullable=True, index=True)
    competenza_dal = Column(Date, nullable=True)
    competenza_al = Column(Date, nullable=True)
    controparte_soggetto_id = Column(Integer, ForeignKey("anag_soggetti_anagrafici.id", ondelete="SET NULL"),
                                     nullable=True)
    controparte_testo = Column(String(200), nullable=True)
    origine = Column(String(10), nullable=False, default="MANUALE", server_default="MANUALE")
    chiave_origine = Column(String(200), nullable=True, unique=True)
    link_origine = Column(String(300), nullable=True)
    modificata_a_mano = Column(Boolean, nullable=False, default=False, server_default="false")
    differenza_origine = Column(Numeric(12, 2), nullable=True)  # amount proposed by the module, if different
    dati_origine_diversi = Column(Boolean, nullable=False, default=False, server_default="false")
    annullata = Column(Boolean, nullable=False, default=False, server_default="false")
    stato = Column(String(10), nullable=False, default="APERTA", server_default="APERTA", index=True)
    quote_da_completare = Column(Boolean, nullable=False, default=False, server_default="false")
    scadenza_propria = Column(Boolean, nullable=False, default=False, server_default="false")
    scadenza_id = Column(Integer, ForeignKey("core_scadenze.id", ondelete="SET NULL"), nullable=True)
    documento_id = Column(Integer, nullable=True)
    note = Column(Text, nullable=True)
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    beni = relationship("PartitaBene", cascade="all, delete-orphan", lazy="selectin",
                        order_by="PartitaBene.bene_id")
    quote = relationship("PartitaQuota", cascade="all, delete-orphan", lazy="selectin",
                         order_by="PartitaQuota.id")


class PartitaBene(Base):
    __tablename__ = "cont_partite_beni"
    __table_args__ = (CheckConstraint("importo >= 0", name="cont_partite_beni_importo_check"),)

    partita_id = Column(Integer, ForeignKey("cont_partite.id", ondelete="CASCADE"), primary_key=True)
    bene_id = Column(Integer, ForeignKey("immo_beni.id", ondelete="RESTRICT"), primary_key=True, index=True)
    importo = Column(Numeric(12, 2), nullable=False)


class PartitaQuota(Base):
    """Who bears the cost / is entitled to the revenue, as an exact fraction (not reduced)."""
    __tablename__ = "cont_partite_quote"
    __table_args__ = (CheckConstraint("importo >= 0", name="cont_partite_quote_importo_check"),)

    id = Column(Integer, primary_key=True, index=True)
    partita_id = Column(Integer, ForeignKey("cont_partite.id", ondelete="CASCADE"), nullable=False, index=True)
    soggetto_id = Column(Integer, ForeignKey("anag_soggetti_anagrafici.id", ondelete="RESTRICT"), nullable=False,
                         index=True)
    ruolo = Column(String(50), nullable=False)
    numeratore = Column(Integer, nullable=False)
    denominatore = Column(Integer, nullable=False)
    importo = Column(Numeric(12, 2), nullable=False)
    manuale = Column(Boolean, nullable=False, default=False, server_default="false")
