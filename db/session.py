"""
Database engine and session management.
"""

import os
from pathlib import Path
from typing import Generator
from src.runtime_config import database_url
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = (PROJECT_ROOT / "transferpred.db").resolve().as_posix()

DATABASE_URL = database_url() or f'sqlite:///{DEFAULT_DB_PATH}'

connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False

pool_options = {} if DATABASE_URL.startswith("sqlite") else {"pool_size": 5, "max_overflow": 0, "pool_timeout": 10}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True, **pool_options)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db() -> Generator:
    """FastAPI dependency yielding a SQLAlchemy database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
