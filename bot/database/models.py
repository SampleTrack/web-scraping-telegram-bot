from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import secrets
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


def _utc_today_str() -> str:
    return _utc_now().strftime("%Y-%m-%d")


def _ensure_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


@dataclass(frozen=True)
class QuotaResult:
    allowed: bool
    used: int
    limit: int
    is_premium: bool
    premium_until: datetime | None = None

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.used)


@dataclass(frozen=True)
class PlanStatus:
    is_premium: bool
    premium_until: datetime | None
    daily_used: int
    daily_limit: int
    total_unlocks: int

    @property
    def daily_remaining(self) -> int:
        return max(0, self.daily_limit - self.daily_used)


class UserRepository:
    """CRUD helpers for the `users` collection."""

    @staticmethod
    def _collection() -> AsyncIOMotorCollection:
        return db.database["users"]

    @staticmethod
    def is_premium_doc(doc: dict[str, Any] | None, now: datetime | None = None) -> bool:
        if not doc:
            return False
        until = _ensure_aware(doc.get("premium_until"))
        if until is None:
            return False
        return until > (now or _utc_now())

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
                    "daily_usage_count": 0,
                    "daily_usage_date": _utc_today_str(),
                    "total_unlocks": 0,
                    "premium_until": None,
                    "expiry_reminded": False,
                },
            },
            upsert=True,
        )
        return result.upserted_id is not None

    @classmethod
    async def get_user(cls, user_id: int) -> dict[str, Any] | None:
        return await cls._collection().find_one({"user_id": user_id})

    @classmethod
    async def get_plan_status(cls, user_id: int, daily_limit: int) -> PlanStatus:
        doc = await cls.get_user(user_id)
        today = _utc_today_str()
        is_prem = cls.is_premium_doc(doc)
        until = _ensure_aware(doc.get("premium_until")) if doc else None

        used_today = 0
        total_unlocks = 0
        if doc:
            total_unlocks = int(doc.get("total_unlocks", 0))
            if doc.get("daily_usage_date") == today:
                used_today = int(doc.get("daily_usage_count", 0))

        return PlanStatus(
            is_premium=is_prem,
            premium_until=until,
            daily_used=used_today,
            daily_limit=daily_limit,
            total_unlocks=total_unlocks,
        )

    @classmethod
    async def consume_daily_quota(cls, user_id: int, daily_limit: int) -> QuotaResult:
        """Check and consume 1 mirror-link unlock for the current UTC day."""
        now = _utc_now()
        today = _utc_today_str()
        doc = await cls.get_user(user_id)

        if cls.is_premium_doc(doc, now):
            await cls._collection().update_one(
                {"user_id": user_id},
                {"$inc": {"total_unlocks": 1}, "$set": {"last_seen_at": now}},
            )
            return QuotaResult(
                allowed=True,
                used=0,
                limit=daily_limit,
                is_premium=True,
                premium_until=_ensure_aware(doc.get("premium_until")) if doc else None,
            )

        current_used = 0
        if doc and doc.get("daily_usage_date") == today:
            current_used = int(doc.get("daily_usage_count", 0))

        if current_used >= daily_limit:
            return QuotaResult(
                allowed=False,
                used=current_used,
                limit=daily_limit,
                is_premium=False,
            )

        new_used = current_used + 1
        await cls._collection().update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "daily_usage_date": today,
                    "daily_usage_count": new_used,
                    "last_seen_at": now,
                },
                "$inc": {"total_unlocks": 1},
                "$setOnInsert": {"user_id": user_id, "created_at": now},
            },
            upsert=True,
        )
        return QuotaResult(
            allowed=True,
            used=new_used,
            limit=daily_limit,
            is_premium=False,
        )

    @classmethod
    async def grant_premium(cls, user_id: int, days: int) -> datetime:
        """Grant or extend a user's Premium plan by `days` days."""
        now = _utc_now()
        doc = await cls.get_user(user_id)
        current_until = _ensure_aware(doc.get("premium_until")) if doc else None
        base = current_until if (current_until and current_until > now) else now
        new_until = base + timedelta(days=days)

        await cls._collection().update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "premium_until": new_until,
                    "expiry_reminded": False,
                    "last_seen_at": now,
                },
                "$setOnInsert": {
                    "user_id": user_id,
                    "created_at": now,
                    "daily_usage_count": 0,
                    "daily_usage_date": _utc_today_str(),
                    "total_unlocks": 0,
                },
            },
            upsert=True,
        )
        return new_until

    @classmethod
    async def revoke_premium(cls, user_id: int) -> bool:
        """Revoke a user's active Premium plan. Returns True if user existed."""
        result = await cls._collection().update_one(
            {"user_id": user_id},
            {"$set": {"premium_until": None, "expiry_reminded": False}},
        )
        return result.matched_count > 0

    @classmethod
    async def get_expiring_premium_users(cls, within_hours: int = 24) -> list[dict[str, Any]]:
        """Find Premium users expiring within `within_hours` who haven't been reminded yet."""
        now = _utc_now()
        cutoff = now + timedelta(hours=within_hours)
        cursor = cls._collection().find(
            {
                "user_id": {"$type": "number"},
                "premium_until": {"$gt": now, "$lte": cutoff},
                "expiry_reminded": {"$ne": True},
            }
        )
        return await cursor.to_list(length=200)

    @classmethod
    async def mark_expiry_reminded(cls, user_id: int) -> None:
        await cls._collection().update_one(
            {"user_id": user_id},
            {"$set": {"expiry_reminded": True}},
        )

    @classmethod
    async def get_stats(cls) -> dict[str, int]:
        """Return aggregate user & usage statistics for admin /stats."""
        now = _utc_now()
        today = _utc_today_str()
        col = cls._collection()

        total_users = await col.count_documents({"user_id": {"$type": "number"}})
        active_premium = await col.count_documents(
            {"user_id": {"$type": "number"}, "premium_until": {"$gt": now}}
        )
        pipeline = [
            {"$match": {"user_id": {"$type": "number"}, "daily_usage_date": today}},
            {"$group": {"_id": None, "today_unlocks": {"$sum": "$daily_usage_count"}}},
        ]
        agg = await col.aggregate(pipeline).to_list(length=1)
        today_unlocks = int(agg[0]["today_unlocks"]) if agg else 0

        return {
            "total_users": total_users,
            "active_premium": active_premium,
            "free_users": max(0, total_users - active_premium),
            "today_unlocks": today_unlocks,
        }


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


