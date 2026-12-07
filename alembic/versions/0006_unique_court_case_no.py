"""add unique constraint on (court, case_no)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-07 14:05:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    dups = conn.execute(
        sa.text("SELECT court, case_no, COUNT(*) AS cnt FROM cases GROUP BY court, case_no HAVING COUNT(*) > 1")
    ).fetchall()
    if dups:
        formatted = ", ".join(f"({r[0]!r}, {r[1]!r} x{r[2]})" for r in dups)
        raise RuntimeError(f"Cannot add unique constraint: duplicate (court, case_no) rows exist: {formatted}")
    op.create_unique_constraint("uq_cases_court_case_no", "cases", ["court", "case_no"])


def downgrade() -> None:
    op.drop_constraint("uq_cases_court_case_no", "cases", type_="unique")
