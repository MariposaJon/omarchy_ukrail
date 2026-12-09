# UK Rail for Mac

A Mac version of the UK Rail plugin, built as a Claude artifact that installs as a Mac app
from the Claude desktop app. It keeps the plugin's features: up to three saved journeys with
outbound and return, the two-hour board with Earlier / Now / Later, delays, cancellations,
platforms, notices, and calling points with reported station progress from Huxley.

Mac extras: a menu bar item with your next train (time, delay and platform) and a menu of the
next departures and journeys, a Dock badge for the next train's delay, optional notifications
for platform changes, delays and cancellations, and ⌘R / ⌘D / ⌘[ / ⌘] / ⌘1–3 shortcuts.

Artifact pages cannot reach other hosts, so the installed app fetches Huxley by running
`/usr/bin/curl` (the "full-access" permission, asked once). URLs are built only from validated
station codes and service IDs. Settings are saved in localStorage and in
`~/Library/Application Support/UK Rail/settings.json`.

- `core.js` is a JavaScript port of `rail.py` (board and service parsing, UK time handling).
- `app.js` is the UI, polling, menu bar and notifications.
- `python3 mac/build.py` assembles `index.html`, which is what gets published.
