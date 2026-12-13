"""Bind existing skills to evidence, preserve certificates, track renewal dispatches."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

LINKS = {
    "paper": "papers",
    "project": "practical_projects",
    "edition": "course_versions",
    "owner": "users",
}


def upgrade():
    op.add_column(
        "skills", sa.Column("category", sa.String(160), nullable=False, server_default="通用")
    )
    op.add_column("skills", sa.Column("days", sa.Integer(), nullable=False, server_default="365"))
    for field, table in LINKS.items():
        # An inline nullable reference avoids rebuilding skills under existing foreign keys on SQLite.
        op.execute(f"ALTER TABLE skills ADD COLUMN {field} INTEGER REFERENCES {table}(id)")
        op.create_index("ix_skills_" + field, "skills", [field])
    # 0001 allowed duplicate titles. Keep every title, level and reference unchanged.
    op.execute(
        "UPDATE skills SET category = '历史分类 · ' || CAST(id AS VARCHAR) "
        "WHERE id NOT IN (SELECT min(id) FROM skills GROUP BY title)"
    )
    op.create_index("skill_category_title", "skills", ["category", "title"], unique=True)
    for field in ("issuer", "reason"):
        op.add_column("certificates", sa.Column(field, sa.Text(), nullable=False, server_default=""))
    op.add_column("certificates", sa.Column("revoked", sa.Float()))
    op.create_table(
        "renewals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created", sa.Float(), nullable=False),
        sa.Column(
            "certificate",
            sa.Integer(),
            sa.ForeignKey("certificates.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "enrollment",
            sa.Integer(),
            sa.ForeignKey("enrollments.id", ondelete="RESTRICT"),
            unique=True,
        ),
        sa.Column("warned", sa.Float()),
        sa.Column("expired", sa.Float()),
    )
    for field in ("certificate", "enrollment", "created"):
        op.create_index("ix_renewals_" + field, "renewals", [field])


def downgrade():
    op.drop_table("renewals")
    for field in ("issuer", "reason", "revoked"):
        op.drop_column("certificates", field)
    op.drop_index("skill_category_title", table_name="skills")
    for field in LINKS:
        op.drop_index("ix_skills_" + field, table_name="skills")
        op.drop_column("skills", field)
    op.drop_column("skills", "category")
    op.drop_column("skills", "days")
