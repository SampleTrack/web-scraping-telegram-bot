from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PremiumPlan:
    plan_id: str
    title: str
    days: int
    stars: int
    badge: str


# Aligned with Telegram's purchasable Star packages (100, 250, 750 Stars).
# 7d (75 Stars) acts as a decoy so users naturally pick 30d (100 Stars - exact minimum bundle).
PREMIUM_PLANS: tuple[PremiumPlan, ...] = (
    PremiumPlan(plan_id="7d", title="7 Days Trial", days=7, stars=75, badge="⭐"),
    PremiumPlan(plan_id="30d", title="30 Days (Most Popular)", days=30, stars=100, badge="🔥"),
    PremiumPlan(plan_id="90d", title="90 Days (Best Value)", days=90, stars=250, badge="💎"),
    PremiumPlan(plan_id="365d", title="365 Days (VIP Yearly)", days=365, stars=750, badge="👑"),
)

PLANS_BY_ID: dict[str, PremiumPlan] = {plan.plan_id: plan for plan in PREMIUM_PLANS}

PAYMENT_TERMS = (
    "⚠️ **Payment Terms & Refund Policy:**\n"
    "• Digital subscription activates **automatically** right after payment.\n"
    "• Telegram Stars (`⭐ XTR`) payments are **non-refundable** once activated.\n"
    "• Renewing early extends your existing expiry date."
)
