"""One-time purchases of things (APP_MAKER money round 2, 2026-11-27): a book's PDF, a 7-day boost, a supporter
thank-you. SAME FILE IN EVERY APP (template-forms, copied by tools/payments_rollout.py); the catalogue lives in
items_config.py:

    PRODUCTS = {"book_pdf": {"name": "Print-ready PDF", "price": 12, "per_ref": True},
                "boost":    {"name": "Feature for 7 days", "price": 3, "per_ref": True, "days": 7},
                "thanks5":  {"name": "Say thanks", "price": 5, "kind": "support"}}
    per_ref  bought for one thing (pass ref = that thing's id); otherwise once per person
    days     the purchase lasts this many days (boosts); otherwise for good
    kind     "support": unlocks nothing (a thank-you); "unlock" (default)
    capture  "manual" (held for your review, up to 7 days) or "automatic"; default manual from $10, automatic below
    guest    True: can be bought without an account (supporter in apps with no sign-in)

Switching on: OFF until the App Secret `stripe_secret_key` (sk_/rk_). While off, owns() is True for "unlock" products,
so the app behaves as today, and nothing is for sale.

Server checks elsewhere:
    from . import ItemShop
    if not ItemShop.owns(user, "book_pdf", book_id): return <fail with Items.LOCKED_MESSAGE>
    ItemShop.active_refs("boost")   -> set of refs with a boost running (sort them first)
Webhook (optional): <app>/_/api/items/stripe, App Secret `stripe_webhook_secret`; events checkout.session.completed,
payment_intent.succeeded, payment_intent.canceled, charge.refunded, charge.dispute.created.
"""
import datetime as dt
import hashlib
import hmac
import json
import re
import time
import urllib.parse

import anvil.server
import anvil.users
from anvil.tables import app_tables

try:
    from . import items_config as CFG  # type: ignore
except ImportError:
    CFG = None

API = "https://api.stripe.com/v1/"
SETTING = "items"
HOLD_DAYS = 7
TOLERANCE = 300
GOOD = ("held", "paid", "granted")
LOCKED_MESSAGE = "This is a paid extra. Buy it once to use it."


def cfg(name, default):
    return getattr(CFG, name, default) if CFG is not None else default


def products():
    return dict(cfg("PRODUCTS", {}))


def product(code):
    p = products().get(code)
    if p is None:
        return None
    p = dict(p)
    p.setdefault("kind", "unlock")
    p.setdefault("capture", "manual" if float(p.get("price", 0)) >= 10 else "automatic")
    return p


def now():
    return dt.datetime.now(dt.timezone.utc)


def _aware(v):
    return v if v is None or v.tzinfo else v.replace(tzinfo=dt.timezone.utc)


def _iso(v):
    return _aware(v).isoformat() if isinstance(v, dt.datetime) else v


def _text(v, limit=200):
    return re.sub(r"\s+", " ", "" if v is None else str(v)).strip()[:limit]


def _fail(m):
    return {"ok": False, "error": m}


def _ok(**d):
    d["ok"] = True
    return d


def _is_admin(user):
    try:
        return bool(user is not None and user["is_admin"])
    except Exception:
        return False


def _require_admin():
    u = anvil.users.get_user()
    if not _is_admin(u):
        raise anvil.server.PermissionDenied("Only admins can do that.")
    return u


def _secret(name):
    try:
        import anvil.secrets
        return str(anvil.secrets.get_secret(name) or "").strip()
    except Exception:
        return ""


def stripe_key():
    k = _secret("stripe_secret_key")
    return k if re.match(r"^(sk|rk)_(live|test)_\w+", k) else ""


def _settings():
    row = app_tables.app_settings.get(key=SETTING)
    s = {"off": False}
    if row is not None and isinstance(row["value"], dict):
        s["off"] = bool(row["value"].get("off"))
    return s


def gate_on():
    return bool(stripe_key()) and not _settings()["off"]


