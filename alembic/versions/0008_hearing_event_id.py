"""add hearings.event_id

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-07 17:05:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('hearings', sa.Column('event_id', sa.String(length=200), nullable=False, server_default=''))


def downgrade() -> None:
    op.drop_column('hearings', 'event_id')
