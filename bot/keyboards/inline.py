from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder


def approval_keyboard(post_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Принять", callback_data=f"approve:{post_id}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject:{post_id}"),
    )
    return builder.as_markup()


def settings_main_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="📝 Глобальный промт", callback_data="settings:prompt"))
    builder.row(InlineKeyboardButton(text="📋 Темы", callback_data="settings:topics"))
    builder.row(InlineKeyboardButton(text="🤖 Провайдер по умолчанию", callback_data="settings:provider"))
    builder.row(InlineKeyboardButton(text="🔑 API ключи", callback_data="settings:keys"))
    builder.row(InlineKeyboardButton(text="⏰ Расписание (часы откладывания)", callback_data="settings:schedule"))
    builder.row(InlineKeyboardButton(text="❌ Закрыть", callback_data="settings:close"))
    return builder.as_markup()


def provider_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🟣 Claude", callback_data="set_provider:claude"),
        InlineKeyboardButton(text="🟢 ChatGPT", callback_data="set_provider:chatgpt"),
    )
    builder.row(InlineKeyboardButton(text="⬅️ Назад", callback_data="settings:back"))
    return builder.as_markup()


def api_keys_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🟣 Ключ Anthropic (Claude)", callback_data="set_key:claude"))
    builder.row(InlineKeyboardButton(text="🟢 Ключ OpenAI (ChatGPT + DALL-E)", callback_data="set_key:openai"))
    builder.row(InlineKeyboardButton(text="⬅️ Назад", callback_data="settings:back"))
    return builder.as_markup()


def topics_keyboard(topics: list[dict]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for topic in topics:
        status = "✅" if topic.get("enabled") else "⏸️"
        builder.row(
            InlineKeyboardButton(
                text=f"{status} {topic['name']}",
                callback_data=f"topic:view:{topic['name']}",
            )
        )
    builder.row(InlineKeyboardButton(text="➕ Добавить тему", callback_data="topic:add"))
    builder.row(InlineKeyboardButton(text="⬅️ Назад", callback_data="settings:back"))
    return builder.as_markup()


def topic_detail_keyboard(topic_name: str, enabled: bool) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    toggle_label = "⏸️ Отключить" if enabled else "▶️ Включить"
    builder.row(InlineKeyboardButton(text="✏️ Промт", callback_data=f"topic:edit_prompt:{topic_name}"))
    builder.row(InlineKeyboardButton(text="🖼️ Промт изображения", callback_data=f"topic:edit_img_prompt:{topic_name}"))
    builder.row(InlineKeyboardButton(text="🤖 Провайдер", callback_data=f"topic:edit_provider:{topic_name}"))
    builder.row(InlineKeyboardButton(text="⏰ Расписание (cron)", callback_data=f"topic:edit_schedule:{topic_name}"))
    builder.row(InlineKeyboardButton(text=toggle_label, callback_data=f"topic:toggle:{topic_name}"))
    builder.row(InlineKeyboardButton(text="▶️ Запустить сейчас", callback_data=f"topic:generate:{topic_name}"))
    builder.row(InlineKeyboardButton(text="🗑️ Удалить", callback_data=f"topic:delete:{topic_name}"))
    builder.row(InlineKeyboardButton(text="⬅️ К темам", callback_data="settings:topics"))
    return builder.as_markup()


def topic_provider_keyboard(topic_name: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🟣 Claude", callback_data=f"topic:set_provider:{topic_name}:claude"),
        InlineKeyboardButton(text="🟢 ChatGPT", callback_data=f"topic:set_provider:{topic_name}:chatgpt"),
    )
    builder.row(
        InlineKeyboardButton(text="🔄 По умолчанию", callback_data=f"topic:set_provider:{topic_name}:default"),
    )
    builder.row(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"topic:view:{topic_name}"))
    return builder.as_markup()


def cancel_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="settings:cancel_input"))
    return builder.as_markup()


def confirm_delete_keyboard(topic_name: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Да, удалить", callback_data=f"topic:confirm_delete:{topic_name}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data=f"topic:view:{topic_name}"),
    )
    return builder.as_markup()
