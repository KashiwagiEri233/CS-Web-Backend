"""社区服务专属测试（W-8 后端待补实）：纯函数工具覆盖。

覆盖 community_utils：IP 匿名化、@提及提取去重、slug 生成、作者摘要脱敏。
无需 PostgreSQL，作为 community 服务域的基线单测。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.services.community import community_utils as cu


def test_hash_ip_is_deterministic_and_keyed(monkeypatch):
    monkeypatch.setattr(settings, "COMMUNITY_IP_HASH_SECRET", "unit-test-secret")
    first = cu.hash_ip_for_view("203.0.113.9")
    again = cu.hash_ip_for_view("203.0.113.9")
    other = cu.hash_ip_for_view("203.0.113.10")
    assert first == again
    assert first != other
    assert len(first) == 64


def test_hash_ip_fails_fast_without_secret(monkeypatch):
    monkeypatch.setattr(settings, "COMMUNITY_IP_HASH_SECRET", "")
    with pytest.raises(RuntimeError, match="COMMUNITY_IP_HASH_SECRET"):
        cu.hash_ip_for_view("127.0.0.1")


def test_scan_mentions_dedups_and_keeps_order():
    content = "@alice hi @bob_1 and @alice again @x"
    assert cu.scan_mentions(content) == ["alice", "bob_1"]


def test_generate_slug_normalizes_and_falls_back():
    assert cu.generate_slug("Hello World!") == "hello-world"
    assert cu.generate_slug("   ") == "post"
    assert cu.generate_slug("!!!") == "post"
    assert cu.generate_slug("---A---B---") == "a-b"
    long_slug = cu.generate_slug("a" * 200)
    assert len(long_slug) <= 80
    assert not long_slug.startswith("-") and not long_slug.endswith("-")
    # 纯中文无 ASCII 字母数字 → 回退 post
    assert cu.generate_slug("动态规划入门") == "post"


def test_to_author_summary_masks_email_and_defaults():
    user = SimpleNamespace(
        id=7,
        email="alice@example.com",
        display_name="Alice",
        avatar_url=None,
        avatar_type=None,
    )
    summary = cu.to_author_summary(user)
    assert summary["id"] == 7
    assert summary["email"] == "al***@example.com"
    assert summary["display_name"] == "Alice"
    assert summary["avatar_type"] == "initial"
