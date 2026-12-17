"""query_helpers 单元测试：FTS 配置名白名单 + 参数绑定（ER-50/51）。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from app.core import query_helpers
from app.models.community import CommunityPost


def _compile(stmt):
    return str(
        stmt.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": False},
        )
    )


def test_fts_condition_uses_bound_config_not_inline_sql(monkeypatch):
    monkeypatch.setattr(query_helpers.settings, "FTS_CONFIG", "chinese")
    stmt = select(CommunityPost).where(
        query_helpers.fts_condition(CommunityPost, "动态规划")
    )
    sql = _compile(stmt)
    compiled = stmt.compile(dialect=postgresql.dialect())
    params = list(compiled.params.values())

    # 配置名与关键词都走绑定参数，SQL 文本里不出现配置字面量
    assert "regconfig" in sql.lower()
    assert "chinese" not in sql
    assert "动态规划" not in sql
    assert "chinese" in params
    assert "动态规划" in params


def test_fts_condition_unknown_config_falls_back_to_simple(monkeypatch):
    monkeypatch.setattr(
        query_helpers.settings,
        "FTS_CONFIG",
        "evil'; DROP TABLE community_posts;--",
    )
    stmt = select(CommunityPost).where(
        query_helpers.fts_condition(CommunityPost, "安全")
    )
    compiled = stmt.compile(dialect=postgresql.dialect())
    sql = _compile(stmt)
    params = list(compiled.params.values())

    assert "evil" not in sql.lower()
    assert "DROP TABLE" not in sql
    assert "simple" in params


def test_fts_condition_whitelist_contains_expected_configs():
    assert set(query_helpers.FTS_CONFIG_ALLOWLIST) == {
        "chinese",
        "simple",
        "english",
    }
    assert all(
        k == v for k, v in query_helpers.FTS_CONFIG_ALLOWLIST.items()
    )
