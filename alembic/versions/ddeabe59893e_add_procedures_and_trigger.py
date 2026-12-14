"""add_procedures_and_trigger

Revision ID: ddeabe59893e
Revises: 0bede0ae607e
Create Date: 2026-12-14 19:58:54.921730

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ddeabe59893e'
down_revision: Union[str, Sequence[str], None] = '0bede0ae607e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TRIGGER trg_dogs_before_update
        BEFORE UPDATE ON dogs
        FOR EACH ROW
        BEGIN
            IF NEW.father_id = NEW.id OR NEW.mother_id = NEW.id THEN
                SIGNAL SQLSTATE '45000'
                    SET MESSAGE_TEXT = 'Dog cannot be its own parent';
            END IF;
        END
        """
    )

    op.execute(
        """
        CREATE PROCEDURE get_pedigree(IN p_dog_id INT, IN p_max_depth INT)
        BEGIN
            WITH RECURSIVE pedigree AS (
                SELECT
                    id, full_name, nickname, sex, birth_date, photo_url,
                    breed_id, father_id, mother_id, created_by,
                    0 AS generation
                FROM dogs
                WHERE id = p_dog_id

                UNION ALL

                SELECT
                    parent.id, parent.full_name, parent.nickname, parent.sex,
                    parent.birth_date, parent.photo_url, parent.breed_id,
                    parent.father_id, parent.mother_id, parent.created_by,
                    p.generation + 1 AS generation
                FROM dogs parent
                INNER JOIN pedigree p
                    ON parent.id = p.father_id OR parent.id = p.mother_id
                WHERE p.generation < p_max_depth
            )
            SELECT DISTINCT
                id, full_name, nickname, sex, birth_date, photo_url,
                breed_id, father_id, mother_id, created_by, generation
            FROM pedigree
            ORDER BY generation ASC, id ASC;
        END
        """
    )

    op.execute(
        """
        CREATE PROCEDURE delete_dog_safe(IN p_dog_id INT)
        BEGIN
            UPDATE dogs SET father_id = NULL WHERE father_id = p_dog_id;
            UPDATE dogs SET mother_id = NULL WHERE mother_id = p_dog_id;
            DELETE FROM dogs WHERE id = p_dog_id;
        END
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_dogs_before_update")
    op.execute("DROP PROCEDURE IF EXISTS delete_dog_safe")
    op.execute("DROP PROCEDURE IF EXISTS get_pedigree")

