"""QA-only website conversation capabilities and optional contact consent."""
import sqlalchemy as sa
from alembic import op

revision = "20261220_0008"
down_revision = "20261104_0007"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "web_chat_threads",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("inquiry_id", sa.BigInteger(), sa.ForeignKey("inquiries.id", ondelete="SET NULL"), unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("telegram_code_hash", sa.String(64)),
        sa.Column("telegram_code_expires_at", sa.DateTime(timezone=True)),
        sa.Column("whatsapp_phone", sa.String(16)),
        sa.Column("whatsapp_consented_at", sa.DateTime(timezone=True)),
        sa.Column("whatsapp_reference", sa.String(22), unique=True),
        if_not_exists=True,
    )
    op.create_index("ix_web_chat_threads_token_hash", "web_chat_threads", ["token_hash"], unique=True, if_not_exists=True)
    op.create_index("ix_web_chat_threads_expires_at", "web_chat_threads", ["expires_at"], if_not_exists=True)
    op.create_index("ix_web_chat_threads_telegram_code_hash", "web_chat_threads", ["telegram_code_hash"], unique=True, if_not_exists=True)


def downgrade():
    op.drop_table("web_chat_threads")
