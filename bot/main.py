"""Entry point: assemble bot, register middleware, start scheduler."""
import asyncio
import logging
from typing import Any, Awaitable, Callable

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import TelegramObject

from bot.config import load_config, load_topics_yaml
from bot.database import Database
from bot.handlers import admin, approval, settings
from bot.services.ai_provider import ProviderFactory
from bot.services.image_gen import ImageGenerator
from bot.services.poster import Poster
from bot.services.scheduler import Scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


class DependencyMiddleware:
    """Inject shared dependencies into handlers via data dict."""

    def __init__(
        self,
        config,
        db: Database,
        poster: Poster,
        scheduler: Scheduler,
    ):
        self._config = config
        self._db = db
        self._poster = poster
        self._scheduler = scheduler

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        data["config"] = self._config
        data["db"] = self._db
        data["poster"] = self._poster
        data["scheduler"] = self._scheduler
        return await handler(event, data)


async def _seed_topics_from_yaml(db: Database) -> None:
    """Import topics from topics.yaml into DB if they don't exist yet."""
    yaml_topics = load_topics_yaml()
    for t in yaml_topics:
        existing = await db.get_topic(t["name"])
        if not existing:
            await db.upsert_topic(
                name=t["name"],
                prompt=t.get("prompt"),
                image_prompt=t.get("image_prompt"),
                provider=t.get("provider"),
                schedule=t.get("schedule"),
                enabled=1 if t.get("enabled", True) else 0,
            )
            logger.info("Imported topic '%s' from YAML", t["name"])


async def _restore_settings_to_config(config, db: Database) -> None:
    """Apply DB-stored overrides to live config (API keys, provider, etc.)."""
    provider = await db.get_setting("default_provider")
    if provider:
        config.default_provider = provider

    claude_key = await db.get_setting("api_key_claude")
    if claude_key:
        config.claude.api_key = claude_key

    openai_key = await db.get_setting("api_key_openai")
    if openai_key:
        config.chatgpt.api_key = openai_key

    delay = await db.get_setting("schedule_delay_hours")
    if delay is not None:
        config.scheduling.default_delay_hours = int(delay)


async def main() -> None:
    config = load_config()

    if not config.bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
    if not config.channel_id:
        raise RuntimeError("TELEGRAM_CHANNEL_ID is not set")
    if not config.admin_id:
        raise RuntimeError("TELEGRAM_ADMIN_ID is not set")

    db = Database(config)
    await db.connect()

    await _restore_settings_to_config(config, db)
    await _seed_topics_from_yaml(db)

    provider_factory = ProviderFactory(config)
    image_gen = ImageGenerator(config)

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    scheduler = Scheduler(db)
    poster = Poster(bot, config, db, provider_factory, image_gen)
    scheduler.set_poster(poster)

    storage = MemoryStorage()
    dp = Dispatcher(storage=storage)

    middleware = DependencyMiddleware(config, db, poster, scheduler)
    dp.message.middleware(middleware)
    dp.callback_query.middleware(middleware)

    dp.include_router(admin.router)
    dp.include_router(approval.router)
    dp.include_router(settings.router)

    scheduler.start()
    await scheduler.reload_topic_jobs()

    logger.info("Bot started. Admin ID: %d, Channel: %s", config.admin_id, config.channel_id)

    try:
        await dp.start_polling(bot, allowed_updates=["message", "callback_query"])
    finally:
        await scheduler.stop()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
