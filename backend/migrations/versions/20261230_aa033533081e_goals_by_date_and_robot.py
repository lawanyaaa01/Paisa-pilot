"""Goals by date, the robot's board, AI tasks and reminders.

Revision ID: aa033533081e
Revises: e7d90a047af8
Create Date: 2026-12-30 21:12:33.321660
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "aa033533081e"
down_revision: str | None = "e7d90a047af8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


FILL_TARGET_DATES = """
    UPDATE goals SET target_date = CASE
        WHEN saved_paise >= target_paise THEN created_at::date
        WHEN monthly_contribution_paise > 0 THEN (
            current_date + make_interval(months => least(
                600,
                ceil((target_paise - saved_paise)::numeric / monthly_contribution_paise)
            )::int)
        )::date
        ELSE (current_date + interval '1 year')::date
    END
"""


def upgrade() -> None:
    op.create_table(
        "ai_tasks",
        sa.Column(
            "kind",
            sa.Enum(
                "message",
                "voice",
                "bill",
                "goal_explanation",
                "coach",
                name="aitaskkind",
                native_enum=False,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "queued",
                "running",
                "done",
                "failed",
                name="aitaskstatus",
                native_enum=False,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("request", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("attachment", sa.LargeBinary(), nullable=True),
        sa.Column("attachment_type", sa.String(length=50), nullable=True),
        sa.Column(
            "result", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True
        ),
        sa.Column("problem", sa.String(length=200), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_ai_tasks_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_tasks")),
    )
    op.create_index(
        "ix_ai_tasks_status_created_at", "ai_tasks", ["status", "created_at"], unique=False
    )
    op.create_index(op.f("ix_ai_tasks_user_id"), "ai_tasks", ["user_id"], unique=False)
    op.create_table(
        "no_spend_days",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_no_spend_days_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_no_spend_days")),
        sa.UniqueConstraint("user_id", "day", name=op.f("uq_no_spend_days_user_id")),
    )
    op.create_index(op.f("ix_no_spend_days_user_id"), "no_spend_days", ["user_id"], unique=False)
    op.create_table(
        "push_subscriptions",
        sa.Column("endpoint", sa.String(length=1000), nullable=False),
        sa.Column("public_key", sa.String(length=200), nullable=False),
        sa.Column("auth_secret", sa.String(length=100), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_push_subscriptions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_push_subscriptions")),
        sa.UniqueConstraint("endpoint", name=op.f("uq_push_subscriptions_endpoint")),
    )
    op.create_index(
        op.f("ix_push_subscriptions_user_id"), "push_subscriptions", ["user_id"], unique=False
    )
    op.create_table(
        "suggestions",
        sa.Column("goal_id", sa.Uuid(), nullable=True),
        sa.Column(
            "kind",
            sa.Enum(
                "trim_habit",
                "trim_category",
                "review_autopay",
                "feed_gullak",
                "fill_days",
                name="suggestionkind",
                native_enum=False,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "idea",
                "accepted",
                "done",
                "missed",
                "dismissed",
                name="suggestionstatus",
                native_enum=False,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("subject", sa.String(length=120), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("reason", sa.String(length=400), nullable=False),
        sa.Column("steps", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "written_by",
            sa.Enum("gemini", "template", name="writer", native_enum=False, length=32),
            nullable=False,
        ),
        sa.Column(
            "category",
            sa.Enum(
                "food",
                "groceries",
                "transport",
                "shopping",
                "entertainment",
                "bills",
                "health",
                "education",
                "travel",
                "personal_care",
                "gifts",
                "other",
                name="category",
                native_enum=False,
                length=32,
            ),
            nullable=True,
        ),
        sa.Column("baseline_paise", sa.BigInteger(), nullable=False),
        sa.Column("target_paise", sa.BigInteger(), nullable=False),
        sa.Column("days_sooner", sa.Integer(), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_on", sa.Date(), nullable=True),
        sa.Column("settled_on", sa.Date(), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["goal_id"], ["goals.id"], name=op.f("fk_suggestions_goal_id_goals"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_suggestions_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suggestions")),
    )
    op.create_index(op.f("ix_suggestions_user_id"), "suggestions", ["user_id"], unique=False)
    op.create_index(
        "ix_suggestions_user_id_status", "suggestions", ["user_id", "status"], unique=False
    )
    # Goals used to have a monthly amount. The date it would have finished on becomes the target.
    op.add_column("goals", sa.Column("target_date", sa.Date(), nullable=True))
    op.execute(FILL_TARGET_DATES)
    op.alter_column("goals", "target_date", nullable=False)
    op.add_column(
        "goals",
        sa.Column(
            "explanation", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True
        ),
    )
    op.add_column("goals", sa.Column("explanation_key", sa.String(length=64), nullable=True))
    op.drop_column("goals", "monthly_contribution_paise")
    op.add_column(
        "users",
        sa.Column(
            "protected_categories",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default='["bills", "health", "education"]',
        ),
    )
    op.alter_column("users", "protected_categories", server_default=None)
    op.add_column(
        "users", sa.Column("reminder_hour", sa.Integer(), nullable=True, server_default="21")
    )
    op.alter_column("users", "reminder_hour", server_default=None)
    op.create_check_constraint(
        op.f("ck_users_reminder_hour_range"), "users", "reminder_hour BETWEEN 0 AND 23"
    )
    op.execute(
        "UPDATE users SET tracking_started_on = created_at::date WHERE tracking_started_on IS NULL"
    )
    op.add_column("users", sa.Column("last_reminded_on", sa.Date(), nullable=True))
    op.add_column("users", sa.Column("last_coached_on", sa.Date(), nullable=True))
    op.alter_column("users", "tracking_started_on", existing_type=sa.DATE(), nullable=False)


def downgrade() -> None:
    op.alter_column("users", "tracking_started_on", existing_type=sa.DATE(), nullable=True)
    op.drop_column("users", "last_coached_on")
    op.drop_column("users", "last_reminded_on")
    op.drop_column("users", "reminder_hour")
    op.drop_column("users", "protected_categories")
    op.add_column(
        "goals",
        sa.Column(
            "monthly_contribution_paise", sa.BigInteger(), nullable=False, server_default="0"
        ),
    )
    op.alter_column("goals", "monthly_contribution_paise", server_default=None)
    op.create_check_constraint(
        op.f("ck_goals_contribution_not_negative"), "goals", "monthly_contribution_paise >= 0"
    )
    op.drop_column("goals", "explanation_key")
    op.drop_column("goals", "explanation")
    op.drop_column("goals", "target_date")
    op.drop_index("ix_suggestions_user_id_status", table_name="suggestions")
    op.drop_index(op.f("ix_suggestions_user_id"), table_name="suggestions")
    op.drop_table("suggestions")
    op.drop_index(op.f("ix_push_subscriptions_user_id"), table_name="push_subscriptions")
    op.drop_table("push_subscriptions")
    op.drop_index(op.f("ix_no_spend_days_user_id"), table_name="no_spend_days")
    op.drop_table("no_spend_days")
    op.drop_index(op.f("ix_ai_tasks_user_id"), table_name="ai_tasks")
    op.drop_index("ix_ai_tasks_status_created_at", table_name="ai_tasks")
    op.drop_table("ai_tasks")
