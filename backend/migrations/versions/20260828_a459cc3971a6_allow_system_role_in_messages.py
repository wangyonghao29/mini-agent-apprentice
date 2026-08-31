"""allow system role in messages

Revision ID: a459cc3971a6
Revises: 92cac214bc02
Create Date: 2026-08-28 06:53:33.984222

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a459cc3971a6"
down_revision: str | Sequence[str] | None = "92cac214bc02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """CHECK 约束不能原地改表达式,只能删旧建新。

    背景:中断/步数耗尽的终止补录以 role='system' 落库,
    旧约束只允许 user/assistant/tool,导致每次用户停止任务时
    补录写库违反约束、SSE 流异常中断(集成测试发现的真 bug)。
    alembic 检测不到约束表达式变化(autogenerate 产出为空),需手写。
    """
    op.drop_constraint("messages_role_check", "messages", type_="check")
    op.create_check_constraint(
        "messages_role_check",
        "messages",
        "role IN ('user', 'assistant', 'tool', 'system')",
    )


def downgrade() -> None:
    op.drop_constraint("messages_role_check", "messages", type_="check")
    op.create_check_constraint(
        "messages_role_check", "messages", "role IN ('user', 'assistant', 'tool')"
    )
