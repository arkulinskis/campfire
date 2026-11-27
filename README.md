# Campfire

A real campfire, simulated live in the browser: flames from a GPU fluid simulation, crackles made by chance, logs that
dry, catch, char, glow and fall into the coals. You arrive in the dark beside a laid fire, strike a match, and tend it,
at one of three campsites. No accounts, no sign-up. Built on [Anvil](https://anvil.works) as native Anvil Forms; the
fire itself is a JavaScript engine (three.js r158 + Campfire's own simulation, world and sound) in `theme/assets/cf-*.js`.

- **App repo:** github.com/arkulinskis/campfire (branch `master`). Anvil pulls `master`.
- **Live:** https://campfire.anvil.app

## What it does

**The fire**
- Flames are a 2D combustion fluid simulation on the GPU (stable fluids, MacCormack advection, vorticity confinement,
  buoyancy, rising curl-noise turbulence, combustion expansion, open boundaries), run in 1-3 slices that face the
  camera (Horvath & Geiger 2009). Fuel enters from random spots on the burning logs. Colour = soot x blackbody
  (Planck + CIE 1931, Wyman 2013), faint blue where fresh gas burns, smoke lit from below, soft edges against the scene.
- Since 2026-11-11 the pressure is solved by a **multigrid V-cycle** (5-6 grids, 32-bit float) instead of 12-22
  Jacobi sweeps: the large-scale error in mass conservation is 5-17x smaller, so the plume necks, rolls up and puffs
  like a buoyant fire, for a third of the pixel work. The simulation runs on bare WebGL 2 (its own programs and
  one/two-channel textures, no allocations), noise comes from one small texture, and the light is read back through
  a pixel buffer + fence (no stall). Drawing: bicubic (B-spline) reconstruction, moved along the simulated velocity
  to the moment of the frame (smooth at a 30 Hz simulation tick), a burn-out edge wrinkled by rising detail noise.
- The simulation's own brightness is read back every two frames and drives the fire light (colour, intensity,
  position: the shadows move) and the coal light; the eye adapts (auto exposure) and partly white-balances to
  firelight. Shadows are soft: a twin of the light without shadows carries part of it (a fire is a wide lamp), and
  the light falls off with distance^1.6, so the nearest trees glow.
- Wood model: each log has a species (3 per place), moisture, ignition, mass and char; heat from flames + coals
  reaches it by position. Wet wood dries first (steam hiss, white smoke). Logs shrink, char with glowing alligator
  cracks, collapse into the coal bed; a teepee falls in; untended fires die down over ~30 min; a dead fire can be
  relit with a fresh handful of kindling.
- Sparks: motion-blurred, energy-conserving streaks, cooling by blackbody, carried by the plume and curl noise,
  bouncing on the ground; bursts on pops, log drops, stirring and collapses. Smoke puffs above the flames.
- Post: HDR (edges smoothed by 2x/4x multisampling on the finer tiers), physically based bloom, heat haze above the
  fire, AgX tone curve with a "punchy" look, vignette, film grain.
- Randomness from `crypto.getRandomValues` (xoshiro128**), so no two fires are the same.

**Sound (no recordings, Web Audio)**
- Fire after Farnell's *Designing Sound*: crackles from a synthesised bank, timed by a self-exciting (Hawkes) process
  per burning log and species, panned to the log; big pops throw sparks; hiss; lapping/roar following the flames'
  flicker; sap whistles; steam hiss for damp wood; match strike, log drop, stir, collapse.
- Night: crickets at Dolbear's law rate (forest, desert), wind gusts shared with the flames and the trees; reverb per
  place; things have a bearing (turn around and they move across your ears). Keeps going in background tabs.
  Forest: a brook (thousands of bubble tones, Minnaert / van den Doel), great horned owls that sometimes answer each
  other, twig snaps. Snow: ice singing/booms, wolves, a boreal owl's toots, frost cracks, the hush of falling snow.
  Desert: coyotes with canyon echo, a poorwill, the coffee pot simmering when the fire is hot, thunder long after
  far lightning, a note in the canyon wind.

**The night around it** (since 2026-11-11)
- Trees and shrubs lean and tremble in the wind that bends the flames (vertex-shader sway, each plant in its own rhythm).
- The sky: stars and Milky Way turn about the celestial pole at the true sidereal rate, the moon rides with them
  (it sets behind the canyon wall in the desert) and dims behind cloud; thin cloud drifts over; shooting stars;
  the slow parts are painted into cube maps a face at a time and cross-faded (`CF.Sky`).
- Weather with a state: cloud cover wanders; at the lakeshore snow starts and stops with it; mist sheets drift
  between the spruces and over the lake ice and catch the firelight; far lightning blinks beyond the canyon rim.
- Small lives: moths circle the light and wander off (forest), your breath shows in the cold about six times a
  minute (snow), steam rises from the pot's spout and dust hangs in the firelight (desert).

**Runs on what you have** (since 2026-11-11)
- Four tiers (`high`, `medium`, `low`, `lite`; Settings: Finest, Balanced, Light, Lightest). "Auto" guesses from the
  graphics chip's name, memory and cores (software rendering and old phone chips start on `lite`), then a governor
  watches frame time: it gives up render resolution, edge smoothing, simulation rate (60 -> 30 Hz) and finally a
  tier, checks each step actually helped (a 30-frame power-saving cap is recognised and everything put back),
  takes resolution back when there is room, and remembers the result for 14 days (`localStorage campfire.perf`).
- `lite`: one flame slice, matte materials, no sky reflections, the ground's pattern baked into a texture, cheaper
  cell noise: about 3x faster than the old lightest setting on a pixel-bound device (CPU rasteriser, phone size:
  310 ms -> 107 ms a frame; `low` 188 ms).
- Frames are capped near 60 a second on any screen (the old loop ran 240 on a 240 Hz one), 30 when a phone sits idle
  or the sleep timer is on, and none at all once the sleep timer has ended (a touch or a key wakes the fire).
- Trees are instanced (near ones detailed, far ones light), sorted near-first; the stone ring is one mesh.

**Three places** (`html[data-place]` also changes the accent colour and heading font)
- Boreal midnight: spruce, canvas tent, stump with axe, fireflies, Milky Way, no moon. Woods: pine, birch, maple.
- Lakeshore, first snow: frozen lake, far treeline, birches, overturned canoe, full moon, falling snow (some visits),
  northern lights (some visits). Woods: birch, spruce, ash.
- Desert canyon: canyon walls, boulders, dead juniper, bedroll, coffee pot, quarter moon, calmer wind. Woods:
  mesquite, juniper, piñon.

**The page**
- `#fire`: "Sit by the fire." + Strike a match (unlocks audio) -> controls: the three woods + Damp branch, Stir,
  place, sound, settings, full screen. Controls fade after 4.5 s of stillness. Keys L / S / M / F / P. Tap the
  flames to stir. Drag to walk around, wheel/pinch to lean in. Status line ("Burning well. · 12 minutes by the fire").
- "You and N others are by a fire right now": anonymous heartbeat (random code per page load, table `embers`).

**The circle: people around your fire** (since 2026-11-05)
- Everyone by a fire at the same campsite is seated in a circle of at most six (the fullest circle with room, else a
  new one), so hundreds of visitors make many small circles. The second person sits across the fire from the first.
- The others sit around your fire as figures wrapped in wool blankets (plaid or plain, beanies, hoods, brim hats in
  the desert) on log rounds (rocks in the desert; the second person on the seat log), lit only by the firelight.
  They breathe, warm their hands, glance at each other or at you, look up at the sky. Each gets an animal name for
  the visit (Fox, Heron, Wren...); their look comes from their random visit code. Nothing identifies anyone.
- Slow, not live: the browser checks in every 15 s with company (30 s alone, 60 s in a background tab) and plays
  what the circle did since, one thing at a time per person: a wave (to everyone, to one person, to you), a log
  tossed into the fire from where they sit (it lands in YOUR fire too, the same wood, damp or not), a stir.
- Wave: the Wave button (W) waves to everyone; press someone's name tag or tap them to wave to them; "Heron waves
  to you." comes with a Wave back button. A news line at the top (visible even while the controls are faded)
  says who sat down, left, waved, added a log or stirred. Your logs and stirs are shared with your circle.
- **The Circle button** (C, next to Wave) opens "Around the fire" (2026-11-18): seven gestures (wave, nod, clap,
  laugh, point at the stars, stretch, warm your hands; each with its own animation on the person), **three words**
  for the circle, which rise out of the flames with the speaker's name under them (and are read out to screen
  readers), and **your name** in the circle (instead of the animal name; remembered in this browser and asked for
  again on the next visit, if nobody else in the circle has it). A rename changes the name tag in place
  ("Fox is now called Sam.").