def _stripe(path, fields=None, method="POST"):
    import anvil.http
    body = urllib.parse.urlencode([(k, v) for k, v in (fields or []) if v not in ("", None)])
    url = API + path + ("?" + body if method == "GET" and body else "")
    return anvil.http.request(url, method=method, data=None if method == "GET" else body, json=True,
                              headers={"Authorization": "Bearer " + stripe_key(),
                                       "Content-Type": "application/x-www-form-urlencoded"})


def user_ref(user):
    return re.sub(r"[^0-9]+", "_", user.get_id()).strip("_") if user is not None else "guest"


def user_from_ref(ref):
    m = re.fullmatch(r"(\d+)_(\d+)", ref or "")
    if not m:
        return None
    try:
        return app_tables.users.get_by_id("[%s,%s]" % m.groups())
    except Exception:
        return None


# ------------------------------------------------------------------------------------------------ ownership
def _live(row):
    if row["status"] not in GOOD:
        return False
    if row["expires"] and now() > _aware(row["expires"]):
        return False
    if row["status"] == "held" and row["created"] and now() - _aware(row["created"]) > dt.timedelta(days=HOLD_DAYS + 1):
        _sync(row)
        return row["status"] in GOOD
    return True


def owns(user, code, ref=None):
    """Has this person bought `code` (for `ref`)? True for every unlock product while the gate is off, and for admins."""
    p = product(code)
    if p is None:
        return False
    if not gate_on():
        return p["kind"] == "unlock"
    if user is None:
        return False
    if _is_admin(user) and p["kind"] == "unlock":
        return True
    q = {"user": user, "product": code}
    if p.get("per_ref"):
        q["ref"] = _text(ref, 120)
    return any(_live(r) for r in app_tables.item_purchases.search(**q))


def _bought(user, code, ref=None):
    """Bought for real (no admin shortcut, gate assumed on): used before checkout, so admins can test-buy."""
    p = product(code) or {}
    q = {"user": user, "product": code}
    if p.get("per_ref"):
        q["ref"] = _text(ref, 120)
    return any(_live(r) for r in app_tables.item_purchases.search(**q))


def active_refs(code):
    """Refs with a live purchase of `code` (e.g. the jobs boosted right now). Empty while the gate is off."""
    if not gate_on():
        return set()
    return {r["ref"] for r in app_tables.item_purchases.search(product=code) if r["ref"] and _live(r)}


def supporters():
    """Users who bought any support product (for a thank-you badge)."""
    codes = [c for c in products() if product(c)["kind"] == "support"]
    return {r["user"] for c in codes for r in app_tables.item_purchases.search(product=c) if r["user"] and _live(r)}


@anvil.server.callable
def items_status(code=None, ref=None):
    user = anvil.users.get_user()
    on = gate_on()
    out = {"gate": on, "test_mode": on and "_test_" in stripe_key(), "signed_in": user is not None,
           "admin": _is_admin(user), "products": {}}
    for c in ([code] if code else products().keys()):
        p = product(c)
        if p is None:
            continue
        out["products"][c] = {"name": p.get("name", c), "price": p.get("price", 0), "kind": p["kind"],
                              "days": p.get("days"), "per_ref": bool(p.get("per_ref")), "guest": bool(p.get("guest")),
                              "description": p.get("description", ""), "owned": owns(user, c, ref)}
    if on and _is_admin(user):
        out["to_review"] = len(app_tables.item_purchases.search(status="held"))
    return out


