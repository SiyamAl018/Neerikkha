from pathlib import Path
from socket import gethostname
from uuid import uuid4

from redis import Redis
from rq import Queue, Worker

from app.config import Settings

IDENTITY_FILE = Path("/tmp/neerikkha-worker.name")


def main():
    """Linux container worker for local OCR and infrastructure checks."""
    connection = Redis.from_url(Settings().redis_url.get_secret_value())
    # A container hostname survives restarts; Redis may retain its old heartbeat.
    # Give each process a fresh identity rather than deleting another worker's state.
    name = f"{gethostname()}-{uuid4().hex}"
    IDENTITY_FILE.write_text(name)
    Worker([Queue("neerikkha", connection=connection)], connection=connection, name=name).work()


if __name__ == "__main__":
    main()
