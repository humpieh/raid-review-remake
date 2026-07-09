"""Shared test fixtures.

Uses an in-memory SQLite database so tests run without a live PostgreSQL instance.
SQLite doesn't support all PostgreSQL features (e.g. sslmode), but covers the ORM
layer and ingestion logic perfectly well.
"""
import os

# Override DATABASE_URL before any app code imports config
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("WCL_CLIENT_ID", "test_id")
os.environ.setdefault("WCL_CLIENT_SECRET", "test_secret")
os.environ.setdefault("SECRET_KEY", "test_secret_key_32_chars_padding_x")
os.environ.setdefault("APP_PASSWORD", "testpassword")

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
