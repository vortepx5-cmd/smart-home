"""Inline keyboard callbacks for post approval/rejection."""
import logging
from datetime import datetime, timedelta, timezone

from aiogram import Router, F
from aiogram.types import CallbackQuery

from bot.config import AppConfig
from bot.database import Database
from bot.keyboards.inline import approval_keyboard
from bot.services.poster import Poster
from bot.services.scheduler import Scheduler

logger = logging.getLogger(__name__)
router = Router()


def _is_admin(user_id: int, admin_id: int) -> bool:
    return user_id == admin_id


@router.callback_query(F.data.startswith("approve:"))
async def on_approve(callback: CallbackQuery, config: AppConfig, db: Database, poster: Poster, scheduler: Scheduler):
    if not _is_admin(callback.from_user.id, config.admin_id):
        await callback.answer("У вас нет прав.", show_alert=True)
        return

    post_id = int(callback.data.split(":")[1])
    post = await db.get_pending_post(post_id)

    if not post:
        await callback.answer("Пост не найден.", show_alert=True)
        return
    if post["status"] != "pending":
        status_map = {"approved": "уже принят", "rejected": "уже отклонён", "published": "уже опубликован"}
        label = status_map.get(post["status"], post["status"])
        await callback.answer(f"Пост {label}.", show_alert=True)
        return

    ok = await poster.approve_post(post_id)
    if not ok:
        await callback.answer("Не удалось принять пост.", show_alert=True)
        return

    delay_min = config.scheduling.approve_delay_minutes
    publish_at = datetime.now(timezone.utc) + timedelta(minutes=delay_min)
    scheduler.schedule_publish(post_id, publish_at)

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer(f"✅ Принято! Публикация через {delay_min} мин.", show_alert=True)

    await callback.message.reply(
        f"✅ <b>Пост принят</b>\nБудет опубликован через <b>{delay_min} минут</b>.",
        parse_mode="HTML",
    )
    logger.info("Post #%d approved by admin, publishing in %d min", post_id, delay_min)


@router.callback_query(F.data.startswith("reject:"))
async def on_reject(callback: CallbackQuery, config: AppConfig, db: Database, poster: Poster):
    if not _is_admin(callback.from_user.id, config.admin_id):
        await callback.answer("У вас нет прав.", show_alert=True)
        return

    post_id = int(callback.data.split(":")[1])
    post = await db.get_pending_post(post_id)

    if not post:
        await callback.answer("Пост не найден.", show_alert=True)
        return
    if post["status"] != "pending":
        await callback.answer("Пост уже обработан.", show_alert=True)
        return

    ok = await poster.reject_post(post_id)
    if not ok:
        await callback.answer("Не удалось отклонить пост.", show_alert=True)
        return

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("❌ Пост отклонён и удалён из канала.", show_alert=True)

    await callback.message.reply(
        "❌ <b>Пост отклонён</b> и удалён из запланированных сообщений канала.",
        parse_mode="HTML",
    )
    logger.info("Post #%d rejected by admin", post_id)
