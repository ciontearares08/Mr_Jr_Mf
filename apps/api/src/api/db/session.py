import os
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

DATABASE_URL = os.environ["DATABASE_URL"]

# Connections each process may hold: DB_POOL_SIZE kept open, plus up to
# DB_MAX_OVERFLOW more under load. The defaults are SQLAlchemy's (5 + 10). The
# cloud's smallest Cloud SQL machine allows about 25 connections for all
# processes together, so deploy/gcp/deploy.sh sets lower values there.
DB_POOL_SIZE = int(os.environ.get("DB_POOL_SIZE", "5"))
DB_MAX_OVERFLOW = int(os.environ.get("DB_MAX_OVERFLOW", "10"))

engine = create_engine(
    DATABASE_URL, pool_size=DB_POOL_SIZE, max_overflow=DB_MAX_OVERFLOW
)

session_local = sessionmaker(bind=engine)


def get_db() -> Generator[Session]:
    with session_local() as session:
        yield session
