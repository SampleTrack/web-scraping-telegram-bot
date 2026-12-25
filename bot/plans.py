from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PremiumPlan:
    plan_id: str
    title: str
    days: int
    stars: int
    badge: str


PREMIUM_PLANS: tuple[PremiumPlan, ...] = (
    PremiumPlan(plan_id="7d", title="7 Days Starter", days=7, stars=50, badge="⭐"),
    PremiumPlan(plan_id="30d", title="30 Days Monthly", days=30, stars=150, badge="🔥"),
    PremiumPlan(plan_id="90d", title="90 Days Quarterly", days=90, stars=399, badge="💎"),
    PremiumPlan(plan_id="365d", title="365 Days Yearly", days=365, stars=1299, badge="👑"),
)

PLANS_BY_ID: dict[str, PremiumPlan] = {plan.plan_id: plan for plan in PREMIUM_PLANS}

PAYMENT_TERMS = (
    "⚠️ **Payment Terms & Refund Policy:**\n"
    "• Digital subscription activates **automatically** right after payment.\n"
    "• Telegram Stars (`⭐ XTR`) payments are **non-refundable** once activated.\n"
    "• Renewing early extends your existing expiry date."
)
