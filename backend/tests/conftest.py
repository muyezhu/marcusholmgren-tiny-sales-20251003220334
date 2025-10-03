import pytest
import asyncio
from httpx import AsyncClient, ASGITransport
from tortoise import Tortoise
from tortoise.contrib.test import finalizer, initializer
import os

# Import your FastAPI app instance from main.py
from backend.main import app

# Modify TORTOISE_ORM_CONFIG for testing (use an in-memory SQLite DB)
TEST_DB_URL = os.getenv("TORTOISE_TEST_DB", "sqlite://:memory:")

# Test configuration
TEST_TORTOISE_CONFIG = {
    "connections": {"default": TEST_DB_URL},
    "apps": {
        "models": {
            "models": ["backend.models"],
            "default_connection": "default",
        }
    },
    "use_tz": False,
    "timezone": "UTC"
}


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for the test session."""
    policy = asyncio.get_event_loop_policy()
    loop = policy.new_event_loop()
    asyncio.set_event_loop(loop)
    yield loop
    loop.close()


@pytest.fixture(scope="session", autouse=True)
async def initialize_tests(event_loop):
    """Initialize the test database once per session"""
    await Tortoise.init(config=TEST_TORTOISE_CONFIG)
    await Tortoise.generate_schemas()
    yield
    await Tortoise.close_connections()


@pytest.fixture(scope="function")
async def client(initialize_tests):
    """Create a test client for each test function"""
    # Clear all tables before each test for isolation
    conn = Tortoise.get_connection("default")
    
    # Clear tables in correct order to avoid foreign key constraints
    await conn.execute_query("DELETE FROM order_events")
    await conn.execute_query("DELETE FROM order_items")
    await conn.execute_query("DELETE FROM orders")
    await conn.execute_query("DELETE FROM inventory_items")
    
    # Create async client
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac