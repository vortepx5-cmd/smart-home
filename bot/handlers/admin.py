"""Admin commands: /start, /help, /status, /generate, /topics."""
import logging

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message

from typing import TYPE_CHECKING

from bot.config import AppConfig
from bot.database import Database
from bot.services.scheduler import Scheduler

if TYPE_CHECKING:
    from bot.services.poster import Poster

logger = logging.getLogger(__name__)
router = Router()


def admin_only(func):
    """Decorator: silently ignore non-admin messages."""
    async def wrapper(message: Message, config: AppConfig, **kwargs):
        if message.from_user.id != config.admin_id:
            return
        return await func(message, config=config, **kwargs)
    wrapper.__name__ = func.__name__
    return wrapper


@router.message(Command("start"))
@admin_only
async def cmd_start(message: Message, config: AppConfig, **_):
    await message.answer(
        "👋 <b>Добро пожаловать в AutoPost Bot!</b>\n\n"
        "Я автоматически генерирую посты для вашего канала, используя ИИ.\n\n"
        "<b>Команды:</b>\n"
        "/status — статус бота и ожидающие посты\n"
        "/generate &lt;тема&gt; — создать пост по теме вручную\n"
        "/topics — список тем\n"
        "/settings — управление настройками\n"
        "/help — помощь\n\n"
        f"📢 Канал: <code>{config.channel_id}</code>",
        parse_mode="HTML",
    )


@router.message(Command("help"))
@admin_only
async def cmd_help(message: Message, config: AppConfig, **_):
    await message.answer(
        "📖 <b>Справка по командам</b>\n\n"
        "<b>/start</b> — приветствие\n"
        "<b>/status</b> — текущий статус и очередь постов\n"
        "<b>/generate &lt;тема&gt;</b> — немедленно сгенерировать пост\n"
        "<b>/topics</b> — список всех тем\n"
        "<b>/settings</b> — меню настроек:\n"
        "  • Изменить глобальный промт\n"
        "  • Управлять темами (добавить / изменить / удалить)\n"
        "  • Сменить провайдера (Claude / ChatGPT)\n"
        "  • Обновить API-ключи\n"
        "  • Изменить расписание\n\n"
        "<b>Одобрение поста:</b>\n"
        "Когда пост готов, вы получаете уведомление с кнопками:\n"
        "  ✅ Принять → публикация через 5 мин\n"
        "  ❌ Отклонить → удалить из канала\n"
        "  (без ответа) → публикуется автоматически через N часов",
        parse_mode="HTML",
    )


@router.message(Command("status"))
@admin_only
async def cmd_status(message: Message, config: AppConfig, db: Database, **_):
    pending = await db.get_all_pending()
    recent = await db.get_recent_posts(limit=5)
    settings = await db.get_all_settings()

    provider = settings.get("default_provider", config.default_provider)
    delay_h = settings.get("schedule_delay_hours", config.scheduling.default_delay_hours)

    lines = [
        "📊 <b>Статус бота</b>\n",
        f"🤖 Провайдер: <b>{provider}</b>",
        f"⏰ Задержка: <b>{delay_h} ч</b>",
        f"📢 Канал: <code>{config.channel_id}</code>",
        "",
        f"⏳ <b>Ожидают одобрения: {len(pending)}</b>",
    ]

    for p in pending:
        lines.append(f"  • #{p['id']} [{p['topic_name']}] — {p['scheduled_for'][:16]}")

    if recent:
        lines.append("\n📋 <b>Последние посты:</b>")
        status_icons = {
            "pending": "⏳", "approved": "✅", "rejected": "❌", "published": "📢"
        }
        for p in recent:
            icon = status_icons.get(p["status"], "❓")
            lines.append(f"  {icon} #{p['id']} [{p['topic_name']}] {p['status']}")

    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("generate"))
@admin_only
async def cmd_generate(message: Message, config: AppConfig, db: Database, poster: "Poster", scheduler: Scheduler, **_):
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        topics = await db.get_all_topics()
        if not topics:
            await message.answer("❌ Темы не настроены. Используйте /settings → Темы.")
            return
        topic_list = "\n".join(f"  • {t['name']}" for t in topics)
        await message.answer(
            f"Укажите тему:\n<code>/generate &lt;тема&gt;</code>\n\n<b>Доступные темы:</b>\n{topic_list}",
            parse_mode="HTML",
        )
        return

    topic_name = args[1].strip()
    topic = await db.get_topic(topic_name)

    if not topic:
        topic = {
            "name": topic_name,
            "prompt": f"Напиши интересный пост на тему: {topic_name}",
            "image_prompt": topic_name,
            "provider": None,
        }

    msg = await message.answer(f"⏳ Генерирую пост для темы «<b>{topic_name}</b>»…", parse_mode="HTML")
    try:
        await poster.generate_and_schedule(topic)
        await msg.edit_text(
            f"✅ Пост для «<b>{topic_name}</b>» сгенерирован! Проверьте уведомление выше.",
            parse_mode="HTML",
        )
    except Exception as exc:
        logger.error("Manual generate failed for '%s': %s", topic_name, exc)
        await msg.edit_text(f"❌ Ошибка при генерации: <code>{exc}</code>", parse_mode="HTML")


@router.message(Command("topics"))
@admin_only
async def cmd_topics(message: Message, config: AppConfig, db: Database, **_):
    topics = await db.get_all_topics()
    if not topics:
        await message.answer("📋 Темы не настроены. Используйте /settings → Темы.")
        return

    lines = ["📋 <b>Темы автопостинга:</b>\n"]
    for t in topics:
        status = "✅" if t.get("enabled") else "⏸️"
        provider = t.get("provider") or "default"
        cron = t.get("schedule") or "—"
        lines.append(
            f"{status} <b>{t['name']}</b>\n"
            f"   🤖 {provider}  •  ⏰ {cron}"
        )

    await message.answer("\n".join(lines), parse_mode="HTML")
