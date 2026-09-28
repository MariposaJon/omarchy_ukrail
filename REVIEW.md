# Code sweep — 25 September 2026

Historical v0.6.0 review. The later v0.6.1 runtime hardening and current security
limits are documented in [SECURITY.md](SECURITY.md).

Reviewed the Python data adapter, QML service and panel, installer, station
importer, manifest, and existing tests. This is a targeted source review and
local regression pass, not a guarantee that every bug has been found.

## Fixed

1. **Incorrect departed status (medium).** Nonempty `atd` strings such as
   `No report` were treated as actual departures. This hid usable trains and
   could suppress a valid arrival report. Actual events now require a valid
   clock time or a valid scheduled time accompanying `On time`.
2. **Retained tracking rows (low).** Collapsing an expanded train cleared its
   tracking pointer but left its synthetic row cached. Stopping tracking,
   choosing another train, or changing routes now removes tracking-only rows.
3. **Wrong window after route edits (low).** Saving a journey after browsing
   earlier/later trains retained that offset. Saving now resets the window to
   current departures, matching route-tab behavior.
4. **Missing journey labels (low).** Restored settings accepted routes without
   a label, while the panel accessed `label.length`. Configuration now fills
   missing labels with the station pair and normalizes labels to bounded text.
5. **Null service during hot reload (low).** Runtime logs showed the progress
   age label reading `rail.now` after the service had been unloaded. The label
   now tolerates the temporary absence of the service during reload.
6. **Installer discovery race (previous installation fix).** The installer
   enabled the plugin immediately after requesting an asynchronous rescan.
   It now waits for discovery, with a bounded retry and recovery instruction.

The new Python and QML regressions reproduced items 1–4 before the fixes and
passed afterwards. The installer was successfully rerun after its fix.

## Validation

- 40 Python unit tests passed, using fixtures and mocked HTTP.
- 37 QML service checks passed in an isolated offscreen shell.
- Omarchy manifest validation passed.
- QML lint exited successfully. Warnings remain for dynamic Omarchy host/theme
  properties, unqualified QML accesses, and Quickshell exit-status metadata.
  This was not a warning-free lint run.
- The updated plugin was installed, the shell restarted, and opening its panel
  returned `ok`. No rail-specific startup errors appeared in the new shell log.

## Remaining limits

- No live provider or real travel accuracy certification is implied by the
  fixture tests. Huxley service-detail HTTP 500 failures are already documented
  upstream limitations; board data remains the fallback.
- Lock detection polls every 15 seconds. An already-started request may finish
  after locking or pausing; these controls are not an instantaneous network
  cutoff. Disabling live data explicitly stops the request processes.
- QML caches are held in memory; service-detail entries are not age-evicted.
  Long sessions browsing many trains can grow this cache until shell restart.
- Marketplace publication and remote pushes were not performed.

## Publication assets

`preview.png` is promotional artwork, not an actual screenshot. The README
now includes feature bullets and the removal instructions required by the
marketplace. Review and commit the changes before requesting publication.
