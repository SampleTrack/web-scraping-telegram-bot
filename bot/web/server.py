from __future__ import annotations

from aiohttp import web

from bot.utils.logger import get_logger

logger = get_logger(__name__)


async def _health_handler(_: web.Request) -> web.Response:
    return web.json_response({"status": "ok", "service": "web-scraping-telegram-bot"})


class HealthServer:
    """Minimal aiohttp HTTP server for Render port binding and UptimeRobot pings."""

    def __init__(self, host: str = "0.0.0.0", port: int = 8080) -> None:
        self.host = host
        self.port = port
        self._runner: web.AppRunner | None = None

    async def start(self) -> None:
        app = web.Application()
        app.router.add_get("/", _health_handler)
        app.router.add_get("/health", _health_handler)

        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, host=self.host, port=self.port)
        await site.start()
        logger.info("Health server listening on http://%s:%s", self.host, self.port)

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
            logger.info("Health server stopped.")
