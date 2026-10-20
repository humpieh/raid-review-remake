"""Shared test fixtures.

Uses an in-memory SQLite database so tests never touch the real local database.
"""
import os
import tempfile

# Before any app code imports config: throwaway data folder (WCL cache, token file)
# and an in-memory database, so tests never touch the real local app data.
os.environ["RAIDREVIEW_DATA_DIR"] = tempfile.mkdtemp(prefix="raidreview-tests-")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("WCL_CLIENT_ID", "test_id")
os.environ.setdefault("WCL_CLIENT_SECRET", "test_secret")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base


@pytest.fixture()
def db():
    # StaticPool: one shared connection, so routes run in FastAPI's threadpool see the same in-memory DB
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
