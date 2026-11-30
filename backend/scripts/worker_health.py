from datetime import UTC, datetime
from pathlib import Path

from redis import Redis
from rq import Worker

from app.config import Settings

connection = Redis.from_url(Settings().redis_url.get_secret_value(), socket_timeout=2)
try:
    expected_name = Path("/tmp/neerikkha-worker.name").read_text().strip()
except OSError:
    raise SystemExit(1) from None
workers = Worker.all(connection=connection)
healthy = any(
    worker.name == expected_name
    and worker.last_heartbeat is not None
    and (datetime.now(UTC) - worker.last_heartbeat).total_seconds() < 120
    for worker in workers
)
raise SystemExit(0 if healthy else 1)
