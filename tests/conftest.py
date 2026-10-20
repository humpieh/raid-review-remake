"""Shared test fixtures.

Uses an in-memory SQLite database so tests never touch the real local database.
"""
import os

# Override DATABASE_URL before any app code imports config
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("WCL_CLIENT_ID", "test_id")
os.environ.setdefault("WCL_CLIENT_SECRET", "test_secret")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models import Base


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
