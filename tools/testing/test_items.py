"""Tests for the one-time purchase kit (server_code/ItemShop.py). Same file in every app (tools/payments_rollout.py).

    python tools/testing/test_items.py      -> prints ALL OK, or the first failure
"""
import datetime as dt
import importlib
import json
import os
import pathlib
import shutil
import sys
import tempfile
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
_tmp = pathlib.Path(tempfile.mkdtemp())
shutil.copytree(PROJECT / "server_code", _tmp / "app")
(_tmp / "app" / "__init__.py").write_text("")
os.environ["ANVIL_APP_YAML"] = str(PROJECT / "anvil.yaml")
sys.path[:0] = [str(HERE / "mock"), str(_tmp)]
import anvil.http  # noqa: E402
import anvil.secrets  # noqa: E402
import anvil.server  # noqa: E402
import anvil.users  # noqa: E402
from anvil.tables import app_tables as T  # noqa: E402

I = importlib.import_module("app.ItemShop")
# the test's own catalogue (the app's items_config.py may sell other things)
I.CFG = type("Cfg", (), {"APP_NAME": "Test", "PRODUCTS": {
    "book_pdf": {"name": "PDF", "price": 12, "per_ref": True},
    "boost": {"name": "Boost", "price": 3, "per_ref": True, "days": 7},
    "thanks": {"name": "Thanks", "price": 5, "kind": "support", "guest": True}}})
F = {"pi": {}, "n": 0}


def fake(url, method, data):
    path = url.split("/v1/", 1)[1]
    form = dict(urllib.parse.parse_qsl(data or ""))
    if path == "checkout/sessions" and method == "POST":
        F["n"] += 1
        sid = "cs_test_%d" % F["n"]
        F[sid] = form
        return {"id": sid, "url": "https://checkout.stripe.com/c/pay/" + sid}
    if path.startswith("checkout/sessions/"):
        sid = path.split("/")[2].split("?")[0]
        form = F[sid]
        pid = "pi_" + sid[-1]
        st = F["pi"].setdefault(pid, "requires_capture" if form["payment_intent_data[capture_method]"] == "manual" else "succeeded")
        return {"id": sid, "status": "complete", "payment_status": "paid" if st == "succeeded" else "unpaid",
                "amount_total": int(form["line_items[0][price_data][unit_amount]"]), "currency": "usd",
                "client_reference_id": form["client_reference_id"], "customer_details": {"email": "a@example.com"},
                "metadata": {"item": form["metadata[item]"], "ref": form.get("metadata[ref]", ""),
                             "back": form.get("metadata[back]", "#")},
                "payment_intent": {"id": pid, "status": st}}
    if path.endswith("/capture"):
        F["pi"][path.split("/")[1]] = "succeeded"
        return {"status": "succeeded"}
    if path.endswith("/cancel"):
        F["pi"][path.split("/")[1]] = "canceled"
        return {"status": "canceled"}
    if path.startswith("payment_intents/"):
        st = F["pi"].get(path.split("/")[1].split("?")[0], "succeeded")
        return {"status": st, "cancellation_reason": "automatic" if st == "canceled" else None}
    if path == "refunds":
        return {"status": "succeeded"}
    raise anvil.http.HttpError(404, path)


anvil.http.REPLIES["https://api.stripe.com/v1/"] = fake


def as_user(row):
    anvil.users.CURRENT[0] = row
    if hasattr(anvil.server.session, "use"):
        anvil.server.session.use(row.get_id() if row is not None else None)


def check(c, what):
    if not c:
        raise AssertionError(what)


def main():
    a = T.users.add_row(email="a@example.com", enabled=True, is_admin=False)
    boss = T.users.add_row(email="boss@example.com", enabled=True, is_admin=True)
    anvil.secrets.SECRETS.clear()
    as_user(a)
    s = I.items_status()
    json.dumps(s)
    check(not s["gate"] and I.owns(a, "book_pdf", "b1") and not I.owns(a, "thanks"), "off: unlocks owned, support not")
    check(I.items_checkout("book_pdf", "b1")["ok"] is False and I.active_refs("boost") == set(), "nothing for sale")

    anvil.secrets.SECRETS["stripe_secret_key"] = "sk_test_x"
    check(not I.owns(a, "book_pdf", "b1") and I.owns(boss, "book_pdf", "b1"), "on: locked; admins own unlocks")
    check(I.items_checkout("book_pdf")["ok"] is False, "per_ref needs a ref")
    check(I.items_checkout("nope", "x")["ok"] is False, "unknown product")
    r = I.items_checkout("book_pdf", "b1", "#book/b1")
    check(r["ok"] and F["cs_test_1"]["payment_intent_data[capture_method]"] == "manual", "$12 is held for review")
    c = I.items_confirm("cs_test_1")
    check(c["ok"] and c["status"] == "held" and c["back"] == "#book/b1", "held: %r" % c)
    check(I.owns(a, "book_pdf", "b1") and not I.owns(a, "book_pdf", "b2"), "owned for that book only")
    check(I.items_confirm("cs_test_1")["ok"] and len(T.item_purchases.search()) == 1, "idempotent")

    # boost: automatic capture, expires
    I.items_checkout("boost", "job9")
    check(F["cs_test_2"]["payment_intent_data[capture_method]"] == "automatic", "$3 captured at once")
    check(I.items_confirm("cs_test_2")["status"] == "paid" and I.active_refs("boost") == {"job9"}, "boost live")
    T.item_purchases.get(product="boost")["expires"] = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)
    check(I.active_refs("boost") == set(), "boost expired")

    # guest supporter
    as_user(None)
    check(I.items_checkout("book_pdf", "b1")["ok"] is False, "guests can't buy non-guest items")
    check(I.items_checkout("thanks")["ok"], "guest supporter checkout")
    I.items_confirm("cs_test_3")
    check(len(T.item_purchases.search(product="thanks")) == 1, "guest support recorded")

    # admin: capture, cancel, refund, grant, dispute webhook
    as_user(boss)
    d = I.admin_items()
    json.dumps(d)
    held = [x for x in d["rows"] if x["status"] == "held"][0]
    check(held["days_left"] == 7 and I.admin_items_action(held["id"], "capture")["ok"], "capture")
    check(T.item_purchases.get(product="book_pdf")["status"] == "paid", "paid")
    check(I.handle_event({"type": "charge.dispute.created", "data": {"object": {"payment_intent": "pi_1"}}}) == "disputed"
          and not I.owns(a, "book_pdf", "b1"), "dispute locks")
    g = I.admin_items_grant("a@example.com", "book_pdf", "b7")
    check(g["ok"] and I.owns(a, "book_pdf", "b7"), "grant")
    check(I.admin_items_action(g["row"]["id"], "revoke")["ok"] and not I.owns(a, "book_pdf", "b7"), "revoke")
    I.admin_items_settings({"off": True})
    check(I.owns(a, "book_pdf", "zzz") and not I.gate_on(), "off switch")
    as_user(a)
    try:
        I.admin_items()
        check(False, "non-admin refused")
    except anvil.server.PermissionDenied:
        pass
    print("items: ALL OK")


if __name__ == "__main__":
    main()
