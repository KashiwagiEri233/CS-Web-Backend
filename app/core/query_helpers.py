"""SQL 查询构造 helper（重复实现治理波次 B2b 收敛 FTS / JSONB contains 同源写法）。"""

from sqlalchemy import cast, func, literal, type_coerce
from sqlalchemy.dialects.postgresql import JSONB, REGCONFIG

from app.core.config import settings

#: 允许的全文检索配置白名单（ER-50/51：配置名只经白名单查表，绝不拼入 SQL 文本）
FTS_CONFIG_ALLOWLIST: dict[str, str] = {
    "chinese": "chinese",
    "simple": "simple",
    "english": "english",
}


def fts_condition(model, keyword: str):
    """全文检索条件：`search_vector @@ websearch_to_tsquery`（GIN 索引加速）。

    收敛 community 路由 / community_repo / search_service 三处同源构造。
    配置名经 ``FTS_CONFIG_ALLOWLIST`` 查表后以 :class:`REGCONFIG` 参数绑定传入，
    非法配置回退 ``simple``（ER-50/51：拒绝把配置值拼接进 SQL）。
    """
    config = FTS_CONFIG_ALLOWLIST.get(settings.FTS_CONFIG, "simple")
    ts_query = func.websearch_to_tsquery(
        cast(literal(config), REGCONFIG), keyword.strip()
    )
    return model.search_vector.op("@@")(ts_query)


def jsonb_contains(column, value):
    """JSONB `@>` 包含判断。

    ``ColumnElement.contains`` 对 JSON 变体会退化成字符串 LIKE（运行时
    invalid input syntax for type json）；``type_coerce(..., JSONB).contains(...)``
    走 JSONB ``@>``。收敛 community / event / tools / community_repo 五处同源写法。
    """
    return type_coerce(column, JSONB).contains(value)
