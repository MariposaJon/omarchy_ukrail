import QtQuick
import QtQuick.Controls as QQC
import Quickshell
import qs.Ui as Ui
import qs.Commons

Ui.Panel {
    id: root
    moduleName: "jon.rail"
    manageIpc: false
    implicitWidth: button.implicitWidth
    implicitHeight: button.implicitHeight
    readonly property var rail: bar && bar.shell ? bar.shell.serviceFor("jon.rail") : null
    readonly property string viewerId: String(root)
    property bool editing: false
    property string editId: ""
    property string expandedId: ""
    property bool showNotices: false
    readonly property color ink: Color.popups.text
    readonly property string family: Style.font.family
    function sync() {
        if (rail)
            rail.configure(settings);
    }
    onSettingsChanged: sync()
    onRailChanged: sync()
    onOpenedChanged: {
        if (rail)
            rail.view(viewerId, opened);
        if (opened && rail && !rail.journeys.length)
            editing = true;
    }
    Component.onDestruction: if (rail)
        rail.view(viewerId, false)
    function editJourney(j) {
        editId = j ? j.id : "";
        labelInput.text = j ? j.label : "";
        fromInput.value = j ? j.origin : "";
        toInput.value = j ? j.destination : "";
        editing = true;
    }
    component Label: Text {
        textFormat: Text.PlainText
        color: root.ink
        font.family: root.family
        font.pixelSize: Style.font.body
        wrapMode: Text.WordWrap
    }
    component Action: Ui.Button {
        focusable: true
        foreground: root.ink
        fontFamily: root.family
        fontSize: Style.font.bodySmall
        Accessible.role: Accessible.Button
        Accessible.name: text
    }
    Ui.WidgetButton {
        id: button
        anchors.fill: parent
        bar: root.bar
        text: root.rail ? root.rail.summary : "Rail"
        labelVisible: false
        implicitWidth: barSize
        implicitHeight: barSize
        RailIcon {
            anchors.centerIn: parent
            width: Style.space(13)
            height: Style.space(9)
            foreground: button.foreground
        }
        tooltipText: root.rail ? root.rail.summary + " · " + (root.rail.returning ? "Return" : "Outbound") : "UK Rail"
        Accessible.name: tooltipText
        onPressed: function (b) {
            if (b === Qt.MiddleButton && root.rail)
                root.rail.refresh(true);
            else
                root.toggle();
        }
    }
    Ui.KeyboardPanel {
        id: popup
        owner: root
        anchorItem: button
        bar: root.bar
        open: root.opened
        focusTarget: body
        contentWidth: fittedContentWidth(Style.space(580))
        contentHeight: fittedContentHeight(Style.space(640))
        FocusScope {
            id: body
            anchors.fill: parent
            focus: true
            Keys.onEscapePressed: function (event) {
                if (fromInput.popupOpen || toInput.popupOpen)
                    return;
                if (root.editing && root.rail && root.rail.journeys.length)
                    root.editing = false;
                else
                    root.close();
                event.accepted = true;
            }
            Column {
                anchors.fill: parent
                spacing: Style.space(10)
                Row {
                    width: parent.width
                    Label {
                        width: parent.width - Style.space(95)
                        text: root.editing ? "Rail settings" : "Departures"
                        font.pixelSize: Style.font.title
                        font.bold: true
                    }
                    Action {
                        width: Style.space(95)
                        text: root.editing ? "Done" : "Settings"
                        bordered: true
                        onClicked: root.editing = !root.editing
                    }
                }
                Label {
                    width: parent.width
                    visible: !root.rail
                    text: "Starting rail service…"
                }
                Flickable {
                    id: settingsScroll
                    contentWidth: width
                    flickableDirection: Flickable.VerticalFlick
                    visible: root.editing && !!root.rail
                    width: parent.width
                    height: parent.height - Style.space(55)
                    contentHeight: settingsContent.implicitHeight
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    QQC.ScrollBar.vertical: QQC.ScrollBar {}
                    Column {
                        id: settingsContent
                        x: Style.space(3)
                        width: settingsScroll.width - Style.space(18)
                        spacing: Style.space(12)
                        Label {
                            width: parent.width
                            text: "Save up to three journeys, each with outbound and return. Choose the outbound stations below."
                            opacity: 0.7
                        }
                        Repeater {
                            model: root.rail ? root.rail.journeys : []
                            Row {
                                required property var modelData
                                required property int index
                                width: settingsContent.width
                                spacing: Style.space(4)
                                Label {
                                    width: parent.width - Style.space(188)
                                    text: modelData.label + "\n" + modelData.origin + " ⇄ " + modelData.destination
                                    elide: Text.ElideRight
                                    maximumLineCount: 2
                                }
                                Action {
                                    text: "↑"
                                    enabled: index > 0
                                    Accessible.name: "Move journey up"
                                    onClicked: root.rail.moveJourney(modelData.id, -1)
                                }
                                Action {
                                    text: "↓"
                                    enabled: index < root.rail.journeys.length - 1
                                    Accessible.name: "Move journey down"
                                    onClicked: root.rail.moveJourney(modelData.id, 1)
                                }
                                Action {
                                    text: "Edit"
                                    onClicked: root.editJourney(modelData)
                                }
                                Action {
                                    text: "×"
                                    Accessible.name: "Delete " + modelData.label
                                    onClicked: {
                                        root.rail.removeJourney(modelData.id);
                                        if (root.editId === modelData.id)
                                            root.editJourney(null);
                                    }
                                }
                            }
                        }
                        Ui.PanelSeparator {
                            foreground: root.ink
                            width: parent.width
                        }
                        Row {
                            width: parent.width
                            Label {
                                width: parent.width - Style.space(110)
                                text: root.editId ? "Edit journey" : "New journey"
                                font.bold: true
                            }
                            Action {
                                text: "Clear form"
                                onClicked: root.editJourney(null)
                            }
                        }
                        Ui.TextField {
                            id: labelInput
                            width: parent.width
                            placeholderText: "Label (optional), e.g. Work or Tom’s college"
                            maximumLength: 24
                            Accessible.name: "Journey label"
                        }
                        Ui.SearchableDropdown {
                            id: fromInput
                            width: parent.width
                            label: "OUTBOUND FROM"
                            placeholderText: "Station name or code"
                            options: root.rail ? root.rail.stations : []
                            foreground: root.ink
                            onChanged: function (value) {
                                fromInput.value = value;
                            }
                        }
                        Ui.SearchableDropdown {
                            id: toInput
                            width: parent.width
                            label: "OUTBOUND TO"
                            placeholderText: "Station name or code"
                            options: root.rail ? root.rail.stations : []
                            foreground: root.ink
                            onChanged: function (value) {
                                toInput.value = value;
                            }
                        }
                        Action {
                            width: parent.width
                            text: root.editId ? "Save changes" : "Save journey"
                            bordered: true
                            enabled: !!root.rail && !!fromInput.value && !!toInput.value && (root.editId !== "" || root.rail.journeys.length < 3)
                            onClicked: if (root.rail.saveJourney(root.editId, labelInput.text, fromInput.value, toInput.value)) {
                                root.editJourney(null);
                                root.editing = false;
                            }
                        }
                        Label {
                            width: parent.width
                            text: "Station search: ORR 2024–25 catalogue. Newly opened stations may not appear."
                            font.pixelSize: Style.font.caption
                            opacity: 0.55
                        }
                        Ui.PanelSeparator {
                            foreground: root.ink
                            width: parent.width
                        }
                        Label {
                            text: "Live data · Huxley"
                            font.bold: true
                        }
                        Label {
                            width: parent.width
                            text: "Free public API. No registration or API key needed. Enabling live departures shares your selected station pair with hux.azurewebsites.net."
                            opacity: 0.7
                        }
                        Action {
                            width: parent.width
                            text: root.rail && root.rail.publicDataEnabled ? "Disable live departures" : "Enable live departures"
                            bordered: true
                            onClicked: if (root.rail)
                                root.rail.setPublicDataEnabled(!root.rail.publicDataEnabled)
                        }
                        Action {
                            text: "About Huxley ↗"
                            onClicked: Qt.openUrlExternally("https://hux.azurewebsites.net")
                        }
                        Label {
                            width: parent.width
                            text: root.rail ? root.rail.message : ""
                            visible: text !== ""
                            font.pixelSize: Style.font.bodySmall
                        }
                        Action {
                            width: parent.width
                            text: root.rail && root.rail.demo ? "Turn off demo data" : "Preview with fictional demo data"
                            bordered: true
                            onClicked: if (root.rail)
                                root.rail.setDemo(!root.rail.demo)
                        }
                        Label {
                            width: parent.width
                            text: "Great Britain · Direct services only\nLive data: Huxley · Network Rail / National Rail. Station names/codes: Office of Rail and Road, Open Government Licence v3.0."
                            font.pixelSize: Style.font.caption
                            opacity: 0.55
                        }
                    }
                }
                Column {
                    id: boardContent
                    visible: !root.editing && !!root.rail
                    width: parent.width
                    height: parent.height - Style.space(50)
                    spacing: Style.space(9)
                    Row {
                        width: parent.width
                        spacing: Style.space(6)
                        Repeater {
                            model: root.rail ? root.rail.journeys : []
                            Action {
                                required property var modelData
                                width: (boardContent.width - Style.space(12)) / Math.max(1, root.rail.journeys.length)
                                text: modelData.label.length > 15 ? modelData.label.slice(0, 14) + "…" : modelData.label
                                tooltipText: modelData.label + " · " + modelData.origin + " ⇄ " + modelData.destination
                                selected: root.rail.savedJourney && root.rail.savedJourney.id === modelData.id
                                bordered: true
                                onClicked: {
                                    root.expandedId = "";
                                    root.rail.select(modelData.id);
                                    list.contentY = 0;
                                }
                            }
                        }
                    }
                    Label {
                        width: parent.width
                        font.bold: true
                        text: root.rail && root.rail.journey ? root.rail.stationName(root.rail.journey.origin) + " → " + root.rail.stationName(root.rail.journey.destination) : "Add a journey in Settings"
                    }
                    Row {
                        width: parent.width
                        spacing: Style.space(6)
                        Action {
                            text: "← Earlier"
                            enabled: root.rail && root.rail.timeOffset > -120
                            tooltipText: "One hour earlier (up to two hours back)"
                            onClicked: {
                                root.expandedId = "";
                                root.rail.shiftWindow(-60);
                                list.contentY = 0;
                            }
                        }
                        Action {
                            text: "Now"
                            visible: root.rail && root.rail.timeOffset !== 0
                            onClicked: {
                                root.expandedId = "";
                                root.rail.currentWindow();
                                list.contentY = 0;
                            }
                        }
                        Action {
                            text: "Later →"
                            enabled: root.rail && root.rail.timeOffset < 60
                            tooltipText: "One hour later (the feed limits how far ahead you can browse)"
                            onClicked: {
                                root.expandedId = "";
                                root.rail.shiftWindow(60);
                                list.contentY = 0;
                            }
                        }
                        Action {
                            text: "Outbound"
                            selected: root.rail && !root.rail.returning
                            enabled: root.rail && !!root.rail.savedJourney
                            onClicked: {
                                root.expandedId = "";
                                root.rail.setDirection(false);
                                list.contentY = 0;
                            }
                        }
                        Action {
                            text: "Return"
                            selected: root.rail && root.rail.returning
                            enabled: root.rail && !!root.rail.savedJourney
                            onClicked: {
                                root.expandedId = "";
                                root.rail.setDirection(true);
                                list.contentY = 0;
                            }
                        }
                    }
                    Label {
                        width: parent.width
                        visible: text !== ""
                        font.pixelSize: Style.font.bodySmall
                        text: !root.rail ? "" : root.rail.demo ? "DEMO — Fictional times. Do not use for travel." : !root.rail.publicDataEnabled ? "Enable live departures in Settings to connect to Huxley. No account needed." : root.rail.board.error || (root.rail.board.complete === false ? "Partial coverage — some departures may be missing. " + (root.rail.board.errors || []).map(function (e) {
                                return e.message;
                            }).join(" ") : "")
                        color: Color.accent
                    }
                    Row {
                        width: parent.width
                        Label {
                            width: Style.space(72)
                            text: "DUE"
                            font.pixelSize: Style.font.caption
                            opacity: 0.55
                        }
                        Label {
                            width: parent.width - Style.space(142)
                            text: "SERVICE / EXPECTED"
                            font.pixelSize: Style.font.caption
                            opacity: 0.55
                        }
                        Label {
                            width: Style.space(70)
                            text: "PLATFORM"
                            font.pixelSize: Style.font.caption
                            opacity: 0.55
                            horizontalAlignment: Text.AlignRight
                        }
                    }
                    ListView {
                        id: list
                        width: parent.width
                        contentWidth: width
                        flickableDirection: Flickable.VerticalFlick
                        height: Math.max(Style.space(80), boardContent.height - y - footer.height - Style.space(12))
                        clip: true
                        spacing: Style.space(5)
                        boundsBehavior: Flickable.StopAtBounds
                        model: ListModel {
                            id: rowsModel
                            dynamicRoles: true
                        }
                        QQC.ScrollBar.vertical: QQC.ScrollBar {}
                        Label {
                            anchors.centerIn: parent
                            width: parent.width - Style.space(20)
                            horizontalAlignment: Text.AlignHCenter
                            visible: rowsModel.count === 0
                            text: root.rail && root.rail.busy ? "Loading departures…" : root.rail && root.rail.age >= 0 && !root.rail.board.error ? "No departures returned for this route. Check National Rail if you expect a service." : "Your departures will appear here."
                            opacity: 0.65
                        }
                        delegate: Item {
                            id: trainDelegate
                            required property var item
                            required property int index
                            width: list.width
                            height: trainRow.height
                            Rectangle {
                                id: trainRow
                                readonly property var item: trainDelegate.item
                                readonly property int index: trainDelegate.index
                                x: Style.space(3)
                                width: parent.width - Style.space(6)
                                height: rowContent.implicitHeight + Style.space(18)
                                color: activeFocus ? Style.focusFillFor(root.ink, Color.accent) : Qt.rgba(root.ink.r, root.ink.g, root.ink.b, 0.035)
                                border.width: activeFocus || expanded ? 1 : 0
                                border.color: Color.accent
                                radius: Style.cornerRadius
                                activeFocusOnTab: true
                                Accessible.role: Accessible.Button
                                Accessible.name: item.scheduled + " to " + item.destination + ". " + item.status + ". Platform " + (item.platform || "not announced")
                                readonly property bool expanded: root.expandedId === item.id
                                readonly property var loaded: root.rail ? root.rail.details[root.rail.queryKey + ":" + item.id] : null
                                readonly property var detail: loaded && loaded.details ? loaded.details : item
                                function activate() {
                                    root.expandedId = expanded ? "" : item.id;
                                    root.rail.trackTrain(root.expandedId ? item : null);
                                }
                                Keys.onReturnPressed: activate()
                                Keys.onSpacePressed: activate()
                                onActiveFocusChanged: if (activeFocus)
                                    list.positionViewAtIndex(index, ListView.Contain)
                                MouseArea {
                                    anchors.fill: parent
                                    onClicked: {
                                        trainRow.forceActiveFocus();
                                        trainRow.activate();
                                    }
                                }
                                Column {
                                    id: rowContent
                                    x: Style.space(8)
                                    y: Style.space(9)
                                    width: parent.width - Style.space(16)
                                    spacing: Style.space(5)
                                    Row {
                                        width: parent.width
                                        Column {
                                            width: Style.space(64)
                                            Label {
                                                text: trainRow.item.scheduled
                                                font.bold: true
                                                font.pixelSize: Style.font.title
                                            }
                                            Label {
                                                visible: trainRow.item.tomorrow
                                                text: "Tomorrow"
                                                font.pixelSize: Style.font.caption
                                            }
                                        }
                                        Column {
                                            width: parent.width - Style.space(130)
                                            spacing: Style.space(3)
                                            Label {
                                                width: parent.width
                                                text: trainRow.item.destination
                                                font.bold: true
                                                elide: Text.ElideRight
                                                maximumLineCount: 1
                                            }
                                            Label {
                                                width: parent.width
                                                text: (trainRow.item.trackingOnly ? "Tracking · " : trainRow.item.lastKnown ? "Last known · " : "") + (trainRow.loaded && trainRow.loaded.ok && trainRow.loaded.details.departed ? "Departed" : trainRow.item.status)
                                                color: trainRow.item.cancelled || trainRow.item.removed ? Color.urgent : trainRow.item.delay > 0 || trainRow.item.uncertain ? Color.accent : root.ink
                                                font.pixelSize: Style.font.bodySmall
                                            }
                                            Label {
                                                width: parent.width
                                                text: (trainRow.item.mode !== "train" ? trainRow.item.mode.toUpperCase() + " · " : "") + trainRow.item.operator
                                                opacity: 0.55
                                                font.pixelSize: Style.font.caption
                                            }
                                        }
                                        Column {
                                            width: Style.space(66)
                                            Label {
                                                width: parent.width
                                                text: trainRow.item.platform || "TBA"
                                                font.bold: true
                                                horizontalAlignment: Text.AlignRight
                                            }
                                            Label {
                                                visible: !!trainRow.item.platformChanged
                                                text: "Changed"
                                                font.pixelSize: Style.font.caption
                                                color: Color.accent
                                            }
                                        }
                                    }
                                    Column {
                                        width: parent.width
                                        visible: trainRow.expanded
                                        spacing: Style.space(5)
                                        Repeater {
                                            model: trainRow.detail.notices || []
                                            Label {
                                                required property string modelData
                                                width: rowContent.width
                                                text: modelData
                                                font.pixelSize: Style.font.bodySmall
                                                color: Color.accent
                                            }
                                        }
                                        Label {
                                            width: parent.width
                                            visible: text !== ""
                                            font.pixelSize: Style.font.bodySmall
                                            text: trainRow.loaded && !trainRow.loaded.ok ? trainRow.loaded.error : root.rail && root.rail.detailBusy && !(trainRow.detail.calls || []).length ? "Loading journey progress…" : !(trainRow.detail.calls || []).length ? "Calling points unavailable. Open National Rail for details." : "Journey stops · scheduled and reported times"
                                        }
                                        Label {
                                            width: parent.width
                                            visible: !!trainRow.detail.progress
                                            text: trainRow.loaded && !trainRow.loaded.ok && !trainRow.loaded.details ? "Board calling points · live progress unavailable" : trainRow.detail.progress || ""
                                            font.bold: true
                                            color: Color.accent
                                        }
                                        Label {
                                            width: parent.width
                                            visible: !!trainRow.detail.timeline
                                            text: (trainRow.detail.progressCount ? trainRow.detail.progressCount + " · " : "") + "Station reports, not GPS position"
                                            font.pixelSize: Style.font.caption
                                            opacity: 0.65
                                        }
                                        Repeater {
                                            model: trainRow.detail.timeline || (trainRow.detail.calls || [])
                                            delegate: Row {
                                                required property var modelData
                                                width: rowContent.width
                                                spacing: Style.space(8)
                                                Item {
                                                    width: Style.space(12)
                                                    height: stopText.implicitHeight + Style.space(8)
                                                    visible: !modelData.heading
                                                    Rectangle {
                                                        anchors.horizontalCenter: parent.horizontalCenter
                                                        width: 1
                                                        height: parent.height
                                                        color: root.ink
                                                        opacity: 0.2
                                                    }
                                                    Rectangle {
                                                        anchors.horizontalCenter: parent.horizontalCenter
                                                        y: Style.space(5)
                                                        width: Style.space(8)
                                                        height: width
                                                        radius: width / 2
                                                        color: modelData.reported ? Color.accent : Color.popups.background
                                                        border.width: 1
                                                        border.color: modelData.cancelled ? Color.urgent : Color.accent
                                                    }
                                                }
                                                Column {
                                                    id: stopText
                                                    width: parent.width - Style.space(20)
                                                    spacing: Style.space(2)
                                                    Label {
                                                        width: parent.width
                                                        text: (modelData.scheduled ? modelData.scheduled + "  " : "") + modelData.name + (modelData.boarding ? " · Board here" : modelData.destination ? " · Your destination" : "")
                                                        font.bold: !!modelData.heading || !!modelData.boarding || !!modelData.destination || !!modelData.lastReported
                                                        font.pixelSize: Style.font.bodySmall
                                                        color: modelData.lastReported ? Color.accent : root.ink
                                                    }
                                                    Label {
                                                        width: parent.width
                                                        visible: !modelData.heading
                                                        text: (modelData.timing || modelData.expected || "No timing report") + (modelData.lastReported ? " · Last report" : modelData.nextStop ? " · Next scheduled stop" : "")
                                                        font.pixelSize: Style.font.caption
                                                        color: modelData.cancelled ? Color.urgent : root.ink
                                                        opacity: 0.7
                                                    }
                                                }
                                            }
                                        }
                                        Label {
                                            width: parent.width
                                            visible: !!trainRow.detail.generatedAt
                                            text: root.rail ? "Progress updated " + Math.max(0, Math.floor((root.rail.now - (trainRow.detail.generatedAt || 0)) / 60)) + "m ago" : ""
                                            font.pixelSize: Style.font.caption
                                            opacity: 0.6
                                        }
                                    }
                                }
                            }
                        }
                    }
                    Column {
                        id: footer
                        width: parent.width
                        spacing: Style.space(2)
                        Row {
                            width: parent.width
                            spacing: Style.space(4)
                            Action {
                                text: "Notices (" + (root.rail ? (root.rail.board.notices || []).length : 0) + ") " + (root.showNotices ? "−" : "+")
                                onClicked: root.showNotices = !root.showNotices
                            }
                            Action {
                                text: root.rail && root.rail.paused ? "Resume" : "Pause"
                                onClicked: root.rail.setPaused(!root.rail.paused)
                            }
                            Action {
                                text: root.rail && root.rail.busy ? "Loading…" : "Refresh"
                                enabled: root.rail && !root.rail.busy && !root.rail.paused
                                onClicked: root.rail.refresh(true)
                            }
                            Action {
                                text: "National Rail ↗"
                                onClicked: root.rail.nationalRail()
                            }
                        }
                        Flickable {
                            visible: root.showNotices
                            width: parent.width
                            height: visible ? Math.min(Style.space(100), noticeText.implicitHeight) : 0
                            contentHeight: noticeText.implicitHeight
                            contentWidth: width
                            flickableDirection: Flickable.VerticalFlick
                            clip: true
                            Label {
                                id: noticeText
                                width: parent.width
                                text: (root.rail ? (root.rail.board.notices || []).join("\n\n") || "No station notices returned. Check National Rail for wider disruption." : "") + "\n\nData: Huxley · National Rail / Network Rail"
                                font.pixelSize: Style.font.bodySmall
                            }
                            QQC.ScrollBar.vertical: QQC.ScrollBar {}
                        }
                        Label {
                            width: parent.width
                            text: root.rail ? root.rail.freshness + (root.rail.board.window ? " · " + root.rail.board.window : "") + " · Huxley" : ""
                            font.pixelSize: Style.font.caption
                            color: root.rail && root.rail.stale ? Color.accent : root.ink
                            opacity: 0.7
                            wrapMode: Text.NoWrap
                            elide: Text.ElideRight
                        }
                    }
                }
            }
        }
    }
    function updateRows() {
        var rows = rail ? rail.board.rows || [] : [];
        // Reconcile by identity so refresh preserves delegates, focus and scroll.
        for (var i = 0; i < rows.length; i++) {
            if (i < rowsModel.count && rowsModel.get(i).item.id === rows[i].id)
                rowsModel.setProperty(i, "item", rows[i]);
            else {
                var existing = -1;
                for (var j = i + 1; j < rowsModel.count; j++)
                    if (rowsModel.get(j).item.id === rows[i].id) {
                        existing = j;
                        break;
                    }
                if (existing >= 0) {
                    rowsModel.move(existing, i, 1);
                    rowsModel.setProperty(i, "item", rows[i]);
                } else
                    rowsModel.insert(i, {
                        item: rows[i]
                    });
            }
        }
        while (rowsModel.count > rows.length)
            rowsModel.remove(rowsModel.count - 1);
    }
    Connections {
        target: root.rail
        function onBoardChanged() {
            root.updateRows();
        }
    }
    Component.onCompleted: {
        sync();
        updateRows();
    }
}
