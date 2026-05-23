"""APScheduler integration: topic cron jobs + post publish jobs."""
import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

if TYPE_CHECKING:
    from bot.services.poster import Poster
    from bot.database import Database

logger = logging.getLogger(__name__)

TOPIC_JOB_PREFIX = "topic_"
PUBLISH_JOB_PREFIX = "publish_"


class Scheduler:
    def __init__(self, db: "Database"):
        self._db = db
        self._poster: "Poster | None" = None
        self._scheduler = AsyncIOScheduler(timezone="UTC")

    def set_poster(self, poster: "Poster") -> None:
        self._poster = poster

    def start(self) -> None:
        self._scheduler.start()
        logger.info("Scheduler started")

    async def stop(self) -> None:
        self._scheduler.shutdown(wait=False)

    # ── Topic jobs ────────────────────────────────────────────────────────

    async def reload_topic_jobs(self) -> None:
        """Remove all topic cron jobs and re-add from DB."""
        for job in self._scheduler.get_jobs():
            if job.id.startswith(TOPIC_JOB_PREFIX):
                job.remove()

        topics = await self._db.get_enabled_topics()
        for topic in topics:
            self._add_topic_job(topic)
        logger.info("Reloaded %d topic jobs", len(topics))

    def _add_topic_job(self, topic: dict) -> None:
        cron = topic.get("schedule")
        if not cron:
            return
        job_id = f"{TOPIC_JOB_PREFIX}{topic['name']}"
        try:
            trigger = CronTrigger.from_crontab(cron, timezone="UTC")
            self._scheduler.add_job(
                self._run_topic,
                trigger=trigger,
                id=job_id,
                args=[topic["name"]],
                replace_existing=True,
                name=f"Auto-post: {topic['name']}",
            )
            logger.info("Scheduled topic '%s' with cron '%s'", topic["name"], cron)
        except Exception as exc:
            logger.error("Invalid cron '%s' for topic '%s': %s", cron, topic["name"], exc)

    async def _run_topic(self, topic_name: str) -> None:
        topic = await self._db.get_topic(topic_name)
        if not topic or not topic.get("enabled"):
            return
        logger.info("Running scheduled post for topic '%s'", topic_name)
        try:
            await self._poster.generate_and_schedule(topic)
        except Exception as exc:
            logger.error("Failed to generate post for topic '%s': %s", topic_name, exc)

    def update_topic_job(self, topic: dict) -> None:
        self._add_topic_job(topic)

    def remove_topic_job(self, topic_name: str) -> None:
        job_id = f"{TOPIC_JOB_PREFIX}{topic_name}"
        job = self._scheduler.get_job(job_id)
        if job:
            job.remove()

    # ── One-off publish jobs ──────────────────────────────────────────────

    def schedule_publish(self, post_id: int, run_at: datetime) -> None:
        """Schedule a one-time publish job (used after admin approval)."""
        job_id = f"{PUBLISH_JOB_PREFIX}{post_id}"
        self._scheduler.add_job(
            self._publish_post,
            trigger=DateTrigger(run_date=run_at, timezone=timezone.utc),
            id=job_id,
            args=[post_id],
            replace_existing=True,
            name=f"Publish post #{post_id}",
        )

    def cancel_publish(self, post_id: int) -> None:
        job_id = f"{PUBLISH_JOB_PREFIX}{post_id}"
        job = self._scheduler.get_job(job_id)
        if job:
            job.remove()

    async def _publish_post(self, post_id: int) -> None:
        try:
            await self._poster.publish_post_now(post_id)
        except Exception as exc:
            logger.error("Failed to publish post #%d: %s", post_id, exc)

    # ── Manual trigger ────────────────────────────────────────────────────

    async def trigger_topic_now(self, topic_name: str) -> None:
        await self._run_topic(topic_name)
