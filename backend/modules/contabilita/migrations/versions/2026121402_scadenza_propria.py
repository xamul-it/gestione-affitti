"""cont_partite.scadenza_propria: the module owns the reminder of the obligation, the partita makes none.

docs/superpowers/plans/2026-12-14-contabilita-fase1a.md, task 7. Additive. Downgrade is the backup.
"""
from alembic import context, op
from sqlalchemy import text

revision = "2026121402_scadenza_propria"
down_revision = "2026121401_tabelle_contabilita"
branch_labels = None
depends_on = None

target_schema = "tenant"


def upgrade():
    schema = context.get_x_argument(as_dictionary=True).get("schema")
    if not schema or schema == "public":
        return
    op.execute(text("ALTER TABLE cont_partite ADD COLUMN IF NOT EXISTS scadenza_propria BOOLEAN NOT NULL DEFAULT false"))


def downgrade():
    raise NotImplementedError("Restore from the backup taken before the migration")
