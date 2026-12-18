"""Shared test fixtures.

Uses an in-memory SQLite database so tests never touch the real local database.
"""
import os
import tempfile

# Before any app code imports config: throwaway data folder (WCL cache, token file)
# and an in-memory database, so tests never touch the real local app data.
os.environ["RAIDREVIEW_DATA_DIR"] = tempfile.mkdtemp(prefix="raidreview-tests-")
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


@pytest.fixture(autouse=True)
def registry(tmp_path, monkeypatch):
    """Each test starts with only Testguild ("main", an in-memory database) tracked and selected (app/guilds.py),
    in its own guilds.json."""
    import json
    from app import guilds
    monkeypatch.setattr(guilds, "REGISTRY", tmp_path / "guilds.json")
    guilds.REGISTRY.write_text(json.dumps({"version": guilds.VERSION, "selected": "main", "guilds": [
        {"id": "main", "name": "Testguild", "db_file": "sqlite:///:memory:"}]}))
    monkeypatch.delenv("RR_GUILD", raising=False)
    yield guilds.REGISTRY
    import shutil
    from app import database
    for gid in list(database._makers):   # guilds a test added: their databases go too
        database.dispose(gid)
    shutil.rmtree(guilds.DATA_DIR / "guilds", ignore_errors=True)
