import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).parent.parent
CONFIG_PATH = BASE_DIR / "config" / "config.yaml"
TOPICS_PATH = BASE_DIR / "config" / "topics.yaml"
DATA_DIR = BASE_DIR / "data"
IMAGES_DIR = BASE_DIR / "images"

DATA_DIR.mkdir(exist_ok=True)
IMAGES_DIR.mkdir(exist_ok=True)


@dataclass
class ClaudeConfig:
    api_key: str
    model: str = "claude-opus-4-7"
    max_tokens: int = 2048


@dataclass
class ChatGPTConfig:
    api_key: str
    model: str = "gpt-4o"
    max_tokens: int = 2048


@dataclass
class ImageConfig:
    provider: str = "dalle3"
    model: str = "dall-e-3"
    size: str = "1024x1024"
    quality: str = "standard"
    style: str = "vivid"


@dataclass
class SchedulingConfig:
    default_delay_hours: int = 8
    approve_delay_minutes: int = 5
    check_interval_minutes: int = 5


@dataclass
class AppConfig:
    bot_token: str
    channel_id: str
    admin_id: int
    default_provider: str
    claude: ClaudeConfig
    chatgpt: ChatGPTConfig
    image: ImageConfig
    scheduling: SchedulingConfig
    global_prompt: str
    encryption_key: Optional[str] = None

    @property
    def db_path(self) -> Path:
        return DATA_DIR / "bot.db"


def load_config() -> AppConfig:
    with open(CONFIG_PATH) as f:
        raw = yaml.safe_load(f)

    tg = raw.get("telegram", {})
    ai = raw.get("ai", {})
    img = raw.get("image", {})
    sched = raw.get("scheduling", {})

    claude_cfg = ai.get("claude", {})
    chatgpt_cfg = ai.get("chatgpt", {})

    return AppConfig(
        bot_token=os.getenv("TELEGRAM_BOT_TOKEN") or tg.get("bot_token", ""),
        channel_id=os.getenv("TELEGRAM_CHANNEL_ID") or str(tg.get("channel_id", "")),
        admin_id=int(os.getenv("TELEGRAM_ADMIN_ID") or tg.get("admin_id", 0)),
        default_provider=os.getenv("DEFAULT_AI_PROVIDER") or ai.get("default_provider", "claude"),
        claude=ClaudeConfig(
            api_key=os.getenv("ANTHROPIC_API_KEY") or claude_cfg.get("api_key", ""),
            model=claude_cfg.get("model", "claude-opus-4-7"),
            max_tokens=claude_cfg.get("max_tokens", 2048),
        ),
        chatgpt=ChatGPTConfig(
            api_key=os.getenv("OPENAI_API_KEY") or chatgpt_cfg.get("api_key", ""),
            model=chatgpt_cfg.get("model", "gpt-4o"),
            max_tokens=chatgpt_cfg.get("max_tokens", 2048),
        ),
        image=ImageConfig(
            provider=img.get("provider", "dalle3"),
            model=img.get("model", "dall-e-3"),
            size=img.get("size", "1024x1024"),
            quality=img.get("quality", "standard"),
            style=img.get("style", "vivid"),
        ),
        scheduling=SchedulingConfig(
            default_delay_hours=int(
                os.getenv("SCHEDULE_DELAY_HOURS") or sched.get("default_delay_hours", 8)
            ),
            approve_delay_minutes=int(
                os.getenv("APPROVE_DELAY_MINUTES") or sched.get("approve_delay_minutes", 5)
            ),
            check_interval_minutes=sched.get("check_interval_minutes", 5),
        ),
        global_prompt=raw.get("global_prompt", ""),
        encryption_key=os.getenv("ENCRYPTION_KEY"),
    )


def load_topics_yaml() -> list[dict]:
    if not TOPICS_PATH.exists():
        return []
    with open(TOPICS_PATH) as f:
        data = yaml.safe_load(f)
    return data.get("topics", [])
