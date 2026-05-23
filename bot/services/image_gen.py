import uuid
from pathlib import Path

import aiofiles
import aiohttp
from openai import AsyncOpenAI

from bot.config import AppConfig, IMAGES_DIR


class ImageGenerator:
    def __init__(self, config: AppConfig):
        self._config = config
        self._client: AsyncOpenAI | None = None

    def _get_client(self) -> AsyncOpenAI:
        if self._client is None:
            self._client = AsyncOpenAI(api_key=self._config.chatgpt.api_key)
        return self._client

    def refresh_client(self) -> None:
        self._client = None

    async def generate(self, prompt: str) -> Path:
        """Generate image with DALL-E 3, download it, return local path."""
        img_cfg = self._config.image
        client = self._get_client()

        response = await client.images.generate(
            model=img_cfg.model,
            prompt=prompt,
            n=1,
            size=img_cfg.size,
            quality=img_cfg.quality,
            style=img_cfg.style,
        )
        image_url = response.data[0].url
        return await self._download(image_url)

    async def _download(self, url: str) -> Path:
        filename = f"{uuid.uuid4().hex}.png"
        dest = IMAGES_DIR / filename
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as resp:
                resp.raise_for_status()
                async with aiofiles.open(dest, "wb") as f:
                    await f.write(await resp.read())
        return dest
