"""Make audit_logs append-only and protect payment allocations from edits.

Revision ID: 0002_audit_immutability
Revises: d9f18cf183cc
"""
from alembic import op

revision = "0002_audit_immutability"
down_revision = "d9f18cf183cc"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE OR REPLACE FUNCTION tos_block_mutation() RETURNS trigger AS $$
    BEGIN
      RAISE EXCEPTION '% is append-only (% blocked)', TG_TABLE_NAME, TG_OP;
    END; $$ LANGUAGE plpgsql;
    """)
    op.execute("CREATE TRIGGER audit_logs_immutable BEFORE UPDATE OR DELETE ON audit_logs "
               "FOR EACH ROW EXECUTE FUNCTION tos_block_mutation();")
    op.execute("CREATE TRIGGER payment_allocations_immutable BEFORE UPDATE OR DELETE ON payment_allocations "
               "FOR EACH ROW EXECUTE FUNCTION tos_block_mutation();")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS payment_allocations_immutable ON payment_allocations")
    op.execute("DROP TRIGGER IF EXISTS audit_logs_immutable ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS tos_block_mutation()")
