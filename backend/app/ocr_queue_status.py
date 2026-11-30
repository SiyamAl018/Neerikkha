"""Queue metadata only: no document text or job exception contents."""

from datetime import UTC, datetime, timedelta

from redis import Redis
from rq import Queue
from rq.job import Job
from rq.registry import StartedJobRegistry


def queue_status(settings, case_id, run_id, started_at):
    if not run_id:
        return {"state": "unknown"}
    redis = Redis.from_url(settings.redis_url.get_secret_value(), socket_timeout=3)
    try:
        queue = Queue("neerikkha", connection=redis)
        queued = queue.get_job_ids()
        running = StartedJobRegistry("neerikkha", connection=redis).get_job_ids()
        for position, job_id in enumerate(queued + running):
            job = Job.fetch(job_id, connection=redis)
            if tuple(map(str, job.args[:2])) == (str(case_id), str(run_id)):
                return (
                    {"state": "queued", "position": position + 1}
                    if position < len(queued)
                    else {"state": "processing"}
                )
        if started_at and started_at < datetime.now(UTC) - timedelta(seconds=90):
            return {"state": "interrupted"}
        return {"state": "unknown"}
    except Exception:
        # Queue transition or outage must never be mistaken for an interrupted job.
        return {"state": "unknown"}
    finally:
        redis.close()
