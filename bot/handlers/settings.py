"""Settings FSM: prompt, topics, provider, API keys, schedule."""
import logging

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot.config import AppConfig
from bot.database import Database
from bot.keyboards.inline import (
    api_keys_keyboard,
    cancel_keyboard,
    confirm_delete_keyboard,
    provider_keyboard,
    settings_main_keyboard,
    topic_detail_keyboard,
    topic_provider_keyboard,
    topics_keyboard,
)
from bot.services.scheduler import Scheduler

logger = logging.getLogger(__name__)
router = Router()


class SettingStates(StatesGroup):
    waiting_global_prompt = State()
    waiting_api_key_value = State()
    waiting_schedule_hours = State()
    waiting_topic_name = State()
    waiting_topic_prompt = State()
    waiting_topic_img_prompt = State()
    waiting_topic_schedule = State()
    editing_topic_name = State()  # stores which topic is being edited


def _is_admin(user_id: int, admin_id: int) -> bool:
    return user_id == admin_id


# ── /settings entry ──────────────────────────────────────────────────────────

@router.message(Command("settings"))
async def cmd_settings(message: Message, config: AppConfig, state: FSMContext):
    if not _is_admin(message.from_user.id, config.admin_id):
        return
    await state.clear()
    await message.answer("⚙️ <b>Настройки бота</b>", parse_mode="HTML", reply_markup=settings_main_keyboard())


# ── Main menu callbacks ───────────────────────────────────────────────────────

