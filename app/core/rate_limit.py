"""In-memory sliding-window rate limiter for login attempts."""
import threading
import time
from collections import defaultdict, deque


from app.core.config import settings


class LoginRateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, bucket: deque[float], cutoff: float) -> None:
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

    def is_limited(self, key: str, limit: int, window_seconds: int) -> int:
        """Return seconds until retry if limited, else 0."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._attempts[key]
            self._prune(bucket, cutoff)
            if len(bucket) >= limit:
                return max(1, int(bucket[0] + window_seconds - now) + 1)
            return 0

    def record_failure(self, key: str, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._attempts[key]
            self._prune(bucket, cutoff)
            bucket.append(now)

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._attempts.clear()
            else:
                self._attempts.pop(key, None)


def get_rate_limiter():
    if settings.RATE_LIMIT_BACKEND.lower() == "redis":
        try:
            import redis
            client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
            client.ping()
            return client
        except Exception:
            pass
    return LoginRateLimiter()


login_limiter = LoginRateLimiter()
