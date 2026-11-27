import anvil.server
from anvil import *
from anvil.js import window

from ._anvil_designer import ItemOfferTemplate
from ... import items


class ItemOffer(ItemOfferTemplate):
    """The offer for one product (a book's PDF, a boost, a thank-you): price, what it is, the button to Stripe."""

    def __init__(self, code="", ref=None, back=None, **properties):
        super().__init__(**properties)
        self.code, self.ref = code, ref
        self.back = back or str(window.location.hash or "#")
        base = items.status(refresh=True)
        p = (base.get("products") or {}).get(code) or {}
        self.p, self.base = p, base
        price = float(p.get("price", 0))
        self.title_label.text = p.get("name", "")
        self.price_label.text = ("$%d" % price if price.is_integer() else "$%.2f" % price) + " once"
        self.desc_label.text = p.get("description", "")
        self.desc_label.visible = bool(p.get("description"))
        if p.get("kind") == "support":
            self.note_label.text = "Optional. It unlocks nothing; it keeps the app going."
            self.buy_button.text = "Send thanks"
        elif p.get("days"):
            self.note_label.text = "Runs for %d days from today." % p["days"]
        else:
            self.note_label.text = "Yours for good."
        self.test_note.visible = bool(base.get("test_mode"))
        if not base.get("gate"):
            self.buy_button.visible = False
            self.note_label.text = "Nothing is for sale right now."
        elif not base.get("signed_in") and not p.get("guest"):
            self.buy_button.text = "Sign in to buy"

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)

    @handle("buy_button", "click")
    def buy_button_click(self, **event_args):
        if not self.base.get("signed_in") and not self.p.get("guest"):
            self.raise_event("x-close-alert", value=None)
            window.location.hash = "#auth"
            return
        self.buy_button.enabled = False
        r = anvil.server.call("items_checkout", self.code, self.ref, self.back)
        if not r.get("ok"):
            self.buy_button.enabled = True
            self.message.text, self.message.visible = r.get("error") or "That didn't work.", True
            return
        window.location.href = r["url"]
