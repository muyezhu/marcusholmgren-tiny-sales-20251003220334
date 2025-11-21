import pytest
import asyncio
from httpx import AsyncClient, ASGITransport
from tortoise import Tortoise
import os

from backend.main import app

TEST_DB_URL = os.getenv("TORTOISE_TEST_DB", "sqlite://:memory:")

TEST_TORTOISE_CONFIG = {
    "connections": {"default": TEST_DB_URL},
    "apps": {
        "models": {
            "models": ["backend.models", "aerich.models"],
            "default_connection": "default",
        }
    },
    "use_tz": False,
    "timezone": "UTC"
}


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"

@pytest.fixture(scope="session", autouse=True)
async def initialize_tests():
    """Initialize the test database once per session"""
    await Tortoise.init(config=TEST_TORTOISE_CONFIG)
    await Tortoise.generate_schemas()
    yield
    await Tortoise.close_connections()


@pytest.fixture(scope="function")
async def client():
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