# ------------------------------------------------------------------------------------------------ checkout
@anvil.server.callable
def items_checkout(code, ref=None, back=""):
    """{url}: Stripe Checkout for one product. back = the page to return to (a #hash of this app)."""
    p = product(code)
    user = anvil.users.get_user()
    if p is None:
        return _fail("That isn't something we sell.")
    if not gate_on():
        return _fail("Nothing is for sale right now.")
    if user is None and not p.get("guest"):
        return _fail("Please sign in first.")
    ref = _text(ref, 120) if p.get("per_ref") else ""
    if p.get("per_ref") and not ref:
        return _fail("Choose what this is for first.")
    if p["kind"] == "unlock" and user is not None and _bought(user, code, ref):
        return _fail("You already have this.")
    origin = (anvil.server.get_app_origin() or "").rstrip("/")
    back = back if re.fullmatch(r"#[\w\-/.%]*", back or "") else "#"
    fields = [("mode", "payment"),
              ("success_url", origin + "/#item/{CHECKOUT_SESSION_ID}"),
              ("cancel_url", origin + "/" + back),
              ("client_reference_id", user_ref(user)),
              ("customer_email", (user["email"] or "") if user is not None else ""),
              ("payment_method_types[0]", "card"),
              ("line_items[0][quantity]", "1"),
              ("line_items[0][price_data][currency]", "usd"),
              ("line_items[0][price_data][unit_amount]", str(int(round(float(p.get("price", 0)) * 100)))),
              ("line_items[0][price_data][product_data][name]", "%s: %s" % (cfg("APP_NAME", "App"), p.get("name", code))),
              ("payment_intent_data[capture_method]", p["capture"]),
              ("payment_intent_data[metadata][item]", code),
              ("metadata[item]", code), ("metadata[ref]", ref), ("metadata[back]", back)]
    try:
        r = _stripe("checkout/sessions", fields)
    except Exception as e:
        print("Item checkout failed: %r" % (e,))
        return _fail("We couldn't reach the payment page. Please try again in a minute.")
    url = str(r.get("url") or "") if isinstance(r, dict) else ""
    return _ok(url=url) if url.startswith("https://") else _fail("We couldn't reach the payment page.")


def _status_from_intent(pi):
    return {"requires_capture": "held", "succeeded": "paid", "canceled": "cancelled"}.get((pi or {}).get("status"), "")


def _record(session, pi):
    sid = _text(session.get("id"), 120)
    meta = session.get("metadata") or {}
    code = _text(meta.get("item"), 60)
    p = product(code)
    if not sid or session.get("status") != "complete" or p is None:
        return None
    status = _status_from_intent(pi) or ("paid" if session.get("payment_status") == "paid" else "")
    if not status:
        return None
    row = app_tables.item_purchases.get(session=sid)
    if row is not None:
        if row["status"] in ("held", "paid") and status != row["status"]:
            row.update(status=status, updated=now())
        return row
    user = user_from_ref(_text(session.get("client_reference_id"), 80))
    email = _text(((session.get("customer_details") or {}).get("email")) or session.get("customer_email")).lower()
    if user is None and email:
        user = app_tables.users.get(email=email)
    days = p.get("days")
    return app_tables.item_purchases.add_row(
        user=user, email=email, product=code, ref=_text(meta.get("ref"), 120) or None, status=status,
        amount=session.get("amount_total") if isinstance(session.get("amount_total"), int) else None,
        currency=_text(session.get("currency"), 8).upper(), session=sid,
        payment_intent=_text((pi or {}).get("id") or session.get("payment_intent"), 120) or None,
        expires=now() + dt.timedelta(days=int(days)) if days else None, created=now(), updated=now(), note=None)


@anvil.server.callable
def items_confirm(session_id):
    sid = _text(session_id, 120)
    if not re.fullmatch(r"cs_(live|test)_\w+", sid) or not stripe_key():
        return _fail("That payment link isn't valid.")
    try:
        session = _stripe("checkout/sessions/" + sid, [("expand[]", "payment_intent")], method="GET")
    except Exception as e:
        print("Item confirm failed: %r" % (e,))
        return _fail("We couldn't check the payment yet. Refresh in a minute.")
    pi = session.get("payment_intent") if isinstance(session.get("payment_intent"), dict) else None
    row = _record(session, pi)
    if row is None:
        return _fail("Stripe hasn't confirmed this payment. If you were charged, it will show up soon.")
    p = product(row["product"]) or {}
    return _ok(status=row["status"], product=row["product"], name=p.get("name", ""), kind=p.get("kind", "unlock"),
               ref=row["ref"], back=(session.get("metadata") or {}).get("back") or "#")


