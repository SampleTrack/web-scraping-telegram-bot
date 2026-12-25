from __future__ import annotations

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from bot.utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_SESSION_TTL_SECONDS = 3600  # 1 hour


class Database:
    """Manages the async Motor MongoDB client and collection indexes."""

    def __init__(self) -> None:
        self._client: AsyncIOMotorClient | None = None
        self._db: AsyncIOMotorDatabase | None = None

    @property
    def client(self) -> AsyncIOMotorClient:
        if self._client is None:
            raise RuntimeError("Database is not connected. Call connect() first.")
        return self._client

    @property
    def database(self) -> AsyncIOMotorDatabase:
        if self._db is None:
            raise RuntimeError("Database is not connected. Call connect() first.")
        return self._db

    async def connect(
        self,
        mongo_uri: str,
        db_name: str,
        session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
    ) -> None:
        """Connect to MongoDB Atlas, verify connectivity, and ensure indexes."""
        if self._client is not None:
            return

        logger.info("Connecting to MongoDB database '%s'...", db_name)
        self._client = AsyncIOMotorClient(
            mongo_uri,
            serverSelectionTimeoutMS=10_000,
        )
        self._db = self._client[db_name]

        # Verify connection
        await self._client.admin.command("ping")
        await self._ensure_indexes(session_ttl_seconds)
        logger.info("MongoDB connected and indexes verified.")

    async def _ensure_indexes(self, session_ttl_seconds: int) -> None:
        """Create required unique and TTL indexes."""
        users = self.database["users"]
        sessions = self.database["sessions"]

        user_id_filter = {"user_id": {"$type": "number"}}
        await users.create_index(
            "user_id",
            unique=True,
            partialFilterExpression=user_id_filter,
        )
        await sessions.create_index(
            "user_id",
            unique=True,
            partialFilterExpression=user_id_filter,
        )
        await sessions.create_index(
            "updated_at",
            expireAfterSeconds=session_ttl_seconds,
            name="session_ttl_idx",
        )
        inline_cache = self.database["inline_cache"]
        await inline_cache.create_index(
            "created_at",
            expireAfterSeconds=86400,
            name="inline_cache_ttl_idx",
        )

    async def close(self) -> None:
        """Close the MongoDB client connection."""
        if self._client is not None:
            self._client.close()
            self._client = None
            self._db = None
            logger.info("MongoDB connection closed.")


db = Database()
