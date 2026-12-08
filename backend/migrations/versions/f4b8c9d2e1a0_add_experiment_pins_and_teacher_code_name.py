"""Add experiment_participant_pins table and name to teacher_access_codes

Revision ID: f4b8c9d2e1a0
Revises: 0e50bf2990ea
Create Date: 2026-12-07 23:55:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'f4b8c9d2e1a0'
down_revision = '0e50bf2990ea'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table('teacher_access_codes'):
        existing_cols = [c['name'] for c in inspector.get_columns('teacher_access_codes')]
        if 'name' not in existing_cols:
            with op.batch_alter_table('teacher_access_codes', schema=None) as batch_op:
                batch_op.add_column(sa.Column('name', sa.String(length=100), nullable=True))

    if not inspector.has_table('experiment_participant_pins'):
        op.create_table(
            'experiment_participant_pins',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('pin', sa.String(length=10), nullable=False),
            sa.Column('participant_code', sa.String(length=30), nullable=False),
            sa.Column('stratum', sa.String(length=40), nullable=True),
            sa.Column('name', sa.String(length=120), nullable=False),
            sa.Column('email', sa.String(length=120), nullable=False),
            sa.Column('llm_scenario', sa.String(length=5), nullable=False, server_default='A'),
            sa.Column('portal_scenario', sa.String(length=5), nullable=False, server_default='B'),
            sa.Column('first_condition', sa.String(length=20), nullable=False, server_default='PORTAL'),
            sa.Column('max_turns', sa.Integer(), nullable=False, server_default='4'),
            sa.Column('turns_used', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('status', sa.String(length=20), nullable=False, server_default='ACTIVE'),
            sa.Column('email_sent', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('session_data', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('first_accessed_at', sa.DateTime(), nullable=True),
            sa.Column('completed_at', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('pin')
        )
        with op.batch_alter_table('experiment_participant_pins', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_experiment_participant_pins_email'), ['email'], unique=False)
            batch_op.create_index(batch_op.f('ix_experiment_participant_pins_participant_code'), ['participant_code'], unique=False)
            batch_op.create_index(batch_op.f('ix_experiment_participant_pins_pin'), ['pin'], unique=True)


def downgrade():
    with op.batch_alter_table('experiment_participant_pins', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_experiment_participant_pins_pin'))
        batch_op.drop_index(batch_op.f('ix_experiment_participant_pins_participant_code'))
        batch_op.drop_index(batch_op.f('ix_experiment_participant_pins_email'))

    op.drop_table('experiment_participant_pins')

    with op.batch_alter_table('teacher_access_codes', schema=None) as batch_op:
        batch_op.drop_column('name')