def _sync(row):
    if not row["payment_intent"] or not stripe_key():
        return row
    try:
        pi = _stripe("payment_intents/" + row["payment_intent"], method="GET")
    except Exception as e:
        print("Item sync failed: %r" % (e,))
        return row
    st = _status_from_intent(pi)
    if st == "cancelled" and row["status"] == "held":
        st = "expired" if pi.get("cancellation_reason") == "automatic" else "cancelled"
    if st and st != row["status"] and row["status"] in ("held", "paid"):
        row.update(status=st, updated=now())
    return row


# ------------------------------------------------------------------------------------------------ webhook
def verify(raw, header, secret, at=None):
    if not header or not secret:
        return False
    parts = {}
    for kv in str(header).split(","):
        k, _, v = kv.strip().partition("=")
        parts.setdefault(k, []).append(v)
    try:
        t = int((parts.get("t") or ["0"])[0])
    except ValueError:
        return False
    if abs((at or time.time()) - t) > TOLERANCE:
        return False
    expected = hmac.new(secret.encode("utf-8"), str(t).encode("utf-8") + b"." + raw, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, v) for v in parts.get("v1", []))


def handle_event(event):
    kind = event.get("type")
    obj = (event.get("data") or {}).get("object") or {}
    if kind == "checkout.session.completed":
        if not (obj.get("metadata") or {}).get("item"):
            return "not ours"
        pi = None
        if obj.get("payment_intent") and stripe_key():
            try:
                pi = _stripe("payment_intents/" + str(obj["payment_intent"]), method="GET")
            except Exception:
                pi = None
        return "recorded" if _record(obj, pi) is not None else "waiting"
    intent = _text(obj.get("payment_intent") if kind.startswith("charge.") else obj.get("id"), 120)
    row = app_tables.item_purchases.get(payment_intent=intent) if intent else None
    if row is None:
        return "unknown"
    new = {"payment_intent.succeeded": "paid", "charge.dispute.created": "disputed"}.get(kind)
    if kind == "payment_intent.canceled":
        new = "expired" if obj.get("cancellation_reason") == "automatic" else "cancelled"
    if kind == "charge.refunded":
        new = "refunded" if obj.get("refunded") else None
    if new and row["status"] != new:
        row.update(status=new, updated=now())
        return new
    return "no change"


@anvil.server.http_endpoint("/items/stripe", methods=["POST"])
def items_webhook(**kw):
    b = anvil.server.request.body
    if b is None:
        raw = b""
    elif hasattr(b, "get_bytes"):
        raw = getattr(b, "get_bytes")()
    else:
        raw = b.encode("utf-8") if isinstance(b, str) else bytes(b)
    headers = {str(k).lower(): v for k, v in (anvil.server.request.headers or {}).items()}
    secret = _secret("stripe_webhook_secret")

    def reply(status, data):
        return anvil.server.HttpResponse(status, json.dumps(data), headers={"Content-Type": "application/json"})
    if not secret:
        return reply(503, {"error": "stripe_webhook_secret isn't set in App Secrets"})
    if not verify(raw, headers.get("stripe-signature"), secret):
        return reply(400, {"error": "bad signature"})
    try:
        event = json.loads(raw.decode("utf-8"))
    except ValueError:
        return reply(400, {"error": "bad json"})
    return reply(200, {"received": True, "result": handle_event(event)})


# ------------------------------------------------------------------------------------------------ admin
def _row(r):
    days_left = None
    if r["status"] == "held" and r["created"]:
        days_left = max(0, HOLD_DAYS - (now() - _aware(r["created"])).days)
    p = product(r["product"]) or {}
    return {"id": r.get_id(), "email": r["email"] or (r["user"]["email"] if r["user"] else ""), "product": r["product"],
            "name": p.get("name", r["product"]), "ref": r["ref"] or "", "status": r["status"],
            "amount": (r["amount"] or 0) / 100.0, "currency": r["currency"] or "", "created": _iso(r["created"]),
            "expires": _iso(r["expires"]), "days_left": days_left, "note": r["note"] or "",
            "payment_intent": r["payment_intent"] or ""}


