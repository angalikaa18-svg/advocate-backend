"""add client role, users.client_id, and client_invites

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-02 12:45:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('client_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_users_client_id'), 'users', ['client_id'], unique=False)
    op.create_foreign_key('fk_users_client_id_clients', 'users', 'clients', ['client_id'], ['id'], ondelete='SET NULL')

    op.create_table(
        'client_invites',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('client_id', sa.Integer(), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['client_id'], ['clients.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_client_invites_client_id'), 'client_invites', ['client_id'], unique=False)
    op.create_index(op.f('ix_client_invites_email'), 'client_invites', ['email'], unique=False)
    op.create_index(op.f('ix_client_invites_token_hash'), 'client_invites', ['token_hash'], unique=True)


def downgrade() -> None:
    op.drop_index(op.f('ix_client_invites_token_hash'), table_name='client_invites')
    op.drop_index(op.f('ix_client_invites_email'), table_name='client_invites')
    op.drop_index(op.f('ix_client_invites_client_id'), table_name='client_invites')
    op.drop_table('client_invites')
    op.drop_constraint('fk_users_client_id_clients', 'users', type_='foreignkey')
    op.drop_index(op.f('ix_users_client_id'), table_name='users')
    op.drop_column('users', 'client_id')
