from pathlib import Path

from alembic import command
from alembic.config import Config

from db.config import get_database_url

ROOT_DIR = Path(__file__).resolve().parents[1]


def upgrade_database(database_url: str | None = None) -> None:
    # разворачивает и обновляет схему БД до актуальной версии через Alembic
    alembic_cfg = Config(str(ROOT_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(ROOT_DIR / "alembic"))
    url = database_url or get_database_url()
    alembic_cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(alembic_cfg, "head")