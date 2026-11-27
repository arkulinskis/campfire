"""One-time purchases on the page side (server: ItemShop.py; same file in every app).

    items.gate_on()                       True once a Stripe key is set (show prices / buy buttons only then)
    items.owns("book_pdf", book_id)       has this person bought it (True for unlock products while the gate is off)
    items.gate("book_pdf", book_id)       True if owned; otherwise shows the offer for it and returns False
    items.offer("boost", job_id, back="#job/12")   shows the offer (boosts, supporter buttons)
    items.handle_return()                 call once at start-up, before router.start(): finishes #item/<session>
The server must check too (ItemShop.owns(...)); the page check gives a friendly offer, not security.
"""
import anvil.server
from anvil.js import window

from . import state

_s: dict = {"base": None, "who": None}
_owned: dict = {}   # (code, ref) -> bool, for per-thing products


def _who():
    try:
        m = state.me()
        return ((m or {}).get("id") or (m or {}).get("email")) if m else None
    except Exception:
        return None


def status(refresh=False):
    who = _who()
    if refresh or _s["base"] is None or who != _s["who"]:
        _s["who"] = who
        _owned.clear()
        try:
            _s["base"] = anvil.server.call("items_status")
        except Exception as e:
            print("items_status failed: %r" % (e,))
            _s["base"] = {"gate": False, "products": {}}
    return _s["base"]


def reset():
    _s["base"] = None


def gate_on():
    return bool(status().get("gate"))


def owns(code, ref=None):
    base = status()
    p = (base.get("products") or {}).get(code) or {}
    if not base.get("gate"):
        return p.get("kind", "unlock") == "unlock"
    if not p.get("per_ref"):
        return bool(p.get("owned"))
    key = (code, str(ref))
    if key not in _owned:
        try:
            _owned[key] = bool(anvil.server.call("items_status", code, ref)["products"][code]["owned"])
        except Exception:
            _owned[key] = False
    return _owned[key]


def offer(code, ref=None, back=None):
    from anvil import alert
    from .Dialogs.ItemOffer import ItemOffer
    alert(ItemOffer(code=code, ref=ref, back=back), buttons=[], role="app-dialog")


def gate(code, ref=None, back=None):
    if owns(code, ref):
        return True
    offer(code, ref, back)
    return False


def handle_return():
    h = str(window.location.hash or "")
    if not h.startswith("#item/"):
        return
    r = anvil.server.call("items_confirm", h[len("#item/"):].split("?")[0])
    back = "#"
    if r.get("ok"):
        back = r.get("back") or "#"
        if r.get("kind") == "support":
            state.toast("Thank you so much for your support!", "ok")
        elif r.get("status") == "paid":
            state.toast("Thank you! %s is yours." % (r.get("name") or "It"), "ok")
        else:
            state.toast("Thank you! %s is yours while we check the payment (usually within a day)." % (r.get("name") or "It"), "ok")
    else:
        state.toast(r.get("error") or "We couldn't check the payment yet.", "error")
    window.history.replaceState(None, "", back)
    status(refresh=True)
