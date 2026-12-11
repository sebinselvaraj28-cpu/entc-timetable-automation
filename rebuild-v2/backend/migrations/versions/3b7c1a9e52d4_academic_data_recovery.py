"""academic_data_recovery

Adds the columns and tables needed to hold the verified Term-II academic data
(load-sheet provenance, approved corrections, curriculum hours, batch/subject links).

Revision ID: 3b7c1a9e52d4
Revises: 284294a37523
Create Date: 2026-12-10 22:00:00
"""
from __future__ import annotations

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "3b7c1a9e52d4"
down_revision: Union[str, None] = "284294a37523"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "load_sheet_uploads",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("source_type", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("summary_json", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("uploaded_by", sa.String(length=60), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["term_id"], ["academic_terms.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("load_sheet_uploads") as b:
        b.create_index("ix_load_sheet_uploads_term", ["term_id"], unique=False)

    op.create_table(
        "load_sheet_rows",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("upload_id", sa.Integer(), nullable=False),
        sa.Column("row_index", sa.Integer(), nullable=False),
        sa.Column("sr_no", sa.Integer(), nullable=True),
        sa.Column("faculty_id", sa.Integer(), nullable=True),
        sa.Column("raw_faculty_code", sa.String(length=24), nullable=False),
        sa.Column("raw_faculty_name", sa.String(length=120), nullable=False),
        sa.Column("raw_division_text", sa.String(length=80), nullable=False),
        sa.Column("raw_subject_name", sa.String(length=160), nullable=False),
        sa.Column("raw_th_hours", sa.Integer(), nullable=True),
        sa.Column("raw_pr_hours", sa.Integer(), nullable=True),
        sa.Column("raw_total_hours", sa.Integer(), nullable=True),
        sa.Column("raw_proj_sem_hours", sa.Integer(), nullable=True),
        sa.Column("raw_teaching_load", sa.Integer(), nullable=True),
        sa.Column("raw_grand_total", sa.Integer(), nullable=True),
        sa.Column("is_immutable", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["upload_id"], ["load_sheet_uploads.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["faculty_id"], ["faculty.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("upload_id", "row_index", name="uq_load_row_upload_index"),
    )
    with op.batch_alter_table("load_sheet_rows") as b:
        b.create_index("ix_load_sheet_rows_faculty", ["faculty_id"], unique=False)

    op.create_table(
        "data_corrections",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("load_row_id", sa.Integer(), nullable=True),
        sa.Column("ref_key", sa.String(length=40), nullable=False),
        sa.Column("correction_type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("raw_summary", sa.Text(), nullable=False),
        sa.Column("interpreted_summary", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("approved_by", sa.String(length=60), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["term_id"], ["academic_terms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["load_row_id"], ["load_sheet_rows.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("data_corrections") as b:
        b.create_index("ix_data_corrections_status", ["status"], unique=False)

    with op.batch_alter_table("divisions") as b:
        b.add_column(sa.Column("student_count", sa.Integer(), nullable=True))
        b.add_column(sa.Column("is_combined", sa.Boolean(), nullable=False, server_default=sa.false()))

    with op.batch_alter_table("batch_groups") as b:
        b.add_column(sa.Column("subject_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("is_provisional", sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("notes", sa.Text(), nullable=False, server_default=""))
        b.create_foreign_key("fk_batch_groups_subject", "subjects", ["subject_id"], ["id"], ondelete="SET NULL")

    with op.batch_alter_table("faculty") as b:
        b.add_column(sa.Column("sr_no", sa.Integer(), nullable=True))
        b.add_column(sa.Column("project_seminar_hours", sa.Integer(), nullable=True))
        b.add_column(sa.Column("reported_teaching_hours", sa.Integer(), nullable=True))
        b.add_column(sa.Column("reported_total_hours", sa.Integer(), nullable=True))

    with op.batch_alter_table("subjects") as b:
        b.add_column(sa.Column("year_level", sa.String(length=16), nullable=False, server_default=""))
        b.add_column(sa.Column("category", sa.String(length=24), nullable=False, server_default=""))
        b.add_column(sa.Column("syllabus_th_hours", sa.Integer(), nullable=True))
        b.add_column(sa.Column("syllabus_pr_hours", sa.Integer(), nullable=True))
        b.add_column(sa.Column("syllabus_tut_hours", sa.Integer(), nullable=True))
        b.add_column(sa.Column("notes", sa.Text(), nullable=False, server_default=""))

    with op.batch_alter_table("academic_loads") as b:
        b.add_column(sa.Column("secondary_faculty_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("display_faculty_code", sa.String(length=40), nullable=False, server_default=""))
        b.add_column(sa.Column("attribution_status", sa.String(length=24), nullable=False, server_default="CONFIRMED"))
        b.add_column(sa.Column("is_provisional", sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("priority_tier", sa.Integer(), nullable=False, server_default="1"))
        b.add_column(sa.Column("syllabus_hours", sa.Integer(), nullable=True))
        b.add_column(sa.Column("syllabus_diff_note", sa.Text(), nullable=False, server_default=""))
        b.add_column(sa.Column("faculty_workload_hours", sa.Integer(), nullable=True))
        b.add_column(sa.Column("load_row_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("correction_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_loads_secondary_faculty", "faculty", ["secondary_faculty_id"], ["id"], ondelete="SET NULL")
        b.create_foreign_key("fk_loads_load_row", "load_sheet_rows", ["load_row_id"], ["id"], ondelete="SET NULL")
        b.create_foreign_key("fk_loads_correction", "data_corrections", ["correction_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("academic_loads") as b:
        b.drop_constraint("fk_loads_correction", type_="foreignkey")
        b.drop_constraint("fk_loads_load_row", type_="foreignkey")
        b.drop_constraint("fk_loads_secondary_faculty", type_="foreignkey")
        for c in ("correction_id", "load_row_id", "faculty_workload_hours", "syllabus_diff_note", "syllabus_hours",
                  "priority_tier", "is_provisional", "attribution_status", "display_faculty_code", "secondary_faculty_id"):
            b.drop_column(c)
    with op.batch_alter_table("subjects") as b:
        for c in ("notes", "syllabus_tut_hours", "syllabus_pr_hours", "syllabus_th_hours", "category", "year_level"):
            b.drop_column(c)
    with op.batch_alter_table("faculty") as b:
        for c in ("reported_total_hours", "reported_teaching_hours", "project_seminar_hours", "sr_no"):
            b.drop_column(c)
    with op.batch_alter_table("batch_groups") as b:
        b.drop_constraint("fk_batch_groups_subject", type_="foreignkey")
        for c in ("notes", "is_provisional", "subject_id"):
            b.drop_column(c)
    with op.batch_alter_table("divisions") as b:
        b.drop_column("is_combined")
        b.drop_column("student_count")
    op.drop_table("data_corrections")
    op.drop_table("load_sheet_rows")
    op.drop_table("load_sheet_uploads")
