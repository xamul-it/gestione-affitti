"""Tables of the contabilita module, phase 1a (voci, conti, partite, quote, movimenti, abbinamenti).

docs/superpowers/plans/2026-12-14-contabilita-fase1a.md, task 2. Tenant schemas only.
Downgrade is the backup.
"""
from alembic import context, op
from sqlalchemy import text

revision = "2026121401_tabelle_contabilita"
down_revision = None
branch_labels = None
depends_on = None

target_schema = "tenant"

DDL = """
CREATE TABLE IF NOT EXISTS cont_voci (
    codice      VARCHAR(50)  PRIMARY KEY,
    nome        VARCHAR(150) NOT NULL,
    tipo        VARCHAR(10)  NOT NULL CONSTRAINT cont_voci_tipo_check CHECK (tipo IN ('COSTO', 'RICAVO')),
    natura      VARCHAR(30)  NOT NULL,
    modulo      VARCHAR(100),
    attivo      BOOLEAN      NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS cont_conti (
    id                   SERIAL PRIMARY KEY,
    nome                 VARCHAR(150)  NOT NULL,
    tipo                 VARCHAR(10)   NOT NULL DEFAULT 'BANCA'
                         CONSTRAINT cont_conti_tipo_check CHECK (tipo IN ('BANCA', 'CASSA', 'CARTA', 'ALTRO')),
    iban                 VARCHAR(34),
    banca                VARCHAR(150),
    saldo_iniziale       NUMERIC(12,2) NOT NULL DEFAULT 0,
    data_saldo_iniziale  DATE,
    tecnico              BOOLEAN       NOT NULL DEFAULT false,
    attivo               BOOLEAN       NOT NULL DEFAULT true,
    note                 TEXT,
    created_at           TIMESTAMPTZ   NOT NULL DEFAULT now(),
    updated_at           TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_cont_conti_id ON cont_conti (id);

CREATE TABLE IF NOT EXISTS cont_conti_intestatari (
    conto_id     INTEGER NOT NULL REFERENCES cont_conti(id) ON DELETE CASCADE,
    soggetto_id  INTEGER NOT NULL REFERENCES anag_soggetti_anagrafici(id) ON DELETE RESTRICT,
    numeratore   INTEGER NOT NULL,
    denominatore INTEGER NOT NULL,
    PRIMARY KEY (conto_id, soggetto_id)
);

CREATE TABLE IF NOT EXISTS cont_partite (
    id                       SERIAL PRIMARY KEY,
    direzione                VARCHAR(10)   NOT NULL
                             CONSTRAINT cont_partite_direzione_check CHECK (direzione IN ('ENTRATA', 'USCITA')),
    voce_codice              VARCHAR(50)   NOT NULL REFERENCES cont_voci(codice) ON DELETE RESTRICT,
    descrizione              VARCHAR(300)  NOT NULL,
    importo                  NUMERIC(12,2) NOT NULL CONSTRAINT cont_partite_importo_check CHECK (importo >= 0),
    data_scadenza            DATE,
    competenza_dal           DATE,
    competenza_al            DATE,
    controparte_soggetto_id  INTEGER REFERENCES anag_soggetti_anagrafici(id) ON DELETE SET NULL,
    controparte_testo        VARCHAR(200),
    origine                  VARCHAR(10)   NOT NULL DEFAULT 'MANUALE'
                             CONSTRAINT cont_partite_origine_check CHECK (origine IN ('MANUALE', 'MODULO')),
    chiave_origine           VARCHAR(200)  UNIQUE,
    link_origine             VARCHAR(300),
    modificata_a_mano        BOOLEAN       NOT NULL DEFAULT false,
    differenza_origine       NUMERIC(12,2),
    annullata                BOOLEAN       NOT NULL DEFAULT false,
    stato                    VARCHAR(10)   NOT NULL DEFAULT 'APERTA'
                             CONSTRAINT cont_partite_stato_check
                             CHECK (stato IN ('APERTA', 'PARZIALE', 'PAGATA', 'ANNULLATA')),
    quote_da_completare      BOOLEAN       NOT NULL DEFAULT false,
    scadenza_id              INTEGER REFERENCES core_scadenze(id) ON DELETE SET NULL,
    documento_id             INTEGER,
    note                     TEXT,
    created_by               INTEGER,
    created_at               TIMESTAMPTZ   NOT NULL DEFAULT now(),
    updated_at               TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_cont_partite_id ON cont_partite (id);
CREATE INDEX IF NOT EXISTS ix_cont_partite_voce_codice ON cont_partite (voce_codice);
CREATE INDEX IF NOT EXISTS ix_cont_partite_data_scadenza ON cont_partite (data_scadenza);
CREATE INDEX IF NOT EXISTS ix_cont_partite_stato ON cont_partite (stato);

CREATE TABLE IF NOT EXISTS cont_partite_beni (
    partita_id  INTEGER       NOT NULL REFERENCES cont_partite(id) ON DELETE CASCADE,
    bene_id     INTEGER       NOT NULL REFERENCES immo_beni(id) ON DELETE RESTRICT,
    importo     NUMERIC(12,2) NOT NULL CONSTRAINT cont_partite_beni_importo_check CHECK (importo >= 0),
    PRIMARY KEY (partita_id, bene_id)
);
CREATE INDEX IF NOT EXISTS ix_cont_partite_beni_bene_id ON cont_partite_beni (bene_id);

CREATE TABLE IF NOT EXISTS cont_partite_quote (
    id            SERIAL PRIMARY KEY,
    partita_id    INTEGER       NOT NULL REFERENCES cont_partite(id) ON DELETE CASCADE,
    soggetto_id   INTEGER       NOT NULL REFERENCES anag_soggetti_anagrafici(id) ON DELETE RESTRICT,
    ruolo         VARCHAR(50)   NOT NULL,
    numeratore    INTEGER       NOT NULL,
    denominatore  INTEGER       NOT NULL,
    importo       NUMERIC(12,2) NOT NULL CONSTRAINT cont_partite_quote_importo_check CHECK (importo >= 0),
    manuale       BOOLEAN       NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS ix_cont_partite_quote_id ON cont_partite_quote (id);
CREATE INDEX IF NOT EXISTS ix_cont_partite_quote_partita_id ON cont_partite_quote (partita_id);
CREATE INDEX IF NOT EXISTS ix_cont_partite_quote_soggetto_id ON cont_partite_quote (soggetto_id);

CREATE TABLE IF NOT EXISTS cont_movimenti (
    id                 SERIAL PRIMARY KEY,
    conto_id           INTEGER       NOT NULL REFERENCES cont_conti(id) ON DELETE RESTRICT,
    data               DATE          NOT NULL,
    importo            NUMERIC(12,2) NOT NULL,
    descrizione        VARCHAR(300)  NOT NULL,
    controparte_testo  VARCHAR(200),
    origine            VARCHAR(10)   NOT NULL DEFAULT 'MANUALE'
                       CONSTRAINT cont_movimenti_origine_check CHECK (origine IN ('MANUALE', 'IMPORT')),
    note               TEXT,
    created_by         INTEGER,
    created_at         TIMESTAMPTZ   NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_cont_movimenti_id ON cont_movimenti (id);
CREATE INDEX IF NOT EXISTS ix_cont_movimenti_conto_id ON cont_movimenti (conto_id);
CREATE INDEX IF NOT EXISTS ix_cont_movimenti_data ON cont_movimenti (data);

CREATE TABLE IF NOT EXISTS cont_abbinamenti (
    id            SERIAL PRIMARY KEY,
    movimento_id  INTEGER       NOT NULL REFERENCES cont_movimenti(id) ON DELETE CASCADE,
    partita_id    INTEGER       NOT NULL REFERENCES cont_partite(id) ON DELETE RESTRICT,
    importo       NUMERIC(12,2) NOT NULL CONSTRAINT cont_abbinamenti_importo_check CHECK (importo > 0),
    created_by    INTEGER,
    created_at    TIMESTAMPTZ   NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_cont_abbinamenti_id ON cont_abbinamenti (id);
CREATE INDEX IF NOT EXISTS ix_cont_abbinamenti_movimento_id ON cont_abbinamenti (movimento_id);
CREATE INDEX IF NOT EXISTS ix_cont_abbinamenti_partita_id ON cont_abbinamenti (partita_id);
"""


def upgrade():
    schema = context.get_x_argument(as_dictionary=True).get("schema")
    if not schema or schema == "public":
        return
    op.execute(text(DDL))


def downgrade():
    raise NotImplementedError("Restore from the backup taken before the migration")