@router.callback_query(F.data == "settings:close")
async def on_close(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.delete()
    await callback.answer()


@router.callback_query(F.data == "settings:back")
async def on_back(callback: CallbackQuery, config: AppConfig, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("⚙️ <b>Настройки бота</b>", parse_mode="HTML", reply_markup=settings_main_keyboard())
    await callback.answer()


@router.callback_query(F.data == "settings:cancel_input")
async def on_cancel_input(callback: CallbackQuery, config: AppConfig, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("⚙️ <b>Настройки бота</b>", parse_mode="HTML", reply_markup=settings_main_keyboard())
    await callback.answer("Отменено")


# ── Global Prompt ─────────────────────────────────────────────────────────────

@router.callback_query(F.data == "settings:prompt")
async def on_prompt_menu(callback: CallbackQuery, config: AppConfig, db: Database, state: FSMContext):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    current = await db.get_setting("global_prompt", config.global_prompt)
    await callback.message.edit_text(
        f"📝 <b>Текущий глобальный промт:</b>\n\n<i>{current[:500]}</i>\n\n"
        "Отправьте новый промт (системная инструкция для ИИ):",
        parse_mode="HTML",
        reply_markup=cancel_keyboard(),
    )
    await state.set_state(SettingStates.waiting_global_prompt)
    await callback.answer()


@router.message(SettingStates.waiting_global_prompt)
async def receive_global_prompt(message: Message, config: AppConfig, db: Database, state: FSMContext):
    if not _is_admin(message.from_user.id, config.admin_id):
        return
    await db.set_setting("global_prompt", message.text)
    await state.clear()
    await message.answer(
        "✅ Глобальный промт обновлён!",
        reply_markup=settings_main_keyboard(),
        parse_mode="HTML",
    )


# ── Default Provider ──────────────────────────────────────────────────────────

@router.callback_query(F.data == "settings:provider")
async def on_provider_menu(callback: CallbackQuery, config: AppConfig, db: Database):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    current = await db.get_setting("default_provider", config.default_provider)
    await callback.message.edit_text(
        f"🤖 <b>Провайдер по умолчанию:</b> <code>{current}</code>\n\nВыберите нового:",
        parse_mode="HTML",
        reply_markup=provider_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("set_provider:"))
async def on_set_provider(callback: CallbackQuery, config: AppConfig, db: Database):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    provider = callback.data.split(":")[1]
    await db.set_setting("default_provider", provider)
    config.default_provider = provider
    await callback.message.edit_text(
        f"✅ Провайдер изменён на <b>{provider}</b>",
        parse_mode="HTML",
        reply_markup=settings_main_keyboard(),
    )
    await callback.answer()


# ── API Keys ──────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "settings:keys")
async def on_keys_menu(callback: CallbackQuery, config: AppConfig):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    await callback.message.edit_text(
        "🔑 <b>API ключи</b>\n\n⚠️ Ключи хранятся в зашифрованном виде в базе данных.\nВыберите, какой ключ обновить:",
        parse_mode="HTML",
        reply_markup=api_keys_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("set_key:"))
async def on_set_key_start(callback: CallbackQuery, config: AppConfig, state: FSMContext):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    provider = callback.data.split(":")[1]
    await state.update_data(key_provider=provider)
    provider_name = "Anthropic (Claude)" if provider == "claude" else "OpenAI (ChatGPT + DALL-E)"
    await callback.message.edit_text(
        f"🔑 Введите новый API ключ для <b>{provider_name}</b>:\n\n"
        "<i>Сообщение с ключом будет немедленно удалено из чата.</i>",
        parse_mode="HTML",
        reply_markup=cancel_keyboard(),
    )
    await state.set_state(SettingStates.waiting_api_key_value)
    await callback.answer()


@router.message(SettingStates.waiting_api_key_value)
async def receive_api_key(
    message: Message,
    config: AppConfig,
    db: Database,
    state: FSMContext,
):
    if not _is_admin(message.from_user.id, config.admin_id):
        return

    data = await state.get_data()
    provider = data.get("key_provider", "claude")
    api_key = message.text.strip()

    # Delete message with key immediately for security
    try:
        await message.delete()
    except Exception:
        pass

    await db.set_setting(f"api_key_{provider}", api_key)

    # Update live config so new key is used immediately
    from bot.services.ai_provider import ProviderFactory
    if provider == "claude":
        config.claude.api_key = api_key
    else:
        config.chatgpt.api_key = api_key

    await state.clear()
    confirm_msg = await message.answer(
        f"✅ API ключ для <b>{'Claude' if provider == 'claude' else 'OpenAI'}</b> обновлён!\n"
        "(Ключ надёжно сохранён в базе данных)",
        parse_mode="HTML",
        reply_markup=settings_main_keyboard(),
    )


# ── Schedule (delay hours) ────────────────────────────────────────────────────

@router.callback_query(F.data == "settings:schedule")
async def on_schedule_menu(callback: CallbackQuery, config: AppConfig, db: Database, state: FSMContext):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    current = await db.get_setting("schedule_delay_hours", config.scheduling.default_delay_hours)
    await callback.message.edit_text(
        f"⏰ <b>Задержка публикации:</b> <code>{current} ч</code>\n\n"
        "Введите количество часов (от 1 до 168):",
        parse_mode="HTML",
        reply_markup=cancel_keyboard(),
    )
    await state.set_state(SettingStates.waiting_schedule_hours)
    await callback.answer()


@router.message(SettingStates.waiting_schedule_hours)
async def receive_schedule_hours(message: Message, config: AppConfig, db: Database, state: FSMContext):
    if not _is_admin(message.from_user.id, config.admin_id):
        return
    try:
        hours = int(message.text.strip())
        if not 1 <= hours <= 168:
            raise ValueError
    except ValueError:
        await message.answer("❌ Введите число от 1 до 168.")
        return
    await db.set_setting("schedule_delay_hours", hours)
    config.scheduling.default_delay_hours = hours
    await state.clear()
    await message.answer(
        f"✅ Задержка изменена на <b>{hours} ч</b>",
        parse_mode="HTML",
        reply_markup=settings_main_keyboard(),
    )


# ── Topics menu ───────────────────────────────────────────────────────────────

@router.callback_query(F.data == "settings:topics")
async def on_topics_menu(callback: CallbackQuery, config: AppConfig, db: Database):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    topics = await db.get_all_topics()
    await callback.message.edit_text(
        "📋 <b>Управление темами</b>\n\nВыберите тему для редактирования или добавьте новую:",
        parse_mode="HTML",
        reply_markup=topics_keyboard(topics),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("topic:view:"))
async def on_topic_view(callback: CallbackQuery, config: AppConfig, db: Database):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    topic_name = callback.data.split("topic:view:")[1]
    topic = await db.get_topic(topic_name)
    if not topic:
        await callback.answer("Тема не найдена", show_alert=True)
        return

    provider = topic.get("provider") or "default"
    cron = topic.get("schedule") or "не задано"
    enabled = bool(topic.get("enabled", 1))
    prompt_preview = (topic.get("prompt") or "—")[:200]

    text = (
        f"📌 <b>{topic_name}</b>\n\n"
        f"🤖 Провайдер: <code>{provider}</code>\n"
        f"⏰ Расписание: <code>{cron}</code>\n"
        f"{'✅ Включена' if enabled else '⏸️ Отключена'}\n\n"
        f"📝 <b>Промт:</b>\n<i>{prompt_preview}</i>"
    )
    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=topic_detail_keyboard(topic_name, enabled),
    )
    await callback.answer()


# ── Add topic ─────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "topic:add")
async def on_topic_add(callback: CallbackQuery, config: AppConfig, state: FSMContext):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    await callback.message.edit_text(
        "➕ <b>Новая тема</b>\n\nВведите название темы:",
        parse_mode="HTML",
        reply_markup=cancel_keyboard(),
    )
    await state.set_state(SettingStates.waiting_topic_name)
    await callback.answer()


@router.message(SettingStates.waiting_topic_name)
async def receive_topic_name(message: Message, config: AppConfig, db: Database, state: FSMContext):
    if not _is_admin(message.from_user.id, config.admin_id):
        return
    name = message.text.strip()
    existing = await db.get_topic(name)
    if existing:
        await message.answer(f"❌ Тема «{name}» уже существует. Введите другое название.")
        return
    await state.update_data(new_topic_name=name)
    await state.set_state(SettingStates.waiting_topic_prompt)
    await message.answer(
        f"📝 Введите промт для темы «<b>{name}</b>»:\n\n"
        "<i>Это инструкция для ИИ, что именно написать. Например: «Напиши пост о новостях AI»</i>",
        parse_mode="HTML",
        reply_markup=cancel_keyboard(),
    )


@router.message(SettingStates.waiting_topic_prompt)
async def receive_topic_prompt(message: Message, config: AppConfig, db: Database, state: FSMContext):
    if not _is_admin(message.from_user.id, config.admin_id):
        return
    data = await state.get_data()
    name = data.get("new_topic_name") or data.get("editing_topic_name")
    is_editing = bool(data.get("editing_topic_name"))

    if is_editing:
        await db.upsert_topic(name, prompt=message.text.strip())
        await state.clear()
        topic = await db.get_topic(name)
        await message.answer(
            f"✅ Промт темы «<b>{name}</b>» обновлён!",
            parse_mode="HTML",
            reply_markup=topic_detail_keyboard(name, bool(topic.get("enabled", 1))),
        )
    else:
        await state.update_data(new_topic_prompt=message.text.strip())
        await state.set_state(SettingStates.waiting_topic_img_prompt)
        await message.answer(
            "🖼️ Введите промт для <b>генерации изображения</b>:\n\n"
            "<i>Описание на английском для DALL-E. Например: «Futuristic AI technology, digital art»</i>",
            parse_mode="HTML",
            reply_markup=cancel_keyboard(),
        )


@router.message(SettingStates.waiting_topic_img_prompt)
async def receive_topic_img_prompt(message: Message, config: AppConfig, db: Database, state: FSMContext):
    if not _is_admin(message.from_user.id, config.admin_id):
        return
    data = await state.get_data()
    name = data.get("new_topic_name") or data.get("editing_topic_name")
    is_editing = bool(data.get("editing_topic_name"))

    if is_editing:
        await db.upsert_topic(name, image_prompt=message.text.strip())
        await state.clear()
        topic = await db.get_topic(name)
        await message.answer(
            f"✅ Промт изображения для «<b>{name}</b>» обновлён!",
            parse_mode="HTML",
            reply_markup=topic_detail_keyboard(name, bool(topic.get("enabled", 1))),
        )
    else:
        await state.update_data(new_topic_img_prompt=message.text.strip())
        await state.set_state(SettingStates.waiting_topic_schedule)
        await message.answer(
            "⏰ Введите расписание в формате <b>cron</b>:\n\n"
            "Примеры:\n"
            "<code>0 9 * * 1</code> — каждый понедельник в 09:00 UTC\n"
            "<code>0 10 * * *</code> — каждый день в 10:00 UTC\n"
            "<code>0 */4 * * *</code> — каждые 4 часа\n\n"
            "Или отправьте <code>-</code> чтобы пропустить (только ручной запуск).",
            parse_mode="HTML",
            reply_markup=cancel_keyboard(),
        )


@router.message(SettingStates.waiting_topic_schedule)
async def receive_topic_schedule(
    message: Message,
    config: AppConfig,
    db: Database,
    state: FSMContext,
    scheduler: Scheduler,
):
    if not _is_admin(message.from_user.id, config.admin_id):
        return
    data = await state.get_data()
    name = data.get("new_topic_name") or data.get("editing_topic_name")
    is_editing = bool(data.get("editing_topic_name"))
    cron_val = None if message.text.strip() == "-" else message.text.strip()

    if is_editing:
        await db.upsert_topic(name, schedule=cron_val)
        topic = await db.get_topic(name)
        if cron_val and topic.get("enabled"):
            scheduler.update_topic_job(topic)
        elif not cron_val:
            scheduler.remove_topic_job(name)
        await state.clear()
        await message.answer(
            f"✅ Расписание для «<b>{name}</b>» обновлено!",
            parse_mode="HTML",
            reply_markup=topic_detail_keyboard(name, bool(topic.get("enabled", 1))),
        )
    else:
        new_topic = {
            "name": name,
            "prompt": data.get("new_topic_prompt"),
            "image_prompt": data.get("new_topic_img_prompt"),
            "schedule": cron_val,
            "provider": None,
            "enabled": True,
        }
        await db.upsert_topic(
            name,
            prompt=new_topic["prompt"],
            image_prompt=new_topic["image_prompt"],
            schedule=cron_val,
            provider=None,
            enabled=1,
        )
        if cron_val:
            topic_db = await db.get_topic(name)
            scheduler.update_topic_job(topic_db)
        await state.clear()
        await message.answer(
            f"✅ Тема «<b>{name}</b>» добавлена!\n"
            f"{'Расписание: ' + cron_val if cron_val else 'Только ручной запуск.'}",
            parse_mode="HTML",
            reply_markup=topics_keyboard(await db.get_all_topics()),
        )


# ── Topic editing ─────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("topic:edit_prompt:"))
async def on_edit_prompt(callback: CallbackQuery, config: AppConfig, state: FSMContext):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    topic_name = callback.data.split("topic:edit_prompt:")[1]
    await state.update_data(editing_topic_name=topic_name)
    await state.set_state(SettingStates.waiting_topic_prompt)
    await callback.message.edit_text(
        f"✏️ Введите новый промт для темы «<b>{topic_name}</b>»:",
        parse_mode="HTML",
        reply_markup=cancel_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("topic:edit_img_prompt:"))
async def on_edit_img_prompt(callback: CallbackQuery, config: AppConfig, state: FSMContext):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    topic_name = callback.data.split("topic:edit_img_prompt:")[1]
    await state.update_data(editing_topic_name=topic_name)
    await state.set_state(SettingStates.waiting_topic_img_prompt)
    await callback.message.edit_text(
        f"🖼️ Введите новый промт изображения для темы «<b>{topic_name}</b>» (на английском):",
        parse_mode="HTML",
        reply_markup=cancel_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("topic:edit_schedule:"))
async def on_edit_schedule(callback: CallbackQuery, config: AppConfig, state: FSMContext):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    topic_name = callback.data.split("topic:edit_schedule:")[1]
    await state.update_data(editing_topic_name=topic_name)
    await state.set_state(SettingStates.waiting_topic_schedule)
    await callback.message.edit_text(
        f"⏰ Введите новое расписание (cron) для «<b>{topic_name}</b>»:\n\n"
        "<code>0 9 * * 1</code> — понедельник 09:00 UTC\n"
        "Или <code>-</code> для отключения.",
        parse_mode="HTML",
        reply_markup=cancel_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("topic:edit_provider:"))
async def on_edit_topic_provider(callback: CallbackQuery, config: AppConfig):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    topic_name = callback.data.split("topic:edit_provider:")[1]
    await callback.message.edit_text(
        f"🤖 Выберите провайдера для темы «<b>{topic_name}</b>»:",
        parse_mode="HTML",
        reply_markup=topic_provider_keyboard(topic_name),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("topic:set_provider:"))
async def on_set_topic_provider(callback: CallbackQuery, config: AppConfig, db: Database):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    parts = callback.data.split(":")
    topic_name = parts[2]
    provider_val = parts[3]
    provider = None if provider_val == "default" else provider_val
    await db.upsert_topic(topic_name, provider=provider)
    topic = await db.get_topic(topic_name)
    await callback.message.edit_text(
        f"✅ Провайдер для «<b>{topic_name}</b>» → <b>{provider_val}</b>",
        parse_mode="HTML",
        reply_markup=topic_detail_keyboard(topic_name, bool(topic.get("enabled", 1))),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("topic:toggle:"))
async def on_topic_toggle(callback: CallbackQuery, config: AppConfig, db: Database, scheduler: Scheduler):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    topic_name = callback.data.split("topic:toggle:")[1]
    topic = await db.get_topic(topic_name)
    if not topic:
        await callback.answer("Тема не найдена", show_alert=True)
        return
    new_enabled = 0 if topic.get("enabled") else 1
    await db.upsert_topic(topic_name, enabled=new_enabled)
    if new_enabled and topic.get("schedule"):
        topic["enabled"] = 1
        scheduler.update_topic_job(topic)
    else:
        scheduler.remove_topic_job(topic_name)
    topic = await db.get_topic(topic_name)
    status = "включена ✅" if new_enabled else "отключена ⏸️"
    await callback.message.edit_reply_markup(
        reply_markup=topic_detail_keyboard(topic_name, bool(new_enabled))
    )
    await callback.answer(f"Тема «{topic_name}» {status}", show_alert=True)


@router.callback_query(F.data.startswith("topic:generate:"))
async def on_topic_generate(callback: CallbackQuery, config: AppConfig, scheduler: Scheduler):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    topic_name = callback.data.split("topic:generate:")[1]
    await callback.answer("⏳ Запускаю генерацию…")
    await callback.message.answer(f"⏳ Генерирую пост для «<b>{topic_name}</b>»…", parse_mode="HTML")
    try:
        await scheduler.trigger_topic_now(topic_name)
    except Exception as exc:
        await callback.message.answer(f"❌ Ошибка: <code>{exc}</code>", parse_mode="HTML")


@router.callback_query(F.data.startswith("topic:delete:"))
async def on_topic_delete(callback: CallbackQuery, config: AppConfig):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    topic_name = callback.data.split("topic:delete:")[1]
    await callback.message.edit_text(
        f"🗑️ Удалить тему «<b>{topic_name}</b>»? Это действие необратимо.",
        parse_mode="HTML",
        reply_markup=confirm_delete_keyboard(topic_name),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("topic:confirm_delete:"))
async def on_topic_confirm_delete(
    callback: CallbackQuery,
    config: AppConfig,
    db: Database,
    scheduler: Scheduler,
):
    if not _is_admin(callback.from_user.id, config.admin_id):
        return
    topic_name = callback.data.split("topic:confirm_delete:")[1]
    scheduler.remove_topic_job(topic_name)
    await db.delete_topic(topic_name)
    topics = await db.get_all_topics()
    await callback.message.edit_text(
        f"✅ Тема «<b>{topic_name}</b>» удалена.",
        parse_mode="HTML",
        reply_markup=topics_keyboard(topics),
    )
    await callback.answer()
