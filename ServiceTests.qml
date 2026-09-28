import QtQuick
import Quickshell
import "." as Rail

ShellRoot {
    id: test
    property int passed: 0
    property list<var> restoredJourneys: [
        {
            id: "restored",
            origin: "WAT",
            destination: "BMH"
        }
    ]
    function check(value, message) {
        if (!value) {
            console.error("FAIL: " + message);
            Qt.exit(1);
        }
        passed++;
    }
    QtObject {
        id: host
        property var saved: ({})
        function updateEntryInline(id, settings) {
            saved = settings;
            return true;
        }
    }
    Rail.Service {
        id: rail
        shell: host
    }
    Rail.Service {
        id: lockTest
        property int detailAttempts: 0
        function loadDetails(row) {
            detailAttempts++;
        }
    }
    Timer {
        interval: 300
        running: true
        onTriggered: {
            rail.sessionLocked = true;
            rail.configure({
                journeys: test.restoredJourneys,
                activeJourney: "restored",
                publicDataEnabled: true
            });
            test.check(rail.journeys.length === 1 && rail.journey.origin === "WAT", "restored QML sequence retains saved journey");
            rail.configure({
                journeys: [
                    {
                        id: "a",
                        label: "Work",
                        origin: "RDG",
                        destination: "PAD"
                    },
                    {
                        id: "b",
                        label: "Home",
                        origin: "PAD",
                        destination: "RDG"
                    }
                ],
                activeJourney: "a",
                horizon: 180
            });
            test.check(rail.queryKey === "RDG:PAD:120:false:0", "query identity");
            test.check(!rail.publicDataEnabled && !rail.busy, "public data waits for opt-in");
            rail.publicDataEnabled = true;
            var now = Date.now() / 1000;
            var rows = [
                {
                    id: "cancelled",
                    scheduled: "12:00",
                    scheduledEpoch: now + 60,
                    expectedEpoch: null,
                    cancelled: true,
                    removed: false,
                    eligible: false,
                    uncertain: true,
                    status: "Cancelled",
                    platform: ""
                },
                {
                    id: "usable",
                    scheduled: "12:10",
                    scheduledEpoch: now + 600,
                    expectedEpoch: now + 600,
                    expected: "On time",
                    cancelled: false,
                    removed: false,
                    eligible: true,
                    uncertain: false,
                    status: "On time",
                    platform: "4"
                }
            ];
            rail.ingest({
                ok: true,
                rows: rows,
                generatedAt: now,
                fetchedAt: now,
                notices: [],
                errors: [],
                complete: true
            }, rail.queryKey);
            test.check(rail.nextTrain.id === "usable", "cancelled train excluded");
            test.check(rail.hasWarning, "cancellation warning");
            rail.setPaused(true);
            test.check(rail.summary.indexOf("Paused") !== -1, "paused summary");
            rail.setPaused(false);
            rail.ingest({
                ok: false,
                error: "Offline",
                kind: "network"
            }, rail.queryKey);
            test.check(rail.board.rows.length === 2 && rail.board.error === "Offline", "cached rows retained after failure");
            test.check(rail.retryAt[rail.queryKey] > now, "failure backoff");
            rail.ingest({
                ok: true,
                rows: [Object.assign({}, rows[1], {
                        platform: "5"
                    })],
                generatedAt: now,
                fetchedAt: now,
                notices: [],
                errors: [],
                complete: true
            }, rail.queryKey);
            test.check(rail.board.rows.length === 2 && rail.board.rows[0].lastKnown, "known cancellation retained");
            test.check(rail.board.rows[1].platformChanged, "platform change");
            rail.now = now + 121;
            test.check(rail.stale && rail.summary.indexOf("Stale") !== -1, "stale bar");
            rail.now = now + 601;
            test.check(rail.summary.indexOf("Unavailable") !== -1, "expired bar");
            rail.now = now;
            rail.select("b");
            test.check(rail.board.rows.length === 0, "journey cache isolation");
            rail.select("a");
            test.check(rail.board.rows.length === 2, "cached journey switching");
            rail.setDirection(true);
            test.check(rail.returning && rail.journey.origin === "PAD" && rail.journeys[0].origin === "RDG", "return reverses endpoints without changing saved outbound");
            test.check(rail.journeys.length === 2 && rail.board.rows.length === 0, "return consumes no slot and uses separate cache");
            rail.select("b");
            test.check(!rail.returning, "each journey has its own direction");
            rail.select("a");
            test.check(rail.returning, "selected direction survives journey switching");
            rail.configure(host.saved);
            test.check(rail.returning && rail.journey.destination === "RDG", "return direction survives restoring settings");
            rail.setDirection(false);
            test.check(rail.journey.origin === "RDG" && rail.board.rows.length === 2, "outbound restores correct cached board");
            rail.moveJourney("a", 1);
            test.check(rail.journeys[1].id === "a", "journey reorder");
            test.check(!rail.saveJourney("", "bad", "RDG", "RDG"), "reject same stations");
            test.check(rail.saveJourney("", "City", "RDG", "BHM"), "save station pair");
            test.check(!rail.saveJourney("", "Fourth", "PAD", "BHM"), "three journey limit");
            rail.removeJourney(rail.activeJourney);
            test.check(rail.journeys.length === 2, "delete journey");
            test.check(host.saved.journeys.length === 2, "settings persistence contract");
            rail.select("a");
            rail.trackTrain(rows[1]);
            rail.ingest({
                ok: true,
                rows: [],
                generatedAt: now,
                fetchedAt: now,
                notices: [],
                errors: []
            }, rail.queryKey);
            test.check(rail.board.rows.some(function (r) {
                return r.id === "usable" && r.trackingOnly;
            }), "expanded train stays trackable after leaving board");
            test.check(!rail.nextTrain, "tracked departed train is excluded from next departure");
            rail.trackTrain(null);
            test.check(!rail.board.rows.some(function (r) { return r.trackingOnly; }), "collapse removes retained tracking-only train");
            rail.trackTrain(rows[1]);
            rail.select("b");
            test.check(!rail.trackedRow, "tracking ends when switching route");
            rail.shiftWindow(-60);
            test.check(rail.timeOffset === -60 && rail.queryKey.endsWith(":-60"), "earlier window has isolated cache");
            rail.shiftWindow(-120);
            test.check(rail.timeOffset === -120, "earlier provider limit");
            rail.shiftWindow(300);
            test.check(rail.timeOffset === 60 && rail.horizon === 120, "later limit and fixed two-hour horizon");
            rail.currentWindow();
            test.check(rail.timeOffset === 0, "return to current departures");
            rail.shiftWindow(-60);
            test.check(rail.saveJourney("b", "Edited", "PAD", "BHM"), "edit route");
            test.check(rail.timeOffset === 0, "editing route resets departure window");
            rail.configure({journeys: [{id: "minimal", origin: "RDG", destination: "PAD"}]});
            test.check(rail.journeys[0].label === "RDG → PAD", "restored route without label gets usable display text");
            lockTest.trackedRow = {id: "test"};
            lockTest.trackedKey = lockTest.queryKey;
            lockTest.acceptLockResult(0, "false\n");
            test.check(!lockTest.sessionLocked && lockTest.detailAttempts === 1, "fresh unlock result resumes deferred detail refresh");
            lockTest.acceptLockResult(1, "false");
            test.check(lockTest.sessionLocked && lockTest.detailAttempts === 1, "failed lock check blocks detail refresh");
            lockTest.acceptLockResult(0, "unexpected");
            test.check(lockTest.sessionLocked, "malformed lock result fails closed");
            console.log("PASS: " + test.passed + " QML service checks");
            Qt.quit();
        }
    }
}
