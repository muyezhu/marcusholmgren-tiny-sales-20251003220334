from typing import Generator, Any, AsyncGenerator
import pytest
import pytest_asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tortoise import Tortoise
from tortoise.contrib.fastapi import register_tortoise
from tortoise.contrib.test import MEMORY_SQLITE
import os
import sys
from pathlib import Path


project_root = Path(__file__).resolve().parents[2]
print(f"Tests project root: {project_root}")
sys.path.insert(0, str(project_root))

from app.features.auth.models import User
from app.features.orders.models import Order, OrderItem, OrderEvent
from app.features.inventory.models import InventoryItem, Category
from app.features.auth.security import get_password_hash

from app.main import app as actual_app


TEST_DB_URL = os.getenv("TORTOISE_TEST_DB", MEMORY_SQLITE)


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"

@pytest_asyncio.fixture(scope="session")
async def app_for_testing() -> AsyncGenerator[FastAPI, Any]:
    """
    Provides a FastAPI application instance configured for testing.
    This fixture is session-scoped. It initializes the database and 
    generates the schema once per test session.
    """
    _app = actual_app
    test_orm_config = {
        "connections": {"default": TEST_DB_URL},
        "apps": {
            "models": {
                "models": [
                    "app.features.auth.models",
                    "app.features.inventory.models",
                    "app.features.orders.models",
                    "aerich.models"
                ],
                "default_connection": "default",
            }
        },
    }

    await Tortoise.init(config=test_orm_config)
    await Tortoise.generate_schemas()

    register_tortoise(
        _app,
        config=test_orm_config,
        generate_schemas=False,
        add_exception_handlers=True,
    )
    
    yield _app

    await Tortoise.close_connections()


@pytest.fixture(scope="function")
def client(app_for_testing: FastAPI) -> Generator[TestClient, Any, None]:
    """
    Provides a starlette TestClient for making requests to the test application.
    This client is function-scoped, so each test gets a fresh client,
    but it operates on the session-scoped app and database.
    """
    username = "testuser"
    password = "testpassword123"
    email = "testuser@example.com"
    with TestClient(app_for_testing) as tc:
        # Register user (ignore if already exists)
        response = tc.post("/api/v1/auth/register", json={
            "username": username,
            "password": password,
            "email": email
        })
        yield tc

@pytest_asyncio.fixture(scope="function")
async def admin_client(app_for_testing: FastAPI) -> AsyncGenerator[TestClient, Any]:
    """
    Provides a TestClient authenticated as an admin user.
    """
    admin_username = "adminfixtureuser"
    admin_password = "adminpassword123"
    admin_email = "adminfixtureuser@example.com"
    hashed_password = get_password_hash(admin_password)

    admin_user = await User.create(
        username=admin_username,
        email=admin_email,
        hashed_password=hashed_password,
        role="admin"
    )

    with TestClient(app_for_testing) as tc:
        response = tc.post("/api/v1/auth/token", data={
            "username": admin_username,
            "password": admin_password
        })
        if response.status_code != 200:
            await admin_user.delete()
            raise Exception(f"Admin authentication failed for {admin_username}: {response.text}")

        token_data = response.json()
        auth_token = token_data["access_token"]

        tc.headers = {
            "Authorization": f"Bearer {auth_token}"
        }
        yield tc
    
    await admin_user.delete()


@pytest_asyncio.fixture(scope="function")
async def test_user_admin_token(app_for_testing: FastAPI) -> AsyncGenerator[tuple[str, User], Any]:
    """
    Creates an admin user, gets their token, and yields (token, user_object).
    Cleans up the user afterwards.
    """
    username = "reportsadminuser"
    password = "password123"
    email = "reportsadmin@example.com"
    hashed_password = get_password_hash(password)

    user = await User.create(
        username=username,
        email=email,
        hashed_password=hashed_password,
        role="admin"
    )

    auth_token = ""
    with TestClient(app_for_testing) as tc:
        response = tc.post("/api/v1/auth/token", data={"username": username, "password": password})
        if response.status_code != 200:
            await user.delete()
            raise Exception(f"Could not get token for {username}")
        auth_token = response.json()["access_token"]

    yield auth_token, user

    await user.delete()

@pytest_asyncio.fixture(scope="function")
async def clean_db_each_test(app_for_testing: FastAPI):
    await OrderItem.all().delete()
    await OrderEvent.all().delete()
    await Order.all().delete()
    await InventoryItem.all().delete()
    await Category.all().delete()
    yield

@pytest_asyncio.fixture(scope="function")
async def test_user_customer_token(app_for_testing: FastAPI) -> AsyncGenerator[tuple[str, User], Any]:
    """
    Creates a customer user, gets their token, and yields (token, user_object).
    Cleans up the user afterwards.
    """
    username = "reportscustomeruser"
    password = "password123"
    email = "reportscustomer@example.com"
    hashed_password = get_password_hash(password)

    user = await User.create(
        username=username,
        email=email,
        hashed_password=hashed_password,
        role="customer"
    )

    auth_token = ""
    with TestClient(app_for_testing) as tc:
        response = tc.post("/api/v1/auth/token", data={"username": username, "password": password})
        if response.status_code != 200:
            await user.delete()
            raise Exception(f"Could not get token for {username}")
        auth_token = response.json()["access_token"]

    yield auth_token, user

    await user.delete()