from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.auth import TokenClaims
from backend.config import settings
from backend.db import Database


class Query:
    def __init__(self, data):
        self.data = data
        self.filters = []

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, column, value):
        self.filters.append((column, value))
        return self

    def limit(self, _limit):
        return self

    def execute(self):
        return SimpleNamespace(data=self.data)


class Client:
    def __init__(self, data):
        self.query = Query(data)

    def table(self, _table):
        return self.query


@pytest.mark.asyncio
async def test_membership_resolution_requires_user_and_tenant_filters():
    tenant_id, user_id = uuid4(), uuid4()
    database = Database(replace(settings, ENVIRONMENT="test"))
    database.client = Client(
        [
            {
                "role": "operator",
                "status": "active",
                "tenants": {
                    "azure_subscription_id": str(uuid4()),
                    "allowed_resource_groups": ["Production"],
                },
            }
        ]
    )
    claims = TokenClaims(
        user_id,
        "session",
        datetime.now(timezone.utc) + timedelta(minutes=5),
        "token",
    )
    principal = await database.resolve_principal(claims, tenant_id)

    assert ("tenant_id", str(tenant_id)) in database.client.query.filters
    assert ("user_id", str(user_id)) in database.client.query.filters
    assert principal.tenant_id == tenant_id
    assert principal.allowed_resource_groups == frozenset({"production"})
