"""Core posting logic: generate content, schedule in channel, notify admin."""
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from aiogram import Bot
from aiogram.types import FSInputFile

from bot.config import AppConfig
from bot.database import Database
from bot.keyboards.inline import approval_keyboard
from bot.services.ai_provider import ProviderFactory
from bot.services.image_gen import ImageGenerator

logger = logging.getLogger(__name__)


class Poster:
    def __init__(
        self,
        bot: Bot,
        config: AppConfig,
        db: Database,
        provider_factory: ProviderFactory,
        image_gen: ImageGenerator,
    ):
        self._bot = bot
        self._config = config
        self._db = db
        self._providers = provider_factory
        self._image_gen = image_gen

    # ── Public API ────────────────────────────────────────────────────────

    async def generate_and_schedule(self, topic: dict) -> int:
        """Generate post for topic, schedule it, notify admin. Returns post_id."""
        topic_name = topic["name"]
        provider_name = topic.get("provider") or await self._db.get_setting(
            "default_provider", self._config.default_provider
        )

        global_prompt = await self._db.get_setting("global_prompt", self._config.global_prompt)
        topic_prompt = topic.get("prompt") or f"Напиши пост на тему: {topic_name}"

        logger.info("Generating post for topic '%s' via %s", topic_name, provider_name)

        provider = self._providers.get(provider_name)
        text = await provider.generate_text(
            system_prompt=global_prompt,
            user_prompt=topic_prompt,
        )

        image_path: Optional[Path] = None
        image_prompt = topic.get("image_prompt")
        if image_prompt:
            try:
                image_path = await self._image_gen.generate(image_prompt)
            except Exception as exc:
                logger.warning("Image generation failed for '%s': %s", topic_name, exc)

        delay_hours = await self._db.get_setting(
            "schedule_delay_hours", self._config.scheduling.default_delay_hours
        )
        scheduled_for = datetime.now(timezone.utc) + timedelta(hours=int(delay_hours))

        channel_msg_id = await self._send_to_channel_scheduled(
            text=text,
            image_path=image_path,
            scheduled_for=scheduled_for,
        )

        admin_msg_id = await self._notify_admin(
            topic_name=topic_name,
            text=text,
            image_path=image_path,
            provider_name=provider_name,
            scheduled_for=scheduled_for,
        )

        post_id = await self._db.create_pending_post(
            topic_name=topic_name,
            text=text,
            image_path=str(image_path) if image_path else None,
            channel_message_id=channel_msg_id,
            admin_message_id=admin_msg_id,
            scheduled_for=scheduled_for,
        )

        await self._update_admin_message_with_id(admin_msg_id, post_id)
        return post_id

    async def approve_post(self, post_id: int) -> bool:
        post = await self._db.get_pending_post(post_id)
        if not post or post["status"] != "pending":
            return False

        if post["channel_message_id"]:
            try:
                await self._bot.delete_message(
                    chat_id=self._config.channel_id,
                    message_id=post["channel_message_id"],
                )
            except Exception as exc:
                logger.warning("Could not delete scheduled message %s: %s", post["channel_message_id"], exc)

        delay_min = self._config.scheduling.approve_delay_minutes
        publish_at = datetime.now(timezone.utc) + timedelta(minutes=delay_min)

        new_msg_id = await self._send_to_channel_scheduled(
            text=post["text"],
            image_path=Path(post["image_path"]) if post["image_path"] else None,
            scheduled_for=publish_at,
        )

        await self._db.update_post_status(post_id, "approved", new_msg_id)
        return True

    async def reject_post(self, post_id: int) -> bool:
        post = await self._db.get_pending_post(post_id)
        if not post or post["status"] != "pending":
            return False

        if post["channel_message_id"]:
            try:
                await self._bot.delete_message(
                    chat_id=self._config.channel_id,
                    message_id=post["channel_message_id"],
                )
            except Exception as exc:
                logger.warning("Could not delete scheduled message %s: %s", post["channel_message_id"], exc)

        await self._db.update_post_status(post_id, "rejected")
        return True

    async def publish_post_now(self, post_id: int) -> bool:
        """Immediately publish a post (used by scheduler for publish_now jobs)."""
        post = await self._db.get_pending_post(post_id)
        if not post:
            return False

        image_path = Path(post["image_path"]) if post.get("image_path") else None
        msg_id = await self._send_to_channel_now(post["text"], image_path)
        await self._db.update_post_status(post_id, "published", msg_id)
        return True

    # ── Internal helpers ──────────────────────────────────────────────────

    async def _send_to_channel_scheduled(
        self,
        text: str,
        image_path: Optional[Path],
        scheduled_for: datetime,
    ) -> Optional[int]:
        try:
            ts = int(scheduled_for.timestamp())
            if image_path and image_path.exists():
                msg = await self._bot.send_photo(
                    chat_id=self._config.channel_id,
                    photo=FSInputFile(str(image_path)),
                    caption=text,
                    schedule_date=ts,
                )
            else:
                msg = await self._bot.send_message(
                    chat_id=self._config.channel_id,
                    text=text,
                    schedule_date=ts,
                )
            return msg.message_id
        except Exception as exc:
            logger.error("Failed to schedule message in channel: %s", exc)
            return None

    async def _send_to_channel_now(
        self, text: str, image_path: Optional[Path]
    ) -> Optional[int]:
        try:
            if image_path and image_path.exists():
                msg = await self._bot.send_photo(
                    chat_id=self._config.channel_id,
                    photo=FSInputFile(str(image_path)),
                    caption=text,
                )
            else:
                msg = await self._bot.send_message(
                    chat_id=self._config.channel_id,
                    text=text,
                )
            return msg.message_id
        except Exception as exc:
            logger.error("Failed to publish message to channel: %s", exc)
            return None

    async def _notify_admin(
        self,
        topic_name: str,
        text: str,
        image_path: Optional[Path],
        provider_name: str,
        scheduled_for: datetime,
    ) -> Optional[int]:
        sched_str = scheduled_for.strftime("%d.%m.%Y %H:%M UTC")
        caption = (
            f"📬 <b>Новый пост готов к публикации</b>\n"
            f"📌 Тема: <b>{topic_name}</b>\n"
            f"🤖 Провайдер: <b>{provider_name}</b>\n"
            f"⏰ Запланировано: <b>{sched_str}</b>\n\n"
            f"<i>Нажмите «Принять» для публикации через 5 мин или «Отклонить» для удаления.</i>\n"
            f"<i>Без ответа — опубликуется автоматически.</i>\n\n"
            f"───────────────────\n{text[:800]}{'...' if len(text) > 800 else ''}"
        )
        # placeholder keyboard — post_id unknown yet; updated after DB insert
        kb = approval_keyboard(0)
        try:
            if image_path and image_path.exists():
                msg = await self._bot.send_photo(
                    chat_id=self._config.admin_id,
                    photo=FSInputFile(str(image_path)),
                    caption=caption,
                    parse_mode="HTML",
                    reply_markup=kb,
                )
            else:
                msg = await self._bot.send_message(
                    chat_id=self._config.admin_id,
                    text=caption,
                    parse_mode="HTML",
                    reply_markup=kb,
                )
            return msg.message_id
        except Exception as exc:
            logger.error("Failed to notify admin: %s", exc)
            return None

    async def _update_admin_message_with_id(
        self, admin_msg_id: Optional[int], post_id: int
    ) -> None:
        """Replace placeholder keyboard (post_id=0) with real post_id."""
        if admin_msg_id is None:
            return
        try:
            await self._bot.edit_message_reply_markup(
                chat_id=self._config.admin_id,
                message_id=admin_msg_id,
                reply_markup=approval_keyboard(post_id),
            )
        except Exception as exc:
            logger.warning("Could not update approval keyboard: %s", exc)
