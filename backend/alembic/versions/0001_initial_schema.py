"""Create the seven TaskFlow tables.

Revision ID: 0001
Revises:
"""

from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_table(
        "boards",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("type", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_boards"),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_boards_owner_id_users", ondelete="RESTRICT"
        ),
        sa.CheckConstraint("type IN ('personal', 'shared')", name="ck_boards_type"),
    )
    op.create_index("ix_boards_owner_id", "boards", ["owner_id"])
    op.create_table(
        "board_members",
        sa.Column("board_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("board_id", "user_id", name="pk_board_members"),
        sa.ForeignKeyConstraint(
            ["board_id"], ["boards.id"], name="fk_board_members_board_id_boards", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_board_members_user_id_users", ondelete="RESTRICT"
        ),
    )
    op.create_index("ix_board_members_user_id", "board_members", ["user_id"])
    op.create_table(
        "columns",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("board_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_columns"),
        sa.ForeignKeyConstraint(
            ["board_id"], ["boards.id"], name="fk_columns_board_id_boards", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("board_id", "id", name="uq_columns_board_id_id"),
        sa.CheckConstraint("position >= 0", name="ck_columns_position"),
    )
    op.create_index("ix_columns_board_id_position", "columns", ["board_id", "position"])
    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("assignee_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("priority", sa.String(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("is_inbox", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_tasks"),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_tasks_created_by_users", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["assignee_id"], ["users.id"], name="fk_tasks_assignee_id_users", ondelete="RESTRICT"
        ),
        sa.CheckConstraint("priority IN ('low', 'medium', 'high')", name="ck_tasks_priority"),
    )
    op.create_index("ix_tasks_created_by_is_inbox", "tasks", ["created_by", "is_inbox"])
    op.create_index("ix_tasks_assignee_id", "tasks", ["assignee_id"])
    op.create_table(
        "task_placements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("board_id", sa.Uuid(), nullable=False),
        sa.Column("column_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_task_placements"),
        sa.ForeignKeyConstraint(
            ["task_id"], ["tasks.id"], name="fk_task_placements_task_id_tasks", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["board_id"], ["boards.id"], name="fk_task_placements_board_id_boards", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["board_id", "column_id"],
            ["columns.board_id", "columns.id"],
            name="fk_task_placements_board_id_column_id_columns",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("task_id", "board_id", name="uq_task_placements_task_id_board_id"),
        sa.CheckConstraint("position >= 0", name="ck_task_placements_position"),
    )
    op.create_index("ix_task_placements_column_id_position", "task_placements", ["column_id", "position"])
    op.create_index("ix_task_placements_board_id", "task_placements", ["board_id"])
    op.create_table(
        "api_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_api_tokens"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_api_tokens_user_id_users", ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("token_hash", name="uq_api_tokens_token_hash"),
    )
    op.create_index(
        "uq_api_tokens_active_user_id",
        "api_tokens",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_table("api_tokens")
    op.drop_table("task_placements")
    op.drop_table("tasks")
    op.drop_table("columns")
    op.drop_table("board_members")
    op.drop_table("boards")
    op.drop_table("users")
