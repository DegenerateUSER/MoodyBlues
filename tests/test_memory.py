from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.auth import Principal
from backend.memory.supabase import SupabaseMemory


class Query:
    def __init__(self, rows):
        self.rows = rows
        self.desc = None

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args):
        return self

    def order(self, _column, desc):
        self.desc = desc
        return self

    def limit(self, value):
        self.rows = self.rows[:value]
        return self

    def execute(self):
        return SimpleNamespace(data=self.rows)


class Client:
    def __init__(self, rows):
        self.query = Query(rows)

    def table(self, _name):
        return self.query


class Database:
    def __init__(self, rows):
        self.client = Client(rows)

    async def run(self, operation):
        return operation()


@pytest.mark.asyncio
async def test_recent_history_queries_newest_then_returns_chronological():
    rows = [
        {"role": "assistant", "content": "newest", "created_at": "3"},
        {"role": "user", "content": "middle", "created_at": "2"},
        {"role": "assistant", "content": "oldest", "created_at": "1"},
    ]
    principal = Principal(
        user_id=uuid4(),
        tenant_id=uuid4(),
        role="viewer",
        auth_session_id="test",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    database = Database(rows)
    messages = await SupabaseMemory(database, principal).get_recent_conversations(3)

    assert database.client.query.desc is True
    assert [message.content for message in messages] == ["oldest", "middle", "newest"]
