**UK Rail for Omarchy · 0.6.1**

![UK Rail: a dark British railway scene with the plugin's main features](preview.png)

### Screenshots

Actual plugin captures in Omarchy's dark theme. Departure information is a
snapshot from 25 September 2026, not current travel information.

| Live departures | Calling points and progress | Journey settings |
| --- | --- | --- |
| ![Live UK Rail departures](screenshots/departures.png) | ![Expanded train and calling points](screenshots/journey-progress.png) | ![Saved journey settings](screenshots/settings.png) |

A native bar plugin with a compact British Rail icon, up to three saved
journeys with outbound and return legs, and live departures through [Huxley](https://hux.azurewebsites.net/).
No registration, API key or subscription is required by this public deployment.

- Live departures, delays, cancellations and platform updates.
- Up to three saved journeys, each with outbound and return directions.
- Calling points and reported station progress for individual trains.
- Two-hour departure boards with earlier and later browsing.
- Theme-aware bar icon, keyboard controls and cached results during outages.
- No API key; live data is opt-in, with a local demo mode for trying the interface.

Open Rail → Settings, save the outbound station pair for each journey, and enable live departures.
Use Outbound / Return on the board to reverse direction without using another
saved slot. Each journey remembers its selected direction across restarts.
This sends the selected station pair to hux.azurewebsites.net. The provider switch
preserves existing journeys, live-data setting, selected route and time window.
Old API credentials are never read or transmitted. Demo data is fictional and local.

**Install or update**

Requires Omarchy's Quickshell host on Linux, the packaged `/usr/bin/python3`
(Python 3.10+), `/usr/bin/quickshell`, and system timezone data. The runtime
targets the packaged shell at `/usr/share/omarchy/shell`.

Install directly from GitHub:

```sh
omarchy plugin add https://github.com/MariposaJon/omarchy_ukrail --enable
```

For development, run these commands from your source checkout:

```sh
/usr/bin/python3 -I -S tools/install.py
omarchy restart shell
```

The installer backs up the installed plugin and shell settings beneath
`~/.local/state/omarchy-rail/backups/`, preserves placement and configuration,
and installs into `~/.config/omarchy/plugins/jon.rail`. Restarting the shell clears
cached QML components that a plugin rescan can leave behind.

**Remove**

```sh
omarchy plugin remove jon.rail
```

This removes the installed plugin. Your separate development checkout and
installer backups remain available.

**Departure data**

The adapter requests `/departures/{origin}/to/{destination}/150?expand=true`
from the Huxley deployment at `https://hux.azurewebsites.net`. National Rail's
station-pair filter includes trains continuing beyond the selected destination.
Expanded responses provide calling points, advertised platforms, predictions,
cancellations and station disruption messages. Clicking a train also calls
`/service/{id}` on the same Huxley host for earlier stops and actual reports.
The station timeline distinguishes scheduled, expected and actual times, marks
the last reported stop, and highlights boarding and destination stations.
Previous calling points are not treated as completed without actual reports.
Split portions are labelled separately. This shows reported station progress,
not GPS position or a percentage of distance travelled.

An expanded train refreshes its details every 30 seconds while the panel is open.
It stays available for tracking after leaving the departures board until you
collapse it or switch routes; it is excluded from the next-departure summary.
Transient detail errors retain the last timeline with its update age displayed.
Some Huxley service IDs return HTTP 500 even while the departure board works.
For those trains, the plugin displays board-supplied stations and timings with
progress marked unavailable. Retries back off up to five minutes; HTTP 429
Retry-After is respected. Alternate ID encodings did not resolve the upstream error.
The previous railinfo journey planner is no longer used: it returned no journeys
for Waterloo–Bournemouth despite trains appearing on its station board.

The board always shows a two-hour window. Earlier and Later move it by one hour;
Now resets it to the current departures. The API permits offsets from -120 to
119 minutes, so whole-hour navigation runs from two hours back to one hour ahead.
Route/direction changes reset the window to now. Later results may be incomplete
because National Rail only publishes a limited look-ahead. Earlier services remain
available for detail lookup; past scheduled times alone do not confirm departure.
Each time window has a separate cache. Errors are never shown as empty success.

Source generation time determines freshness. Unknown predictions remain unknown;
missing platforms show TBA. Overdue trains with unknown delays remain visible when
supplied on the live board. Cancellation and removed calling points prevent a
service being advertised as the next usable departure. Split portions are flagged.
The British Rail icon follows the solid silhouette of the supplied
[reference](https://icon2.cleanpng.com/20180711/jwb/aawo4xp70.webp), rendered as a
vector so the checkerboard background is omitted and the theme colour is preserved.

**Controls and refresh**

Click the icon to open, switch saved routes using tabs, choose Outbound or Return,
and click a train to expand
calling points. Middle-click or Refresh updates the selected board. Polling runs
every 30 seconds while open and 60 seconds while closed, using one or two requests.
Manual refresh has a ten-second floor; failures back off and respect Retry-After.
Polling pauses while locked, and a failed lock-state check prevents requests.
Pause, a detected lock, and disabling live data cancel in-flight workers. Cached data becomes
stale after two minutes, and the bar stops claiming live times after ten minutes.

**Runtime boundaries**

All recurring commands start `/usr/bin/python3 -I -S` with a cleared environment.
The rail adapter uses Python's standard-library HTTPS client and starts no
external tools. Lock checks call the root-owned packaged Quickshell executable
directly, after checking ownership and write permissions along its resolved path.
Only the runtime-directory and Wayland-display variables are passed through;
Python, loader, shell, Qt plugin, proxy, and certificate overrides are omitted.

`runtime.py` limits requests to 64 KiB, worker stdout to 4,000,000 bytes
(1,024 bytes for lock IPC), and stderr to 64 KiB. It discards worker stderr.
Data workers have a ten-second deadline; lock IPC has three seconds. Each worker
has a separate process group: cancellation, timeout, output overflow, and normal
completion trigger SIGTERM, a 250 ms grace period, then SIGKILL for the group.
The leader is reaped afterwards, preventing PID reuse during cleanup. Linux's
parent-death signal also kills the worker if its supervisor dies abruptly.
This is process management, not a sandbox against deliberately escaping code.

No action lock, shared temporary runtime state, privileged helper, system service,
or root installer is used. The optional development installer refuses root and
uses checked absolute Omarchy commands with a restricted environment. See
`SECURITY.md` for scope and validation details.

**Validation**

```sh
python3 -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen QT_QPA_PLATFORMTHEME=basic quickshell -p ServiceTests.qml
QT_QPA_PLATFORM=offscreen QT_QPA_PLATFORMTHEME=basic quickshell -p RuntimeTests.qml
```

Backend tests include a captured Waterloo–Bournemouth response with five trains,
intermediate calling points, a delayed departure, split portions and disruption
messages. Other checks cover errors, partial coverage, horizon filtering,
midnight/DST, cancellation, platform availability and anonymous HTTP requests.
QML checks cover persistence, caching, refresh and live-data opt-in.

**Coverage and attribution**

Direct Great Britain services only; no connections, ticketing, cloud account or
telemetry. Station search uses 2,589 ORR codes from 2024–25; see `data/README.md`.
Live data: National Rail / Darwin via Huxley. Public host availability is outside
this plugin's control. This plugin is not affiliated with National Rail. Code is
MIT licensed, station data OGL v3.0; the British Rail mark identifies the railway
and is not claimed as original plugin artwork.