@anvil.server.callable(require_user=True)
def admin_items():
    _require_admin()
    rows = sorted(app_tables.item_purchases.search(), key=lambda r: r["created"] or now(), reverse=True)
    return {"settings": _settings(), "key_set": bool(stripe_key()), "test_mode": "_test_" in stripe_key(),
            "gate": gate_on(), "webhook_set": bool(_secret("stripe_webhook_secret")),
            "webhook_url": (anvil.server.get_app_origin() or "").rstrip("/") + "/_/api/items/stripe",
            "products": {c: product(c) for c in products()}, "rows": [_row(r) for r in rows[:300]],
            "counts": {k: len([r for r in rows if r["status"] == k]) for k in
                       ("held", "paid", "granted", "cancelled", "expired", "refunded", "disputed")}}


@anvil.server.callable(require_user=True)
def admin_items_settings(changes):
    _require_admin()
    s = _settings()
    if "off" in (changes or {}):
        s["off"] = bool(changes["off"])
    row = app_tables.app_settings.get(key=SETTING)
    if row is None:
        app_tables.app_settings.add_row(key=SETTING, value=s)
    else:
        row["value"] = s
    return _ok(settings=s, gate=gate_on())


@anvil.server.callable(require_user=True)
def admin_items_action(row_id, action):
    """capture | cancel | refund | revoke | sync on one purchase."""
    _require_admin()
    try:
        r = app_tables.item_purchases.get_by_id(row_id)
    except Exception:
        r = None
    if r is None:
        return _fail("That purchase is gone.")
    pi = r["payment_intent"]
    try:
        if action == "capture":
            if r["status"] != "held" or not pi:
                return _fail("Only a held payment can be captured.")
            got = _stripe("payment_intents/%s/capture" % pi)
            if got.get("status") == "succeeded":
                r.update(status="paid", updated=now())
        elif action == "cancel":
            if r["status"] != "held" or not pi:
                return _fail("Only a held payment can be cancelled. Use Refund for a captured one.")
            _stripe("payment_intents/%s/cancel" % pi, [("cancellation_reason", "fraudulent")])
            r.update(status="cancelled", updated=now())
        elif action == "refund":
            if r["status"] != "paid" or not pi:
                return _fail("Only a captured payment can be refunded.")
            _stripe("refunds", [("payment_intent", pi)])
            r.update(status="refunded", updated=now())
        elif action == "revoke":
            if r["status"] != "granted":
                return _fail("Only something you gave for free can be taken back here.")
            r.update(status="revoked", updated=now())
        elif action == "sync":
            _sync(r)
        else:
            return _fail("Unknown action.")
    except Exception as e:
        print("Item %s failed: %r" % (action, e))
        return _fail("Stripe said no: %s" % (getattr(e, "content", None) or e,))
    return _ok(row=_row(r))


@anvil.server.callable(require_user=True)
def admin_items_grant(email, code, ref="", note=""):
    _require_admin()
    p = product(code)
    email = _text(email).lower()
    user = app_tables.users.get(email=email) if "@" in email else None
    if p is None:
        return _fail("Unknown product.")
    if user is None:
        return _fail("Nobody with that email has an account yet.")
    r = app_tables.item_purchases.add_row(
        user=user, email=email, product=code, ref=_text(ref, 120) or None, status="granted", amount=0, currency="",
        session=None, payment_intent=None, expires=now() + dt.timedelta(days=int(p["days"])) if p.get("days") else None,
        created=now(), updated=now(), note=_text(note, 300) or "Given by admin")
    return _ok(row=_row(r))
