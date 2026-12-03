"""add users.status for pending/approved/rejected accounts

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-02 13:12:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('status', sa.String(length=20), nullable=False, server_default='active'))


def downgrade() -> None:
    op.drop_column('users', 'status')
