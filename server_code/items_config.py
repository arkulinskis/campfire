"""What THIS app sells one at a time (Items.py is the same in every app; this file is the app's own).

PRODUCTS = {code: {...}}:
    name         shown on the offer and on Stripe       price     USD, once
    description  one short line for the offer            per_ref   True: bought for one thing (a book, a job)
    days         lasts this many days (boosts)           kind      "unlock" (default) or "support" (unlocks nothing)
    capture      "manual" (held for review) / "automatic"; default manual from $10, automatic below
    guest        True: no account needed (supporter buttons in apps without sign-in)
Written by tools/payments_rollout.py; edit freely afterwards.
"""
APP_NAME = "Campfire"
PRODUCTS = {
    "thanks5": {"name": "Say thanks", "price": 5, "kind": "support", "guest": True,
                "description": "Helps keep Campfire free. Unlocks nothing."},
    "thanks15": {"name": "Big thanks", "price": 15, "kind": "support", "guest": True, "capture": "automatic",
                 "description": "Helps keep Campfire free. Unlocks nothing."},
}
# capture automatic: Campfire has no admin page to review held payments (see them in Stripe and item_purchases).
# Plan (money/lifetime/plan.json): Supporter, $5 / $15 once, no account needed. Replace PRODUCTS to match.
