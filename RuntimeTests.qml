import QtQuick
import Quickshell
import "." as Rail

ShellRoot {
    Rail.Service {
        id: rail
        Component.onCompleted: configure({
            journeys: [{id: "test", label: "Demo", origin: "RDG", destination: "PAD"}],
            activeJourney: "test",
            demo: true,
            publicDataEnabled: false
        })
    }
    Timer {
        interval: 100
        repeat: true
        running: true
        onTriggered: {
            // This fixture exercises local demo data only, independent of the
            // desktop's current lock status. No live provider request is made.
            rail.sessionLocked = false;
            rail.lastLockCheck = Date.now() / 1000;
            rail.refresh(false);
            if (rail.board.ok) {
                if (!rail.board.demo || rail.board.rows.length < 1 || rail.publicDataEnabled) {
                    console.error("FAIL: unexpected demo result");
                    Qt.exit(1);
                }
                console.log("PASS: isolated QML worker returns demo departures");
                Qt.quit();
            }
        }
    }
    Timer {
        interval: 6000
        running: true
        onTriggered: {
            console.error("FAIL: QML worker failed: " + rail.board.error);
            Qt.exit(1);
        }
    }
}
