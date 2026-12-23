"""Current relational schema and club isolation; legacy records remain unassigned.

Revision ID: 002_club_isolation
"""
from alembic import op
import sqlalchemy as sa
from db.session import Base
import db.models

revision = '002_club_isolation'
down_revision = '001_initial_players_schema'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    # Revision 001 used a legacy lowercase players table. Preserve it and create
    # the current relational tables for fresh/legacy installations.
    Base.metadata.create_all(bind=bind)
    for table in ['User', 'TransferPrediction']:
        columns = {col['name'] for col in sa.inspect(bind).get_columns(table)}
        if 'club_id' not in columns:
            with op.batch_alter_table(table) as batch:
                batch.add_column(sa.Column('club_id', sa.Integer(), nullable=True))
                batch.create_foreign_key(f'fk_{table}_club', 'Club', ['club_id'], ['club_id'])
                batch.create_index(f'ix_{table}_club_id', ['club_id'])


def downgrade():
    raise RuntimeError('Club isolation cannot be removed automatically; restore a reviewed backup.')
