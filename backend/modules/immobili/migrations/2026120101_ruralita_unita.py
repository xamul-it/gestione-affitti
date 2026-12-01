"""Rurality annotation of a unit (issue #6): immo_unita_immobiliari.ruralita.

NULL (no annotation), ABITATIVA or STRUMENTALE, as read in the cadastre.
Additive: nothing is converted. Downgrade is the backup.
"""
from alembic import op, context
from sqlalchemy import text

revision = "2026120101_ruralita_unita"
down_revision = "2026112502_raggruppamenti"
branch_labels = None
depends_on = None

target_schema = "tenant"


def aggiungi_colonna(conn) -> None:
    conn.execute(text("ALTER TABLE immo_unita_immobiliari ADD COLUMN IF NOT EXISTS ruralita VARCHAR(20)"))


def upgrade():
    schema = context.get_x_argument(as_dictionary=True).get("schema")
    if not schema or schema == "public":
        return
    conn = op.get_bind()
    if not conn.execute(text("SELECT to_regclass('immo_unita_immobiliari') IS NOT NULL")).scalar():
        return
    aggiungi_colonna(conn)


def downgrade():
    raise NotImplementedError("Restore from the backup taken before the migration")
