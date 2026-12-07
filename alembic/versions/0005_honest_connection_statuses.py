"""add connections.last_success_at, last_error, and seed 7 default connections

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-07 12:52:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

DEFAULTS = [
    ("eCourts services", "CNR and case status lookups from the national portal."),
    ("Madras High Court website", "Daily cause lists, advance lists and orders."),
    ("WhatsApp reminders", "Send hearing reminders to clients and juniors."),
    ("Email notifications", "Daily digest and alert emails."),
    ("SMS alerts", "Text alerts for date changes."),
    ("Google Calendar", "Two-way sync of hearing dates."),
    ("Cloud storage", "Store petitions, orders and annexures."),
]


def upgrade() -> None:
    op.alter_column('connections', 'status', type_=sa.String(length=30))
    op.add_column('connections', sa.Column('last_success_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('connections', sa.Column('last_error', sa.Text(), nullable=False, server_default=''))

    conn = op.get_bind()
    for name, desc in DEFAULTS:
        conn.execute(
            sa.text(
                "INSERT INTO connections (name, description, status, last_error, config_encrypted) "
                "SELECT :name, :desc, 'Not connected', '', '' "
                "WHERE NOT EXISTS (SELECT 1 FROM connections WHERE name = :name)"
            ),
            {"name": name, "desc": desc},
        )


def downgrade() -> None:
    op.drop_column('connections', 'last_error')
    op.drop_column('connections', 'last_success_at')
    op.alter_column('connections', 'status', type_=sa.String(length=20))
