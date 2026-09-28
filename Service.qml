import QtQuick
import Quickshell
import Quickshell.Io

Item {
    id: root
    property var shell: null
    property var journeys: []
    property string activeJourney: ""
    readonly property int horizon: 120
    property int timeOffset: 0
    property bool demo: false
    property bool publicDataEnabled: false
    property bool paused: false
    property string message: ""
    property var stations: []
    property var cache: ({})
    property var viewers: ({})
    property var retryAt: ({})
    property var failures: ({})
    property double globalRetryAt: 0
    property double now: Date.now() / 1000
    property var request: ({})
    property string requestKey: ""
    property var detailRequest: ({})
    property var details: ({})
    property var trackedRow: null
    property string trackedKey: ""
    property bool sessionLocked: true
    property double lastLockCheck: 0
    readonly property bool panelOpen: Object.keys(viewers).length > 0
    readonly property bool busy: fetch.running
    readonly property bool detailBusy: detailFetch.running
    readonly property string helper: decodeURIComponent(Qt.resolvedUrl("runtime.py").toString().replace(/^file:\/\//, ""))
    readonly property var runtimeEnvironment: ({
        PATH: "/usr/bin",
        LANG: "C.UTF-8",
        XDG_RUNTIME_DIR: null,
        WAYLAND_DISPLAY: null
    })
    readonly property var savedJourney: journeys.find(function (j) {
        return j.id === root.activeJourney;
    }) || journeys[0] || null
    readonly property bool returning: !!savedJourney && savedJourney.returnLeg === true
    readonly property var journey: !savedJourney ? null : returning ? Object.assign({}, savedJourney, {
        origin: savedJourney.destination,
        destination: savedJourney.origin
    }) : savedJourney
    readonly property string queryKey: journey ? [journey.origin, journey.destination, horizon, demo, timeOffset].join(":") : ""
    readonly property var board: cache[queryKey] || ({
            rows: [],
            notices: [],
            errors: []
        })
    readonly property int age: board.generatedAt === undefined ? -1 : Math.max(0, Math.floor(now - Math.min(board.fetchedAt, board.generatedAt === null ? board.fetchedAt : board.generatedAt)))
    readonly property bool stale: age > 120
    readonly property string freshness: demo ? "DEMO · Fictional departures" : paused ? "Updates paused · last update " + (age < 0 ? "unavailable" : age + "s ago") : age < 0 ? "No live update yet" : age > 600 ? "Live times unavailable · last update " + Math.floor(age / 60) + "m ago" : (stale ? "Last known · " : board.sourceAgeUnknown ? "Fetched " : "Updated ") + (age < 60 ? age + "s" : Math.floor(age / 60) + "m") + " ago" + (board.sourceAgeUnknown ? " · source age unavailable" : "")
    readonly property bool earlierUncertain: nextTrain && (board.rows || []).some(function (r) {
        return r.eligible && r.uncertain && r.scheduledEpoch <= (nextTrain.expectedEpoch || nextTrain.scheduledEpoch);
    })
    readonly property var nextTrain: {
        var rows = (board.rows || []).filter(function (r) {
            return !r.trackingOnly && r.eligible && (r.expectedEpoch === null || r.expectedEpoch >= root.now);
        });
        rows.sort(function (a, b) {
            return (a.expectedEpoch || a.scheduledEpoch || Infinity) - (b.expectedEpoch || b.scheduledEpoch || Infinity);
        });
        return rows[0] || null;
    }
    readonly property bool hasWarning: (board.rows || []).some(function (r) {
        return r.cancelled || r.removed || r.uncertain || r.delay > 0;
    })
    readonly property string summary: {
        if (!journey)
            return "Rail · Set up";
        var prefix = (demo ? "DEMO · " : "") + (journey.label || journey.origin + " → " + journey.destination);
        if (!demo && !publicDataEnabled)
            return prefix + " · Connect";
        if (paused)
            return prefix + " · Paused";
        if (stale)
            return prefix + (age > 600 ? " · Unavailable" : " · Stale");
        if (!nextTrain)
            return prefix + (busy ? " · Loading…" : board.error ? " · Unavailable" : age < 0 ? " · Set up" : " · No trains");
        var r = nextTrain;
        return prefix + " · " + r.scheduled + (r.uncertain || earlierUncertain ? " · Check times" : r.delay > 0 ? " → " + r.expected + " +" + r.delay + "m" : " · " + r.status) + (hasWarning ? " !" : "");
    }

    function stationName(code) {
        var s = stations.find(function (s) {
            return s.value === code;
        });
        return s ? s.name : code;
    }
    function configure(settings) {
        // Host settings can contain QVariantList sequences rather than JS arrays.
        var values = JSON.parse(JSON.stringify(settings || {}));
        var incoming = Array.isArray(values.journeys) ? values.journeys : [];
        journeys = incoming.filter(function (j) {
            return j && typeof j.id === "string" && /^[A-Z]{3}$/.test(j.origin) && /^[A-Z]{3}$/.test(j.destination) && j.origin !== j.destination;
        }).slice(0, 3).map(function (j) {
            return Object.assign({}, j, {
                label: String(j.label || j.origin + " → " + j.destination).slice(0, 24)
            });
        });
        activeJourney = String(values.activeJourney || "");
        demo = values.demo === true;
        publicDataEnabled = values.publicDataEnabled === true;
    }
    function persist() {
        if (shell && !shell.updateEntryInline("jon.rail", {
            journeys: journeys,
            activeJourney: activeJourney,
            horizon: horizon,
            demo: demo,
            publicDataEnabled: publicDataEnabled
        }))
            message = "Could not save settings through Omarchy.";
    }
    function select(id) {
        timeOffset = 0;
        activeJourney = id;
        persist();
        refresh(false);
    }
    function shiftWindow(delta) {
        timeOffset = Math.max(-120, Math.min(60, timeOffset + delta));
        refresh(false);
    }
    function currentWindow() {
        timeOffset = 0;
        refresh(false);
    }
    function setPublicDataEnabled(value) {
        publicDataEnabled = value;
        if (!value) {
            fetch.running = false;
            detailFetch.running = false;
        }
        persist();
        if (value)
            refresh(true);
    }
    function setDemo(value) {
        demo = value;
        details = ({});
        persist();
        refresh(true);
    }
    function setPaused(value) {
        paused = value;
        if (paused) {
            fetch.running = false;
            detailFetch.running = false;
        } else
            refresh(true);
    }
    function setDirection(returnLeg) {
        if (!savedJourney || returning === returnLeg)
            return;
        timeOffset = 0;
        var id = savedJourney.id;
        journeys = journeys.map(function (j) {
            return j.id === id ? Object.assign({}, j, {
                returnLeg: returnLeg
            }) : j;
        });
        persist();
        refresh(false);
    }
    function saveJourney(id, label, origin, destination) {
        if (origin === destination || !stations.some(function (s) {
            return s.value === origin;
        }) || !stations.some(function (s) {
            return s.value === destination;
        })) {
            message = "Choose two different stations from the list.";
            return false;
        }
        var updated = journeys.slice();
        var index = updated.findIndex(function (j) {
            return j.id === id;
        });
        if (index < 0 && updated.length >= 3) {
            message = "You can save up to three journeys.";
            return false;
        }
        var j = {
            id: id || String(Date.now()),
            label: String(label || origin + " → " + destination).slice(0, 24),
            origin: origin,
            destination: destination,
            returnLeg: index >= 0 && updated[index].returnLeg === true
        };
        if (index >= 0)
            updated[index] = j;
        else
            updated.push(j);
        timeOffset = 0;
        journeys = updated;
        activeJourney = j.id;
        message = "Journey saved";
        persist();
        refresh(false);
        return true;
    }
    function removeJourney(id) {
        journeys = journeys.filter(function (j) {
            return j.id !== id;
        });
        if (activeJourney === id)
            activeJourney = journeys.length ? journeys[0].id : "";
        persist();
    }
    function moveJourney(id, delta) {
        var list = journeys.slice();
        var i = list.findIndex(function (j) {
            return j.id === id;
        });
        var n = i + delta;
        if (i < 0 || n < 0 || n >= list.length)
            return;
        var j = list[i];
        list[i] = list[n];
        list[n] = j;
        journeys = list;
        persist();
    }
    function view(id, visible) {
        var next = Object.assign({}, viewers);
        if (visible)
            next[id] = true;
        else
            delete next[id];
        viewers = next;
        if (visible)
            refresh(false);
    }
    function refresh(force) {
        if (!journey || paused || sessionLocked || fetch.running || (!demo && !publicDataEnabled))
            return;
        var t = Date.now() / 1000;
        if (!demo && (t < globalRetryAt || t < (retryAt[queryKey] || 0)))
            return;
        if (board.fetchedAt && t - board.fetchedAt < (force ? 10 : panelOpen ? 30 : 60))
            return;
        if (t - lastLockCheck > 2) {
            if (!lockCheck.running)
                lockCheck.running = true;
            return;
        }
        request = {
            action: "board",
            origin: journey.origin,
            destination: journey.destination,
            horizon: horizon,
            offset: timeOffset,
            demo: demo
        };
        requestKey = queryKey;
        fetch.running = true;
    }
    function ingest(result, key) {
        var updated = Object.assign({}, cache);
        var previous = updated[key] || {
            rows: [],
            notices: [],
            errors: []
        };
        if (result.ok) {
            if (trackedRow && trackedKey === key && !result.rows.some(function (r) {
                return r.id === root.trackedRow.id;
            })) {
                result.rows.push(Object.assign({}, trackedRow, {
                    trackingOnly: true,
                    eligible: false
                }));
            }
            previous.rows.forEach(function (old) {
                if ((old.cancelled || old.removed) && old.scheduledEpoch >= Date.now() / 1000 && !result.rows.some(function (r) {
                    return r.id === old.id;
                })) {
                    var retained = Object.assign({}, old, {
                        lastKnown: true
                    });
                    result.rows.push(retained);
                }
            });
            result.rows.sort(function (a, b) {
                return (a.scheduledEpoch || Infinity) - (b.scheduledEpoch || Infinity);
            });
            result.rows.forEach(function (row) {
                var old = previous.rows.find(function (o) {
                    return o.id === row.id;
                });
                if (old && old.platform && row.platform && old.platform !== row.platform)
                    row.platformChanged = true;
            });
            updated[key] = result;
            failures[key] = 0;
            if (result.retry) {
                retryAt[key] = Date.now() / 1000 + result.retry;
                globalRetryAt = Math.max(globalRetryAt, retryAt[key]);
            }
        } else {
            updated[key] = Object.assign({}, previous, {
                error: result.error,
                errorKind: result.kind
            });
            failures[key] = (failures[key] || 0) + 1;
            retryAt[key] = Date.now() / 1000 + Math.max(result.retry || 30, Math.min(300, 30 * Math.pow(2, failures[key] - 1)));
            if (result.kind === "rate" || result.kind === "auth")
                globalRetryAt = retryAt[key];
        }
        cache = updated;
    }
    function trackTrain(row) {
        if (!row || !trackedRow || row.id !== trackedRow.id) {
            var boards = Object.assign({}, cache);
            for (var key in boards) {
                if ((boards[key].rows || []).some(function (r) { return r.trackingOnly; }))
                    boards[key] = Object.assign({}, boards[key], {
                        rows: boards[key].rows.filter(function (r) { return !r.trackingOnly; })
                    });
            }
            cache = boards;
        }
        trackedRow = row;
        trackedKey = row ? queryKey : "";
        if (row)
            loadDetails(row);
    }
    function loadDetails(row) {
        if (!publicDataEnabled || demo || !row.serviceId || !row.lookup || detailFetch.running || paused || sessionLocked || Date.now() / 1000 < globalRetryAt)
            return;
        if (Date.now() / 1000 - lastLockCheck > 2) {
            if (!lockCheck.running)
                lockCheck.running = true;
            return;
        }
        var old = details[queryKey + ":" + row.id];
        if (old && Date.now() / 1000 < (old.retryAt || old.loadedAt + 30))
            return;
        detailRequest = {
            action: "details",
            lookup: row.lookup,
            destination: journey.destination,
            key: queryKey,
            rowId: row.id
        };
        detailFetch.running = true;
    }
    function nationalRail() {
        Qt.openUrlExternally("https://www.nationalrail.co.uk/live-trains/");
    }
    function acceptLockResult(code, text) {
        lastLockCheck = Date.now() / 1000;
        sessionLocked = code !== 0 || text.trim() !== "false";
        refresh(false);
        if (!sessionLocked && trackedRow && trackedKey === queryKey)
            loadDetails(trackedRow);
    }
    onQueryKeyChanged: {
        trackTrain(null);
        Qt.callLater(function () {
            root.refresh(false);
        });
    }
    onSessionLockedChanged: {
        if (sessionLocked) {
            fetch.running = false;
            detailFetch.running = false;
        } else
            refresh(true);
    }
    FileView {
        path: Qt.resolvedUrl("data/stations.json").toString().replace(/^file:\/\//, "")
        onLoaded: {
            try {
                root.stations = JSON.parse(text());
            } catch (e) {
                root.message = "Could not load the station catalogue.";
            }
        }
    }
    Process {
        id: fetch
        command: ["/usr/bin/python3", "-I", "-S", root.helper, "rail"]
        clearEnvironment: true
        environment: root.runtimeEnvironment
        stdinEnabled: true
        onStarted: {
            write(JSON.stringify(root.request) + "\n");
            stdinEnabled = false;
        }
        onRunningChanged: if (running)
            stdinEnabled = true
        stdout: StdioCollector {
            id: output
            waitForEnd: true
        }
        onExited: function (code) {
            var result;
            try {
                result = JSON.parse(output.text);
            } catch (e) {
                result = {
                    ok: false,
                    error: "Rail backend did not respond. Try refreshing.",
                    kind: "backend"
                };
            }
            if (!root.paused && !root.sessionLocked && (root.demo || root.publicDataEnabled))
                root.ingest(result, root.requestKey);
            if (root.requestKey !== root.queryKey)
                Qt.callLater(function () {
                    root.refresh(false);
                });
        }
    }
    Process {
        id: detailFetch
        command: ["/usr/bin/python3", "-I", "-S", root.helper, "rail"]
        clearEnvironment: true
        environment: root.runtimeEnvironment
        stdinEnabled: true
        onStarted: {
            write(JSON.stringify(root.detailRequest) + "\n");
            stdinEnabled = false;
        }
        onRunningChanged: if (running)
            stdinEnabled = true
        stdout: StdioCollector {
            id: detailOutput
            waitForEnd: true
        }
        onExited: function (code) {
            if (root.paused || root.sessionLocked || !root.publicDataEnabled)
                return;
            var result;
            try {
                result = JSON.parse(detailOutput.text);
            } catch (e) {
                result = {
                    ok: false,
                    error: "Service details unavailable."
                };
            }
            var next = Object.assign({}, root.details);
            var detailKey = root.detailRequest.key + ":" + root.detailRequest.rowId;
            var previousDetail = next[detailKey];
            if (!result.ok && previousDetail && previousDetail.details)
                result.details = previousDetail.details;
            result.loadedAt = Date.now() / 1000;
            result.failures = result.ok ? 0 : (previousDetail ? previousDetail.failures || 0 : 0) + 1;
            result.retryAt = result.loadedAt + (result.ok ? 30 : Math.max(result.retry || 30, Math.min(300, 30 * Math.pow(2, result.failures - 1))));
            next[root.detailRequest.key + ":" + root.detailRequest.rowId] = result;
            root.details = next;
            if (result.ok && (result.details.removed || result.details.cancelled || result.details.departed)) {
                var boards = Object.assign({}, root.cache);
                var old = boards[root.detailRequest.key];
                if (old) {
                    var rows = old.rows.map(function (r) {
                        return r.id === root.detailRequest.rowId ? Object.assign({}, r, {
                            removed: result.details.removed,
                            cancelled: result.details.cancelled,
                            eligible: false,
                            status: result.details.departed ? "Departed" : result.details.status
                        }) : r;
                    });
                    boards[root.detailRequest.key] = Object.assign({}, old, {
                        rows: rows
                    });
                    root.cache = boards;
                }
            }
            if (result.kind === "rate")
                root.globalRetryAt = Date.now() / 1000 + (result.retry || 60);
        }
    }
    Timer {
        interval: 15000
        running: root.panelOpen && !!root.trackedRow
        repeat: true
        onTriggered: if (root.trackedKey === root.queryKey && Date.now() / 1000 - root.lastLockCheck < 20)
            root.loadDetails(root.trackedRow)
    }
    // Read-only lock IPC; no access to the host's private authentication service.
    Process {
        id: lockCheck
        command: ["/usr/bin/python3", "-I", "-S", root.helper, "lock"]
        clearEnvironment: true
        environment: root.runtimeEnvironment
        stdout: StdioCollector {
            id: lockOutput
            waitForEnd: true
        }
        onExited: function (code) {
            root.acceptLockResult(code, lockOutput.text);
        }
    }
    Timer {
        interval: 15000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: if (!lockCheck.running)
            lockCheck.running = true
    }
    Timer {
        interval: 1000
        running: true
        repeat: true
        onTriggered: {
            var t = Date.now() / 1000;
            var resumed = t - root.now > 5;
            root.now = t;
            if (resumed && !lockCheck.running) {
                root.sessionLocked = true;
                lockCheck.running = true;
            }
            root.refresh(resumed);
        }
    }
    // runtime.py owns byte limits and TERM/grace/KILL deadlines for every
    // request, including lock IPC; these do not depend on the QML event loop.
}
