"""The app starts here (anvil.yaml: startup module). Campfire has no accounts: set up the Privacy & Terms kit, then
open the page for the address in the browser bar (the fire, or how it works)."""
from . import legal, router
from . import session_guard

session_guard.start()  # an expired server session reloads quietly instead of "Session expired, refresh now"

LEGAL_THEME = {"accent": "#b4501a"}  # colours for the Privacy & Terms page (the ember of app.css, dark enough to read)

legal.setup(LEGAL_THEME)
from . import items  # payments: free until the App Secret stripe_secret_key is set
items.handle_return()
router.start()
