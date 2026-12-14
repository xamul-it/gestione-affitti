"""cont_partite.dati_origine_diversi: the module proposes other data (beni, dates, description...)
for a partita already paid in part or edited by hand; nothing is overwritten until accepted.

Final review of docs/superpowers/plans/2026-12-14-contabilita-fase1a.md. Additive. Downgrade is the backup.
"""
from alembic import context, op
from sqlalchemy import text

revision = "2026121403_dati_origine_diversi"
down_revision = "2026121402_scadenza_propria"
branch_labels = None
depends_on = None

target_schema = "tenant"


def upgrade():
    schema = context.get_x_argument(as_dictionary=True).get("schema")
    if not schema or schema == "public":
        return
    op.execute(text("ALTER TABLE cont_partite ADD COLUMN IF NOT EXISTS dati_origine_diversi BOOLEAN NOT NULL DEFAULT false"))


def downgrade():
    raise NotImplementedError("Restore from the backup taken before the migration")