- **Kind words only**: names and messages go through a server-side filter (server_code/Profanity.py): swearing and
  slurs (English, plus common French, Spanish and Russian ones in Latin letters), sexual words, threats, links,
  emails and phone numbers are refused; l33t, repeated letters and spaced-out letters don't get past it, and
  harmless words that contain a bad one (Scunthorpe, therapist, fire retardant) do. One message every 5 s, 5 a minute.
- **Nothing plays twice**: every action carries a browser-made id (stored once, so a retried call or double click
  is one), the same gesture from the same seat within 3 s is one, a held key sends once, played news ids are kept
  for the whole visit, a person never queues the same gesture twice, and the visit code lives for the page load
  (back from About = same seat, not a second "ghost" one).
- **Tonight's question** (2026-11-20): one gentle question a night, the same for everyone (picked by the UTC day
  from 45 in `client_code/questions.py`), shown in the Circle dialog and in the news line a little after you first sit
  with company ("Tonight by the fire: A sound you miss? Answer in three words with Circle (C)."). Around real fires
  night talk turns to stories (Wiessner, PNAS 2014); the question gives a circle of strangers somewhere to start.
- **Invite a friend** (2026-11-20): the Circle dialog's "Invite a friend" shares (phone share sheet, else clipboard,
  else a link to copy) `#fire/<circle id>`. The link opens the intro with who is by that fire ("Sam and Heron are by
  this fire. There's a seat for you"), switches to that place, and striking the match seats the friend in that circle
  if a seat is free (else a normal seat and a line saying so). Server: `circle_invite` + `ember_heartbeat(circle=)`.
- No chat beyond the three words. News is kept for ten minutes (table `circle_news`, column `text` for the words).
- **Let it go** (2026-11-20, tray button "Let go", key G): write down a worry or something said today; "Give it to
  the fire" throws the paper slip into the flames, where it catches from below, curls, chars and goes up in a flare of
  sparks with a soft rush and crackles (engine `burnPaper`, CSS `.cf-paper`). The words never leave the browser: no
  server call, nothing stored, not shown to the circle.
- **Keep the screen on** (2026-11-20, Settings, on by default): a Screen Wake Lock while the fire burns, so a phone
  doesn't dim and lock after a minute; taken again when you come back to the tab, let go when the sleep timer has
  burned the fire down. Browsers without it just carry on.
- Settings dialog: fire / night volumes, wind (still / breeze / gusty), sleep timer (20/45/90 min, the fire burns down
  and the sound fades over the last 5 min, then drawing stops until you touch the screen), keep the fire going
  (auto-tend), picture (Auto / Finest / Balanced / Light / Lightest, with a note saying which is drawn).
- Place picker dialog with real renders of each place (`theme/assets/place-*.jpg`).
- `#about`: how it works, the Watch section (the YouTube pitch video rpmM41EGe1o behind a local cover `yt-cover.jpg`; the youtube-nocookie player loads only on click), the three places, things to try, questions, the research it stands on. The fire keeps
  burning (paused on screen, sound on) while it is open.
- Privacy & Terms (legal kit, no accounts) and Submit feedback (Prepsto `44beb5s`) in the intro, settings and footer.

## Supporter payments ($5 / $15, no account)

Nothing is locked. Once the App Secret `stripe_secret_key` is set, a small **Support Campfire** link appears in the
footer of the reading pages (never on the fire): a $5 or $15 thank-you through Stripe Checkout, no sign-in needed
(products in `server_code/items_config.py`, `"guest": True`, captured straight away). Campfire has no admin page, so
purchases show in the Stripe dashboard and in the `item_purchases` table. Off (the app exactly as before) until that
secret is set. Kit: `server_code/Items.py`, `client_code/items.py`, `Dialogs/ItemOffer` (shared, don't edit here;
`Dialogs/ItemSales` comes with the kit but is unused). Setup: `APP_MAKER/money/lifetime/STRIPE_SETUP.md`.

## Setting it up in Anvil (once)

1. Anvil editor: **Create app → Clone from GitHub**, paste `https://github.com/arkulinskis/campfire`.
2. Accept the **Schema Mismatch** alert with **"The schema of the source code is correct"** (creates `embers` and `circle_news`).
3. **Run**, then **Publish**. There is no Users service and nobody to sign up.

<!-- libraries:start -->
## Libraries and outside services

What this project uses besides its own code. Generated by `APP_MAKER/tools/libraries.py`; to change it, edit `APP_MAKER/libraries/catalog.py` and re-run the script.

| Name | How it gets in | Used here for |
|---|---|---|
| [three.js](https://threejs.org) r158 | Copied into the app | Draws 3D scenes in the browser: shapes, lights, cameras, textures and VR. |
| [YouTube embeds](https://developers.google.com/youtube/player_parameters) | Outside web service | Plays a YouTube video inside the page (the privacy-friendlier youtube-nocookie address). |
| [Google Fonts](https://fonts.google.com) | Loaded from a CDN | Cormorant Garamond, EB Garamond, Inter, Spectral |

**Built into the browser:** Canvas 2D, WebGL, Web Audio API, localStorage, Fullscreen.

**Anvil platform:** Anvil, Anvil Data Tables, Anvil Email, Anvil JS bridge (anvil.js), Anvil Secrets, Anvil Users, Anvil HTTP, Anvil timezones (anvil.tz).

**Build and test tools (not shipped):** axe-core, Node.js, Headless Chrome (DevTools Protocol), PyYAML.

<!-- libraries:end -->

## Working on it

See `.claude/skills/campfire/SKILL.md`. In short:

```
python tools/check.py                    # Anvil's validator, JS syntax, asset hashes, server tests -> ALL CHECKS PASSED
python -I tools/ui_test.py               # the real app in the Anvil App Server (Docker) driven by headless Chrome (SwiftShader WebGL)
python -I tools/ui_test.py --shots DIR   # + screenshots (desktop/phone, light/dark, unlit/lit)
git push origin master                   # deploy
```

## Project layout

```
client_code/    startup.py, router.py, state.py, fire.py (the door to the engine), legal.py;
                Layouts/Shell, Pages/Fire + About, Components/FireStage, Items/WoodButton + PlaceCard, Dialogs/Places + Settings
server_code/    common.py, Presence.py (others by a fire, circles of six, gestures/logs/stirs, three words, names), Profanity.py (the word filter), SchemaCheck.py, legal_server.py
theme/assets/   cf-core.js (random, noise, blackbody), cf-fire.js (the GPU combustion sim), cf-fx.js (sparks, smoke,
                motes, post), cf-world.js (the three places, materials), cf-audio.js (sound), cf-people.js (the people in
                your circle), cf-engine.js (wood model, camera, API), three.min.js (r158), app.css, app-kit.js, theme.css (spinner), icons, place-*.jpg
tools/          check.py, assets.py, build_icons.py, make_icons.py, ui_test.py + ui/ (flow, phone, a11y), live/drive.mjs, testing/
```
