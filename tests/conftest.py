"""Pytest fixtures for QueryPerfAnalyzer tests."""

from __future__ import annotations

import os
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ensure project root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import config
config.TESTING = True

from models.database import Base, get_db
from app import app


@pytest.fixture(scope="session")
def db_engine():
    """Create an in-memory SQLite engine for testing."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(db_engine):
    """Provide a transactional DB session that rolls back after each test."""
    connection = db_engine.connect()
    transaction = connection.begin()
    Session = sessionmaker(bind=connection)
    session = Session()
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture()
def client(db_session):
    """FastAPI test client with overridden DB dependency."""
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def sample_queries():
    """Return a list of sample SQL queries for testing."""
    return [
        "SELECT * FROM users",
        "SELECT id, name FROM users WHERE id = 1",
        "SELECT * FROM orders, products",
        "SELECT * FROM orders WHERE customer_id IN (SELECT id FROM customers WHERE region = 'US')",
        "SELECT * FROM users WHERE name LIKE '%smith%'",
        "SELECT * FROM logs WHERE status = 'A' OR status = 'B' OR status = 'C' OR status = 'D'",
        "DELETE FROM users",
        "SELECT id FROM orders WHERE CAST(created_at AS DATE) = '2024-01-01'",
    ]
