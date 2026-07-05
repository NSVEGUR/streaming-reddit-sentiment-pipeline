import os
import json
import logging
import redis as _redis

logger = logging.getLogger(__name__)

KEYWORDS_KEY = "dashboard:active_keywords"
GROUPS_KEY   = "dashboard:keyword_groups"
DATA_KEY_PREFIX = "dashboard:data:"
BACKFILL_STATUS_KEY = "dashboard:backfill_status"
SCORED_COMMENT_KEY_PREFIX = "sentiment:comment:"
SCORED_COMMENT_TIME_KEY = "sentiment:comments_by_time"

_client: _redis.Redis | None = None


def connect() -> None:
    global _client
    url = os.getenv("REDIS_URL", "redis://localhost:6379")
    try:
        c = _redis.from_url(url, decode_responses=True, socket_connect_timeout=2)
        c.ping()
        _client = c
        logger.info("Redis connected: %s", url)
    except Exception as exc:
        logger.warning("Redis unavailable (%s) - running without persistence", exc)
        _client = None


def save_keywords(keywords: list[str]) -> None:
    if _client is None:
        return
    try:
        _client.set(KEYWORDS_KEY, json.dumps(keywords))
    except Exception as exc:
        logger.warning("Redis save_keywords failed: %s", exc)


def load_keywords() -> list[str] | None:
    if _client is None:
        return None
    try:
        raw = _client.get(KEYWORDS_KEY)
        return json.loads(raw) if raw is not None else None
    except Exception as exc:
        logger.warning("Redis load_keywords failed: %s", exc)
        return None


def save_groups(groups: dict[str, list[str]]) -> None:
    if _client is None:
        return
    try:
        _client.set(GROUPS_KEY, json.dumps(groups))
    except Exception as exc:
        logger.warning("Redis save_groups failed: %s", exc)


def load_groups() -> dict[str, list[str]] | None:
    if _client is None:
        return None
    try:
        raw = _client.get(GROUPS_KEY)
        return json.loads(raw) if raw is not None else None
    except Exception as exc:
        logger.warning("Redis load_groups failed: %s", exc)
        return None


def save_point(keyword: str, point: dict) -> None:
    if _client is None:
        return
    try:
        _client.hset(
            f"{DATA_KEY_PREFIX}{keyword}",
            str(point["window_start_utc"]),
            json.dumps(point),
        )
    except Exception as exc:
        logger.warning("Redis save_point failed: %s", exc)


def save_points(keyword: str, points: list[dict]) -> None:
    if _client is None or not points:
        return
    try:
        mapping = {
            str(point["window_start_utc"]): json.dumps(point)
            for point in points
        }
        _client.hset(f"{DATA_KEY_PREFIX}{keyword}", mapping=mapping)
    except Exception as exc:
        logger.warning("Redis save_points failed: %s", exc)


def load_all_data() -> dict[str, list[dict]]:
    if _client is None:
        return {}
    try:
        keys = _client.keys(f"{DATA_KEY_PREFIX}*")
        result: dict[str, list[dict]] = {}
        for key in keys:
            keyword = key[len(DATA_KEY_PREFIX):]
            fields = _client.hgetall(key)
            windows: list[dict] = []
            for _, json_val in fields.items():
                try:
                    windows.append(json.loads(json_val))
                except Exception:
                    pass
            result[keyword] = sorted(windows, key=lambda w: w["window_start_utc"])
        return result
    except Exception as exc:
        logger.warning("Redis load_all_data failed: %s", exc)
        return {}


def latest_scored_comment_utc() -> int | None:
    if _client is None:
        return None
    try:
        latest = _client.zrevrange(
            SCORED_COMMENT_TIME_KEY,
            0,
            0,
            withscores=True,
        )
        if not latest:
            return None
        return int(latest[0][1])
    except Exception as exc:
        logger.warning("Redis latest_scored_comment_utc failed: %s", exc)
        return None


def iter_scored_comments_since(cutoff_utc: int, batch_size: int = 1000):
    if _client is None:
        return
    offset = 0
    try:
        while True:
            ids = _client.zrangebyscore(
                SCORED_COMMENT_TIME_KEY,
                cutoff_utc,
                "+inf",
                start=offset,
                num=batch_size,
            )
            if not ids:
                break

            keys = [f"{SCORED_COMMENT_KEY_PREFIX}{comment_id}" for comment_id in ids]
            for raw in _client.mget(keys):
                if raw is None:
                    continue
                try:
                    yield json.loads(raw)
                except Exception:
                    pass

            offset += len(ids)
    except Exception as exc:
        logger.warning("Redis iter_scored_comments_since failed: %s", exc)


def save_backfill_status(keyword: str, status: str) -> None:
    if _client is None:
        return
    try:
        _client.hset(BACKFILL_STATUS_KEY, keyword, status)
    except Exception as exc:
        logger.warning("Redis save_backfill_status failed: %s", exc)


def load_backfill_status(keyword: str) -> str | None:
    if _client is None:
        return None
    try:
        return _client.hget(BACKFILL_STATUS_KEY, keyword)
    except Exception as exc:
        logger.warning("Redis load_backfill_status failed: %s", exc)
        return None


def health() -> str:
    if _client is None:
        return "degraded"
    try:
        _client.ping()
        return "ok"
    except Exception:
        return "degraded"

