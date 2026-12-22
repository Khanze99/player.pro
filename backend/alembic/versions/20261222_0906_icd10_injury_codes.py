"""icd10 injury codes

Revision ID: 96d05135923d
Revises: 10e397f1f116
Create Date: 2026-12-22 09:06:01.162956

"""

import csv
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "96d05135923d"
down_revision: str | None = "10e397f1f116"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    catalog = op.create_table(
        "icd10_injury_codes",
        sa.Column("code", sa.String(6), primary_key=True),
        sa.Column("title", sa.String(255), nullable=False),
    )
    # ФРНСИ 1.2.643.5.1.13.13.11.1005, версия 2.27, раздел XIX.
    path = Path(__file__).resolve().parents[1] / "data" / "icd10_injuries_2_27.csv"
    with path.open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    if len(rows) != 1742:
        raise ValueError("Неполный справочник травм МКБ-10")
    op.bulk_insert(catalog, rows)
    op.add_column("availability_changes", sa.Column("icd10_code", sa.String(6), nullable=True))
    op.create_foreign_key(
        "fk_availability_icd10", "availability_changes", "icd10_injury_codes", ["icd10_code"], ["code"]
    )
    op.create_check_constraint(
        "chk_availability_icd10",
        "availability_changes",
        "icd10_code IS NULL OR (direction = 'medical' AND actor_role = 'medic')",
    )


def downgrade() -> None:
    op.drop_constraint("chk_availability_icd10", "availability_changes", type_="check")
    op.drop_constraint("fk_availability_icd10", "availability_changes", type_="foreignkey")
    op.drop_column("availability_changes", "icd10_code")
    op.drop_table("icd10_injury_codes")
