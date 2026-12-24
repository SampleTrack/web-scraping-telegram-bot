from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from motor.motor_asyncio import AsyncIOMotorCollection

from bot.database.mongo import db


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class UserSession:
    """Represents a user's active multi-step scraping session."""

    user_id: int
    current_step: int = 1
    selections: dict[str, dict[str, Any]] = field(default_factory=dict)
    cookies: dict[str, str] = field(default_factory=dict)
    options_cache: list[dict[str, Any]] = field(default_factory=list)
    updated_at: datetime = field(default_factory=_utc_now)

    def to_doc(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "current_step": self.current_step,
            "selections": self.selections,
            "cookies": self.cookies,
            "options_cache": self.options_cache,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_doc(cls, doc: dict[str, Any]) -> "UserSession":
        return cls(
            user_id=int(doc["user_id"]),
            current_step=int(doc.get("current_step", 1)),
            selections=dict(doc.get("selections") or {}),
            cookies=dict(doc.get("cookies") or {}),
            options_cache=list(doc.get("options_cache") or []),
            updated_at=doc.get("updated_at") or _utc_now(),
        )


class UserRepository:
    """CRUD helpers for the `users` collection."""

    @staticmethod
    def _collection() -> AsyncIOMotorCollection:
        return db.database["users"]

    @classmethod
    async def upsert_user(
        cls,
        user_id: int,
        username: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> bool:
        """Create or update Telegram user metadata; returns True if this is a brand-new user."""
        now = _utc_now()
        result = await cls._collection().update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "username": username,
                    "first_name": first_name,
                    "last_name": last_name,
                    "last_seen_at": now,
                },
                "$setOnInsert": {
                    "user_id": user_id,
                    "created_at": now,
                },
            },
            upsert=True,
        )
        return result.upserted_id is not None

    @classmethod
    async def get_user(cls, user_id: int) -> dict[str, Any] | None:
        return await cls._collection().find_one({"user_id": user_id})


class SessionRepository:
    """CRUD helpers for the `sessions` collection."""

    @staticmethod
    def _collection() -> AsyncIOMotorCollection:
        return db.database["sessions"]

    @classmethod
    async def get_session(cls, user_id: int) -> UserSession | None:
        doc = await cls._collection().find_one({"user_id": user_id})
        if doc is None:
            return None
        return UserSession.from_doc(doc)

    @classmethod
    async def create_or_reset_session(cls, user_id: int) -> UserSession:
        session = UserSession(user_id=user_id, current_step=1, updated_at=_utc_now())
        await cls._collection().replace_one(
            {"user_id": user_id},
            session.to_doc(),
            upsert=True,
        )
        return session

    @classmethod
    async def save_session(cls, session: UserSession) -> UserSession:
        session.updated_at = _utc_now()
        await cls._collection().replace_one(
            {"user_id": session.user_id},
            session.to_doc(),
            upsert=True,
        )
        return session

    @classmethod
    async def update_step_state(
        cls,
        user_id: int,
        *,
        current_step: int,
        selections: dict[str, dict[str, Any]] | None = None,
        cookies: dict[str, str] | None = None,
        options_cache: list[dict[str, Any]] | None = None,
    ) -> UserSession:
        """Update specific fields of a user's session and refresh TTL timestamp."""
        update_fields: dict[str, Any] = {
            "current_step": current_step,
            "updated_at": _utc_now(),
        }
        if selections is not None:
            update_fields["selections"] = selections
        if cookies is not None:
            update_fields["cookies"] = cookies
        if options_cache is not None:
            update_fields["options_cache"] = options_cache

        doc = await cls._collection().find_one_and_update(
            {"user_id": user_id},
            {"$set": update_fields},
            upsert=True,
            return_document=True,
        )
        return UserSession.from_doc(doc)

    @classmethod
    async def delete_session(cls, user_id: int) -> None:
        await cls._collection().delete_one({"user_id": user_id})


class SettingsRepository:
    """CRUD helpers for dynamic bot settings (e.g. active website base_url)."""

    @staticmethod
    def _collection() -> AsyncIOMotorCollection:
        return db.database["settings"]

    @classmethod
    async def get_base_url(cls, default_url: str) -> str:
        doc = await cls._collection().find_one({"_id": "base_url"})
        if doc and doc.get("value"):
            return str(doc["value"]).strip().rstrip("/")
        return default_url.strip().rstrip("/")

    @classmethod
    async def set_base_url(cls, new_url: str, updated_by: int) -> str:
        cleaned = new_url.strip().rstrip("/")
        await cls._collection().update_one(
            {"_id": "base_url"},
            {
                "$set": {
                    "value": cleaned,
                    "updated_by": updated_by,
                    "updated_at": _utc_now(),
                }
            },
            upsert=True,
        )
        return cleaned
