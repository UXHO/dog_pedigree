from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from db.config import get_database_url


class DatabaseManager:
    # уравляет пулом соединений и транзакционными сессиями

    def __init__(
        self,
        database_url: str | None = None,
        pool_size: int = 10,
        max_overflow: int = 20,
    ):
        self.database_url = database_url or get_database_url()
        self.engine: Engine = create_engine(  # создает движок и пул соеднинений(до 10 постоянных и до 20 времннных подкл к базе)
            self.database_url,
            pool_size=pool_size,
            max_overflow=max_overflow,
            pool_pre_ping=True,
            pool_recycle=1800,
        )
        self._session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        # берет свободное соединения из пула отдает его как сессию после работы коммит или откат роллбэк и возвр обратно
        # есои успех то COMMIT, при любой ошибке ROLLBACk
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def dispose(self) -> None:
        self.engine.dispose()