class PaymentRepository:
    """Tracks Telegram Stars payments and revenue stats."""

    @staticmethod
    def _collection() -> AsyncIOMotorCollection:
        return db.database["payments"]

    @classmethod
    async def record_payment(
        cls,
        *,
        user_id: int,
        plan_id: str,
        days: int,
        stars: int,
        charge_id: str,
    ) -> None:
        await cls._collection().insert_one(
            {
                "user_id": user_id,
                "plan_id": plan_id,
                "days": days,
                "stars": stars,
                "charge_id": charge_id,
                "created_at": _utc_now(),
            }
        )

    @classmethod
    async def get_revenue_stats(cls) -> dict[str, int]:
        pipeline = [
            {
                "$group": {
                    "_id": None,
                    "total_payments": {"$sum": 1},
                    "total_stars": {"$sum": "$stars"},
                }
            }
        ]
        agg = await cls._collection().aggregate(pipeline).to_list(length=1)
        if not agg:
            return {"total_payments": 0, "total_stars": 0}
        return {
            "total_payments": int(agg[0]["total_payments"]),
            "total_stars": int(agg[0]["total_stars"]),
        }


class InlineCacheRepository:
    """Stores short-lived token -> movie_url mappings for inline search deep-links."""

    @staticmethod
    def _collection() -> AsyncIOMotorCollection:
        return db.database["inline_cache"]

    @classmethod
    async def save_movie_url(cls, movie_url: str, title: str) -> str:
        token = secrets.token_urlsafe(8)
        await cls._collection().insert_one(
            {
                "_id": token,
                "url": movie_url,
                "title": title,
                "created_at": _utc_now(),
            }
        )
        return token

    @classmethod
    async def get_movie_url(cls, token: str) -> str | None:
        doc = await cls._collection().find_one({"_id": token})
        return str(doc["url"]) if doc and doc.get("url") else None
