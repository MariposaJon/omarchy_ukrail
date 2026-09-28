# Runtime security review — 28 September 2026

This review addresses the command-launch and watchdog findings reported on a
different Omarchy plugin. It does not represent marketplace approval or a
complete security audit. Marketplace evidence must name the final full commit
SHA; local test results do not grant marketplace verification.

## Findings and changes

| Boundary | UK Rail before this change | v0.6.1 |
| --- | --- | --- |
| Recurring command identity | QML resolved `python3` and `omarchy-shell` through inherited PATH. | QML starts `/usr/bin/python3 -I -S` with a cleared environment. Lock IPC calls the checked, root-owned `/usr/bin/quickshell` directly. |
| Python/module/environment injection | The interpreter inherited Python and loader settings. | Isolated mode, no site initialization, and a minimal environment remove those overrides before interpreter startup. |
| Worker lifetime | QML sent SIGTERM to the direct process after ten seconds. Lock IPC relied on the wrapper's timeout. | The runner owns monotonic deadlines and performs process-group TERM → 250 ms grace → KILL, including after normal completion. The leader stays unreaped until cleanup finishes. |
| Output collection | QML collected worker stdout without a byte limit. | The runner caps stdout and stderr as raw bytes before forwarding a successful result. Overflow cancels the group; stderr never enters shell logs. |
| Runtime action locks | No action lock or PID file. | No shared temporary runtime state is introduced. |
| Privileged installation | No privileged helper or root recovery installer. | The development installer explicitly refuses root, checks its absolute Omarchy executables, and clears unrelated command environment variables. |

## Fixed boundaries

- Commands: `/usr/bin/python3 -I -S`; checked `/usr/bin/quickshell` for
  `ipc -n -p /usr/share/omarchy/shell call -- lock isLocked`.
- Environment: fixed `/usr/bin` PATH and `C.UTF-8` locale, plus inherited
  `XDG_RUNTIME_DIR` and `WAYLAND_DISPLAY` for local desktop IPC.
- API: HTTPS to `hux.azurewebsites.net`; redirects rejected, seven-second socket
  timeout, maximum 4,000,000 bytes per provider response.
- Runner: 65,536-byte request, 4,000,000-byte stdout, 65,536-byte stderr;
  lock IPC stdout limited to 1,024 bytes.
- Wall-clock deadlines: ten seconds for data, three seconds for lock IPC,
  followed by at most 250 ms of TERM grace before KILL.
- Invalid, unavailable, timed-out, or malformed lock IPC means locked.
- Disabling live data, pausing, and detecting a lock cancel active data workers.

The adapter uses stdlib HTTPS and threads; it does not execute networking,
clipboard, diagnostic, or shell commands. Requests use fixed argv and JSON
stdin; station names and provider strings never become command text. Live data
is opt-in. No credentials are read, stored, or transmitted.

## Regression checks

The Python suite covers PATH and Python-module shadowing, the environment
allowlist, rejection of user-owned executable identities, byte-limit boundaries
on both streams without newlines, oversized input, unavailable lock IPC,
nonzero exits, timeouts, host cancellation, and descendants that ignore SIGTERM.
It also checks cleanup after a worker exits successfully while leaving a child.
The QML suites cover existing rail behavior and an actual isolated launch that
returns local demo data through the same collector used in production.

Run the commands in README.md. Tests use fixtures and demo departures; a passing
test does not establish current provider availability or travel accuracy.

Local validation on 28 September 2026: 53 Python tests, 40 QML service checks,
and the QML worker integration check passed. Manifest validation and whitespace
checks passed. QML lint exited successfully with existing Quickshell
`QProcess::ExitStatus` metadata warnings and an unused-import notice. A live
Branksome–Waterloo board returned four rows through the hardened runner.
The development installer completed, installed files matched the checkout,
and the saved shell configuration was unchanged. An initial live reload timed
out; restarting Omarchy recovered it. Updates now avoid re-enabling an already
enabled plugin during reload.

## Limits

- Plugins run as the desktop user. This runner is not a sandbox for hostile
  plugin source or a compromised OS. System packages and the user's plugin
  directory remain trust boundaries.
- Cleanup covers the worker process group. Code that deliberately escapes into
  a new session/group is outside that boundary. Production workers do not do so.
  Linux parent-death SIGKILL protects the direct worker if the supervisor is
  abruptly killed; it is not a recursive cgroup kill.
- Lock state is polled every 15 seconds. Board and detail starts require a
  recent check, but a lock may occur between checking and starting a request.
- Runtime caches stay in memory and are not size-evicted during long sessions.
- The optional installer writes only user configuration and state. It does not
  claim descriptor-relative protection against other code already running as
  the same user. It must never be elevated.
- Developer-linked Omarchy shells outside `/usr/share/omarchy/shell` are not
  targeted by lock IPC; an unavailable packaged shell prevents live requests.

Report security concerns privately to the repository owner. Do not include
credentials or private journey information in public reports.
