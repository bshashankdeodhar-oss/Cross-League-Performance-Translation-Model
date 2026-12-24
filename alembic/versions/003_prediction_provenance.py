"""Persist serving release, source season, and exact prediction payload."""
from alembic import op
import sqlalchemy as sa

revision = '003_prediction_provenance'
down_revision = '002_club_isolation'
branch_labels = None
depends_on = None


def upgrade():
    columns = {col['name'] for col in sa.inspect(op.get_bind()).get_columns('TransferPrediction')}
    with op.batch_alter_table('TransferPrediction') as batch:
        for name, kind in [('model_release_id', sa.String(100)), ('source_season', sa.String(9)), ('prediction_payload', sa.Text())]:
            if name not in columns:
                batch.add_column(sa.Column(name, kind, nullable=True))


def downgrade():
    raise RuntimeError('Prediction provenance must be preserved; restore a reviewed backup instead.')
