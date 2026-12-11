import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland

PanelWindow {
    id: chatWindow

    // Posisi target terhubung dengan Character
    property int targetOrbX: 1380
    property int targetOrbY: 400
    property int targetOrbSize: 96

    // Referensi ke CoreClient
    property var coreClient: null
    property bool showModelPicker: false
    property bool showSessionPicker: false

    visible: false

    // Dimensi panel chat standar desktop
    implicitWidth: 400
    implicitHeight: 540

    WlrLayershell.layer: WlrLayer.Top
    WlrLayershell.namespace: "arviine-chat"
    exclusionMode: ExclusionMode.Ignore

    // Ambil keyboard focus saat panel terbuka
    WlrLayershell.keyboardFocus: visible ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.None

    color: "transparent"

    anchors {
        top: true
        left: true
    }

    margins {
        left: {
            var preferredLeft = targetOrbX - chatWindow.implicitWidth - 14;
            if (preferredLeft < 16) {
                // Balik ke sebelah kanan jika mepet kiri
                return Math.min(Screen.width - chatWindow.implicitWidth - 16, targetOrbX + targetOrbSize + 14);
            }
            return preferredLeft;
        }
        top: {
            var preferredTop = targetOrbY - 40;
            return Math.max(16, Math.min(Screen.height - chatWindow.implicitHeight - 16, preferredTop));
        }
    }

    signal stateSelected(string newState)
    signal closeRequested()

    // Daftar Perintah Slash Lengkap
    readonly property var slashCommands: [
        { cmd: "/clear", desc: "Bersihkan pesan pada sesi aktif", action: "clear" },
        { cmd: "/new", desc: "Mulai sesi percakapan baru yang bersih", action: "new" },
        { cmd: "/resume", desc: "Lanjutkan percakapan dari sesi sebelumnya (/resume <id>)", action: "resume" },
        { cmd: "/sessions", desc: "Buka menu popup daftar riwayat sesi", action: "sessions" },
        { cmd: "/session", desc: "Lihat status sesi aktif saat ini", action: "session" },
        { cmd: "/compact", desc: "Rangkum riwayat lama agar konteks tetap ringan", action: "compact" },
        { cmd: "/model", desc: "Ganti model aktif (/model <nama>)", action: "model" },
        { cmd: "/models", desc: "Buka menu popup pilihan model", action: "models" },
        { cmd: "/help", desc: "Tampilkan bantuan perintah", action: "help" }
    ]

    property int selectedSlashIndex: 0

    function getFilteredSlashCommands() {
        var txt = inputField.text.trim().toLowerCase();
        if (!txt.startsWith("/") || txt.includes(" ")) return [];
        var term = txt.substring(1);
        var res = [];
        for (var i = 0; i < slashCommands.length; i++) {
            var c = slashCommands[i];
            var cName = c.cmd.substring(1).toLowerCase();
            if (term === "" || cName.indexOf(term) === 0) {
                res.push(c);
            }
        }
        return res;
    }

    function selectSlashCommand(cmdObj) {
        if (!cmdObj) return;
        if (cmdObj.action === "model") {
            inputField.text = "/model ";
            inputField.cursorPosition = inputField.text.length;
            inputField.forceActiveFocus();
        } else if (cmdObj.action === "resume") {
            inputField.text = "/resume ";
            inputField.cursorPosition = inputField.text.length;
            inputField.forceActiveFocus();
        } else {
            inputField.text = cmdObj.cmd;
            inputField.accepted();
        }
    }

    Rectangle {
        id: panelRoot
        anchors.fill: parent
        radius: 16
        color: Qt.rgba(0.09, 0.11, 0.18, 0.96)
        border.color: Qt.rgba(0.35, 0.55, 0.95, 0.35)
        border.width: 1.5
        clip: true

        focus: chatWindow.visible
        Keys.onEscapePressed: {
            if (chatWindow.showModelPicker) {
                chatWindow.showModelPicker = false;
            } else if (chatWindow.showSessionPicker) {
                chatWindow.showSessionPicker = false;
            } else if (inputField.text.startsWith("/")) {
                inputField.text = "";
            } else {
                chatWindow.visible = false;
                chatWindow.closeRequested();
            }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 14
            spacing: 8

            // 1. Header Panel
            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 32
                Layout.maximumHeight: 32
                spacing: 8

                // Status Indicator
                Rectangle {
                    width: 9
                    height: 9
                    radius: 4.5
                    color: (coreClient && coreClient.isConnected) ? "#00e676" : "#ff5252"

                    SequentialAnimation on opacity {
                        running: !coreClient || !coreClient.isConnected
                        loops: Animation.Infinite
                        NumberAnimation { to: 0.3; duration: 600 }
                        NumberAnimation { to: 1.0; duration: 600 }
                    }
                }

                // Title
                Text {
                    text: "Arviine"
                    color: "#ffffff"
                    font.bold: true
                    font.pixelSize: 13
                }

                // Clickable Model Switcher Badge (Pill)
                Rectangle {
                    id: modelBadge
                    Layout.preferredHeight: 24
                    Layout.preferredWidth: Math.min(150, modelBadgeText.implicitWidth + 18)
                    radius: 12
                    color: modelBadgeArea.containsMouse ? Qt.rgba(0.28, 0.38, 0.58, 0.8) : Qt.rgba(0.18, 0.24, 0.38, 0.7)
                    border.color: Qt.rgba(0.4, 0.6, 1.0, 0.35)
                    border.width: 1

                    RowLayout {
                        anchors.centerIn: parent
                        spacing: 4

                        Text {
                            id: modelBadgeText
                            text: (coreClient && coreClient.modelName) ? coreClient.modelName : "Pilih Model"
                            color: "#90caf9"
                            font.pixelSize: 10
                            font.bold: true
                            elide: Text.ElideRight
                            Layout.maximumWidth: 120
                        }

                        Text {
                            text: "▾"
                            color: "#90caf9"
                            font.pixelSize: 10
                        }
                    }

                    MouseArea {
                        id: modelBadgeArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            chatWindow.showModelPicker = !chatWindow.showModelPicker;
                            if (chatWindow.showModelPicker && coreClient) {
                                coreClient.requestModels();
                            }
                        }
                    }
                }

                // Clickable Session Switcher Badge (Pill)
                Rectangle {
                    id: sessionBadge
                    Layout.preferredHeight: 24
                    Layout.preferredWidth: Math.min(130, sessionBadgeText.implicitWidth + 18)
                    radius: 12
                    color: sessionBadgeArea.containsMouse ? Qt.rgba(0.20, 0.40, 0.35, 0.8) : Qt.rgba(0.12, 0.25, 0.22, 0.7)
                    border.color: Qt.rgba(0.3, 0.8, 0.65, 0.35)
                    border.width: 1

                    RowLayout {
                        anchors.centerIn: parent
                        spacing: 4

                        Text {
                            id: sessionBadgeText
                            text: (coreClient && coreClient.activeSessionTitle) ? coreClient.activeSessionTitle : "Sesi"
                            color: "#80cbc4"
                            font.pixelSize: 10
                            font.bold: true
                            elide: Text.ElideRight
                            Layout.maximumWidth: 100
                        }

                        Text {
                            text: "▾"
                            color: "#80cbc4"
                            font.pixelSize: 10
                        }
                    }

                    MouseArea {
                        id: sessionBadgeArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            chatWindow.showSessionPicker = !chatWindow.showSessionPicker;
                            if (chatWindow.showSessionPicker && coreClient) {
                                coreClient.requestSessionsList();
                            }
                        }
                    }
                }

                Item {
                    Layout.fillWidth: true // Spacer
                }

                // Tombol Sesi Baru (＋)
                Rectangle {
                    width: 26
                    height: 26
                    radius: 13
                    color: newSessIconArea.containsMouse ? Qt.rgba(0.0, 0.8, 0.6, 0.25) : Qt.rgba(1, 1, 1, 0.08)

                    Text {
                        anchors.centerIn: parent
                        text: "＋"
                        color: "#80cbc4"
                        font.pixelSize: 13
                        font.bold: true
                    }

                    MouseArea {
                        id: newSessIconArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (coreClient) coreClient.newSession("");
                        }
                    }
                }

                // Tombol Clear Session (Sapu)
                Rectangle {
                    width: 26
                    height: 26
                    radius: 13
                    color: clearBtnArea.containsMouse ? Qt.rgba(1, 1, 1, 0.18) : Qt.rgba(1, 1, 1, 0.08)

                    Text {
                        anchors.centerIn: parent
                        text: "🧹"
                        font.pixelSize: 12
                    }

                    MouseArea {
                        id: clearBtnArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            messageModel.clear();
                            if (coreClient) coreClient.clearSession();
                            messageModel.append({
                                sender: "system",
                                text: "✨ Sesi percakapan telah dibersihkan & riwayat context di-reset.",
                                isError: false
                            });
                        }
                    }
                }

                // Tombol Tutup Panel
                Rectangle {
                    width: 26
                    height: 26
                    radius: 13
                    color: closeArea.containsMouse ? Qt.rgba(1, 1, 1, 0.18) : "transparent"

                    Text {
                        anchors.centerIn: parent
                        text: "✕"
                        color: "#cccccc"
                        font.pixelSize: 12
                    }

                    MouseArea {
                        id: closeArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            chatWindow.visible = false;
                            chatWindow.closeRequested();
                        }
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 1
                Layout.maximumHeight: 1
                color: Qt.rgba(1, 1, 1, 0.08)
            }

            // 2. Chat History ListView
            ListView {
                id: chatList
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 10

                model: ListModel {
                    id: messageModel
                    ListElement {
                        sender: "assistant"
                        text: "Halo! Saya Arviine, asisten desktop pribadimu. Ada yang bisa kubantu?\n\nKetik '/' untuk melihat daftar perintah cepat."
                        callId: ""
                        tool: ""
                        summary: ""
                        resume: ""
                        graceSeconds: 0
                        undoSeconds: 0
                        remainingGrace: 0
                        remainingUndo: 0
                        status: ""
                        statusSummary: ""
                        risk: ""
                        expiresAt: 0
                        isError: false
                    }
                }

                delegate: Column {
                    width: chatList.width
                    spacing: 6

                    // 1. System / Command Notice (Pill tengah)
                    Rectangle {
                        visible: model.sender === "system"
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: Math.min(parent.width * 0.92, sysText.implicitWidth + 20)
                        height: sysText.implicitHeight + 10
                        radius: 8
                        color: Qt.rgba(0.15, 0.20, 0.30, 0.75)
                        border.color: Qt.rgba(0.4, 0.6, 0.9, 0.25)

                        Text {
                            id: sysText
                            anchors.fill: parent
                            anchors.margins: 6
                            text: model.text
                            color: "#80d8ff"
                            wrapMode: Text.Wrap
                            font.pixelSize: 11
                            horizontalAlignment: Text.AlignHCenter
                        }
                    }

                    // 2. User / Assistant / Error Message Bubble
                    Rectangle {
                        visible: model.sender === "user" || model.sender === "assistant" || model.sender === "error"
                        width: Math.min(parent.width * 0.88, msgText.implicitWidth + 24)
                        height: msgText.implicitHeight + 16
                        radius: 12
                        color: {
                            if (model.isError) return Qt.rgba(0.85, 0.20, 0.20, 0.85);
                            if (model.sender === "user") return "#2962ff";
                            return Qt.rgba(0.18, 0.22, 0.32, 0.90);
                        }
                        anchors.right: model.sender === "user" ? parent.right : undefined
                        anchors.left: (model.sender !== "user" && model.sender !== "system") ? parent.left : undefined

                        Text {
                            id: msgText
                            anchors.fill: parent
                            anchors.margins: 10
                            text: model.text + (model.sender === "assistant" && coreClient && coreClient.isBusy && index === messageModel.count - 1 ? " ▍" : "")
                            color: "#ffffff"
                            wrapMode: Text.Wrap
                            font.pixelSize: 12
                        }
                    }

                    // 3. Notice Card (Tool Notify dengan jeda grace & tombol Batalkan / Urungkan)
                    Rectangle {
                        visible: model.sender === "notice_card"
                        width: Math.min(chatList.width * 0.95, 360)
                        anchors.horizontalCenter: parent.horizontalCenter
                        height: noticeCol.implicitHeight + 18
                        radius: 12
                        color: Qt.rgba(0.09, 0.13, 0.22, 0.96)
                        border.color: {
                            if (model.status === "waiting_grace") return "#ffb300";
                            if (model.status === "ok") return Qt.rgba(0.0, 0.9, 0.46, 0.6);
                            if (model.status === "vetoed") return "#ff7043";
                            if (model.status === "undone") return "#b388ff";
                            if (model.status === "failed") return "#ff5252";
                            return Qt.rgba(0.3, 0.5, 0.9, 0.4);
                        }
                        border.width: model.status === "waiting_grace" ? 1.5 : 1

                        ColumnLayout {
                            id: noticeCol
                            anchors.fill: parent
                            anchors.margins: 9
                            spacing: 6

                            // Header: Icon + Tool + Status Badge
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 6

                                Text {
                                    text: "🔔 Aksi: " + model.tool
                                    color: "#90caf9"
                                    font.bold: true
                                    font.pixelSize: 11
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                }

                                Rectangle {
                                    radius: 6
                                    Layout.preferredHeight: 18
                                    Layout.preferredWidth: noticeBadgeText.implicitWidth + 10
                                    color: {
                                        if (model.status === "waiting_grace") return Qt.rgba(1.0, 0.7, 0.0, 0.25);
                                        if (model.status === "ok") return Qt.rgba(0.0, 0.9, 0.46, 0.25);
                                        if (model.status === "vetoed") return Qt.rgba(1.0, 0.44, 0.26, 0.25);
                                        if (model.status === "undone") return Qt.rgba(0.7, 0.53, 1.0, 0.25);
                                        if (model.status === "failed") return Qt.rgba(1.0, 0.32, 0.32, 0.25);
                                        return Qt.rgba(0.2, 0.4, 0.8, 0.25);
                                    }
                                    border.color: {
                                        if (model.status === "waiting_grace") return "#ffb300";
                                        if (model.status === "ok") return "#00e676";
                                        if (model.status === "vetoed") return "#ff7043";
                                        if (model.status === "undone") return "#b388ff";
                                        return "#448aff";
                                    }
                                    border.width: 1

                                    Text {
                                        id: noticeBadgeText
                                        anchors.centerIn: parent
                                        font.pixelSize: 9
                                        font.bold: true
                                        color: {
                                            if (model.status === "waiting_grace") return "#ffca28";
                                            if (model.status === "ok") return "#69f0ae";
                                            if (model.status === "vetoed") return "#ff8a65";
                                            if (model.status === "undone") return "#d1c4e9";
                                            return "#82b1ff";
                                        }
                                        text: {
                                            if (model.status === "waiting_grace") return "Jeda (" + model.remainingGrace + "s)";
                                            if (model.status === "running") return "Mengeksekusi...";
                                            if (model.status === "ok") return "Selesai ✓";
                                            if (model.status === "vetoed") return "Dibatalkan ✕";
                                            if (model.status === "undone") return "Diurungkan ↺";
                                            if (model.status === "failed") return "Gagal ⚠️";
                                            return model.status;
                                        }
                                    }
                                }
                            }

                            // Summary text
                            Text {
                                Layout.fillWidth: true
                                text: model.summary
                                color: "#ffffff"
                                font.pixelSize: 11
                                font.bold: true
                                wrapMode: Text.Wrap
                            }

                            // Résumé box (if provided)
                            Rectangle {
                                visible: model.resume !== ""
                                Layout.fillWidth: true
                                Layout.preferredHeight: resumeText.implicitHeight + 8
                                radius: 6
                                color: Qt.rgba(0.05, 0.07, 0.12, 0.9)
                                border.color: Qt.rgba(1, 1, 1, 0.08)

                                Text {
                                    id: resumeText
                                    anchors.fill: parent
                                    anchors.margins: 4
                                    text: model.resume
                                    color: "#b0bec5"
                                    font.pixelSize: 10
                                    font.family: "monospace"
                                    wrapMode: Text.Wrap
                                }
                            }

                            // Action footer (Tombol Batalkan selama grace_s / Tombol Urungkan selama undo_s)
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 6

                                // Status note text
                                Text {
                                    Layout.fillWidth: true
                                    font.pixelSize: 10
                                    color: model.status === "waiting_grace" ? "#ffca28" : "#9e9e9e"
                                    text: {
                                        if (model.status === "waiting_grace") return "Akan dijalankan dalam " + model.remainingGrace + " detik...";
                                        return model.statusSummary;
                                    }
                                    elide: Text.ElideRight
                                }

                                // Tombol Batalkan (selama waiting_grace)
                                Rectangle {
                                    visible: model.status === "waiting_grace"
                                    Layout.preferredHeight: 24
                                    Layout.preferredWidth: 80
                                    radius: 6
                                    color: vetoBtnArea.containsMouse ? "#e53935" : "#c62828"

                                    Text {
                                        anchors.centerIn: parent
                                        text: "✕ Batalkan"
                                        color: "#ffffff"
                                        font.bold: true
                                        font.pixelSize: 10
                                    }

                                    MouseArea {
                                        id: vetoBtnArea
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            if (coreClient) coreClient.sendVeto(model.callId);
                                            messageModel.setProperty(index, "status", "vetoed");
                                            messageModel.setProperty(index, "statusSummary", "Dibatalkan oleh pengguna.");
                                        }
                                    }
                                }

                                // Tombol Urungkan (setelah selesai ok dan remainingUndo > 0)
                                Rectangle {
                                    visible: model.status === "ok" && model.remainingUndo > 0
                                    Layout.preferredHeight: 24
                                    Layout.preferredWidth: 100
                                    radius: 6
                                    color: undoBtnArea.containsMouse ? "#7e57c2" : "#5e35b1"

                                    Text {
                                        anchors.centerIn: parent
                                        text: "↺ Urungkan (" + model.remainingUndo + "s)"
                                        color: "#ffffff"
                                        font.bold: true
                                        font.pixelSize: 10
                                    }

                                    MouseArea {
                                        id: undoBtnArea
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            if (coreClient) coreClient.sendVeto(model.callId);
                                            messageModel.setProperty(index, "status", "undone");
                                            messageModel.setProperty(index, "statusSummary", "Mengurungkan aksi...");
                                            messageModel.setProperty(index, "remainingUndo", 0);
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 4. Confirm Card (Tool Confirm atau Eskalasi S16 dengan tombol Approve & Reject)
                    Rectangle {
                        visible: model.sender === "confirm_card"
                        width: Math.min(chatList.width * 0.95, 360)
                        anchors.horizontalCenter: parent.horizontalCenter
                        height: confirmCol.implicitHeight + 18
                        radius: 12
                        color: Qt.rgba(0.12, 0.10, 0.18, 0.96)
                        border.color: {
                            if (model.status === "pending") return (model.risk === "escalated" ? "#ff5252" : "#ff9800");
                            if (model.status === "ok" || model.status === "approved") return "#00e676";
                            if (model.status === "rejected") return "#ef5350";
                            return Qt.rgba(1, 1, 1, 0.15);
                        }
                        border.width: model.status === "pending" ? 1.5 : 1

                        ColumnLayout {
                            id: confirmCol
                            anchors.fill: parent
                            anchors.margins: 9
                            spacing: 6

                            // Header: Icon + Title + Risk Badge
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 6

                                Text {
                                    text: "🛡️ " + (model.risk === "escalated" ? "ESKALASI APPROVE" : "Persetujuan Diperlukan")
                                    color: model.risk === "escalated" ? "#ff8a80" : "#ffb74d"
                                    font.bold: true
                                    font.pixelSize: 11
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                }

                                Rectangle {
                                    radius: 6
                                    Layout.preferredHeight: 18
                                    Layout.preferredWidth: confirmBadgeText.implicitWidth + 10
                                    color: {
                                        if (model.status === "pending") return Qt.rgba(1.0, 0.6, 0.0, 0.25);
                                        if (model.status === "approved" || model.status === "ok") return Qt.rgba(0.0, 0.9, 0.46, 0.25);
                                        if (model.status === "rejected") return Qt.rgba(1.0, 0.32, 0.32, 0.25);
                                        return Qt.rgba(0.5, 0.5, 0.5, 0.25);
                                    }
                                    border.color: {
                                        if (model.status === "pending") return "#ff9800";
                                        if (model.status === "approved" || model.status === "ok") return "#00e676";
                                        if (model.status === "rejected") return "#ef5350";
                                        return "#9e9e9e";
                                    }
                                    border.width: 1

                                    Text {
                                        id: confirmBadgeText
                                        anchors.centerIn: parent
                                        font.pixelSize: 9
                                        font.bold: true
                                        color: {
                                            if (model.status === "pending") return "#ffb74d";
                                            if (model.status === "approved" || model.status === "ok") return "#69f0ae";
                                            if (model.status === "rejected") return "#ff8a80";
                                            return "#cfd8dc";
                                        }
                                        text: {
                                            if (model.status === "pending") return "Menunggu";
                                            if (model.status === "approved") return "Disetujui ✓";
                                            if (model.status === "running") return "Mengeksekusi...";
                                            if (model.status === "ok") return "Selesai ✓";
                                            if (model.status === "rejected") return "Ditolak ✕";
                                            if (model.status === "timeout") return "Waktu Habis ⏱";
                                            if (model.status === "failed") return "Gagal ⚠️";
                                            return model.status;
                                        }
                                    }
                                }
                            }

                            // Summary (Core-generated per S6)
                            Text {
                                Layout.fillWidth: true
                                text: model.summary
                                color: "#ffffff"
                                font.pixelSize: 11
                                font.bold: true
                                wrapMode: Text.Wrap
                            }

                            // Risk explanation
                            Text {
                                Layout.fillWidth: true
                                text: model.risk === "escalated" ? "Aplikasi ini berisiko atau belum terdaftar di allowlist auto-close, sehingga mewajibkan konfirmasi eksplisit." : "Aksi ini berpotensi mengubah data sistem, silakan konfirmasi untuk melanjutkan."
                                color: "#b0bec5"
                                font.pixelSize: 10
                                wrapMode: Text.Wrap
                            }

                            // Action footer (Tombol Approve / Reject saat pending, atau status final)
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8

                                Text {
                                    visible: model.status !== "pending"
                                    Layout.fillWidth: true
                                    font.pixelSize: 10
                                    color: "#9e9e9e"
                                    text: model.statusSummary
                                    elide: Text.ElideRight
                                }

                                Item {
                                    visible: model.status === "pending"
                                    Layout.fillWidth: true
                                }

                                // Tombol Setujui (Approve)
                                Rectangle {
                                    visible: model.status === "pending"
                                    Layout.preferredHeight: 26
                                    Layout.preferredWidth: 85
                                    radius: 6
                                    color: approveBtnArea.containsMouse ? "#2e7d32" : "#1b5e20"

                                    Text {
                                        anchors.centerIn: parent
                                        text: "✓ Setujui"
                                        color: "#ffffff"
                                        font.bold: true
                                        font.pixelSize: 10
                                    }

                                    MouseArea {
                                        id: approveBtnArea
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            if (coreClient) coreClient.sendApproval(model.callId, "approve");
                                            messageModel.setProperty(index, "status", "approved");
                                            messageModel.setProperty(index, "statusSummary", "Disetujui. Menjalankan...");
                                        }
                                    }
                                }

                                // Tombol Tolak (Reject)
                                Rectangle {
                                    visible: model.status === "pending"
                                    Layout.preferredHeight: 26
                                    Layout.preferredWidth: 85
                                    radius: 6
                                    color: rejectBtnArea.containsMouse ? "#c62828" : "#b71c1c"

                                    Text {
                                        anchors.centerIn: parent
                                        text: "✕ Tolak"
                                        color: "#ffffff"
                                        font.bold: true
                                        font.pixelSize: 10
                                    }

                                    MouseArea {
                                        id: rejectBtnArea
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            if (coreClient) coreClient.sendApproval(model.callId, "reject");
                                            messageModel.setProperty(index, "status", "rejected");
                                            messageModel.setProperty(index, "statusSummary", "Ditolak oleh pengguna.");
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                onCountChanged: {
                    Qt.callLater(() => chatList.positionViewAtEnd());
                }
            }

            // 3. Demo State Manual (Collapsible Ringkas)
            Rectangle {
                id: demoCardWrapper
                Layout.fillWidth: true
                Layout.preferredHeight: cardToggle.isOpen ? 65 : 22
                Layout.maximumHeight: 70
                radius: 6
                color: Qt.rgba(0.13, 0.16, 0.24, 0.9)
                border.color: Qt.rgba(1, 1, 1, 0.10)
                clip: true

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 4
                    spacing: 3

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 14
                        Text {
                            text: "State Orb: " + ((coreClient && coreClient.state) ? coreClient.state : "idle")
                            color: "#90caf9"
                            font.pixelSize: 10
                            font.bold: true
                            Layout.fillWidth: true
                        }
                        Text {
                            id: cardToggle
                            property bool isOpen: false
                            text: isOpen ? "▲ Tutup Demo" : "▼ Tes State Manual"
                            color: "#80d8ff"
                            font.pixelSize: 10
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: cardToggle.isOpen = !cardToggle.isOpen
                            }
                        }
                    }

                    RowLayout {
                        visible: cardToggle.isOpen
                        Layout.fillWidth: true
                        Layout.preferredHeight: 22
                        spacing: 3

                        Repeater {
                            model: [
                                { name: "idle", label: "Idle" },
                                { name: "listening", label: "Listen" },
                                { name: "thinking", label: "Think" },
                                { name: "working", label: "Work" },
                                { name: "speaking", label: "Speak" },
                                { name: "error", label: "Error" }
                            ]

                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: 20
                                radius: 4
                                color: manualArea.containsMouse ? "#2979ff" : Qt.rgba(0.20, 0.25, 0.36, 0.8)

                                Text {
                                    anchors.centerIn: parent
                                    text: modelData.label
                                    color: "#ffffff"
                                    font.pixelSize: 9
                                }

                                MouseArea {
                                    id: manualArea
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: chatWindow.stateSelected(modelData.name)
                                }
                            }
                        }
                    }
                }
            }

            // 4. Input Text Field Bar dengan Tombol Stop & Kirim
            RowLayout {
                id: inputBarRow
                Layout.fillWidth: true
                Layout.preferredHeight: 40
                Layout.minimumHeight: 40
                Layout.maximumHeight: 40
                spacing: 6

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 38
                    Layout.maximumHeight: 38
                    radius: 8
                    color: Qt.rgba(0.14, 0.17, 0.25, 0.9)
                    border.color: inputField.activeFocus ? "#448aff" : Qt.rgba(1, 1, 1, 0.15)
                    border.width: inputField.activeFocus ? 1.5 : 1

                    TextInput {
                        id: inputField
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        verticalAlignment: TextInput.AlignVCenter
                        color: "#ffffff"
                        font.pixelSize: 12
                        clip: true

                        Text {
                            text: (coreClient && coreClient.isBusy) ? "Arviine sedang menjawab..." : "Ketik pesan atau '/' untuk perintah... (Enter kirim)"
                            color: "#777777"
                            font.pixelSize: 12
                            visible: !inputField.text && !inputField.activeFocus
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        // Navigasi keyboard di popup slash autocomplete
                        Keys.onDownPressed: (event) => {
                            var list = chatWindow.getFilteredSlashCommands();
                            if (list.length > 0) {
                                chatWindow.selectedSlashIndex = (chatWindow.selectedSlashIndex + 1) % list.length;
                                event.accepted = true;
                            }
                        }

                        Keys.onUpPressed: (event) => {
                            var list = chatWindow.getFilteredSlashCommands();
                            if (list.length > 0) {
                                chatWindow.selectedSlashIndex = (chatWindow.selectedSlashIndex - 1 + list.length) % list.length;
                                event.accepted = true;
                            }
                        }

                        Keys.onTabPressed: (event) => {
                            var list = chatWindow.getFilteredSlashCommands();
                            if (list.length > 0) {
                                var idx = Math.max(0, Math.min(chatWindow.selectedSlashIndex, list.length - 1));
                                chatWindow.selectSlashCommand(list[idx]);
                                event.accepted = true;
                            }
                        }

                        onAccepted: {
                            // Jika ada popup slash aktif dan user tekan Enter pada autocomplete
                            var slashList = chatWindow.getFilteredSlashCommands();
                            var rawTxt = text.trim();
                            if (rawTxt === "/" && slashList.length > 0) {
                                var idx = Math.max(0, Math.min(chatWindow.selectedSlashIndex, slashList.length - 1));
                                chatWindow.selectSlashCommand(slashList[idx]);
                                return;
                            }

                            var query = rawTxt;
                            if (query === "") return;
                            text = "";
                            chatWindow.selectedSlashIndex = 0;

                            // 1. Intersep Slash Commands
                            if (query.startsWith("/")) {
                                var parts = query.split(" ");
                                var cmd = parts[0].toLowerCase();
                                var arg = parts.slice(1).join(" ").trim();

                                if (cmd === "/clear" || cmd === "/reset") {
                                    messageModel.clear();
                                    if (coreClient) coreClient.clearSession();
                                    messageModel.append({
                                        sender: "system",
                                        text: "✨ Pesan pada sesi aktif telah dibersihkan.",
                                        callId: "", tool: "", summary: "", resume: "", graceSeconds: 0, undoSeconds: 0,
                                        remainingGrace: 0, remainingUndo: 0, status: "", statusSummary: "", risk: "", expiresAt: 0, isError: false
                                    });
                                    return;
                                }

                                if (cmd === "/new") {
                                    if (coreClient) coreClient.newSession(arg);
                                    return;
                                }

                                if (cmd === "/resume") {
                                    if (!arg) {
                                        chatWindow.showSessionPicker = true;
                                        if (coreClient) coreClient.requestSessionsList(30);
                                    } else {
                                        if (coreClient) coreClient.resumeSession(arg);
                                    }
                                    return;
                                }

                                if (cmd === "/sessions") {
                                    chatWindow.showSessionPicker = true;
                                    if (coreClient) coreClient.requestSessionsList(30);
                                    return;
                                }

                                if (cmd === "/session") {
                                    if (arg === "new") {
                                        if (coreClient) coreClient.newSession("");
                                        return;
                                    }
                                    if (coreClient) {
                                        coreClient.requestSessionInfo();
                                        coreClient.requestSessionsList(10);
                                    }
                                    return;
                                }

                                if (cmd === "/compact") {
                                    if (coreClient) coreClient.compactSession();
                                    messageModel.append({
                                        sender: "system",
                                        text: "🗜️ Merangkum riwayat percakapan lama...",
                                        callId: "", tool: "", summary: "", resume: "", graceSeconds: 0, undoSeconds: 0,
                                        remainingGrace: 0, remainingUndo: 0, status: "", statusSummary: "", risk: "", expiresAt: 0, isError: false
                                    });
                                    return;
                                }

                                if (cmd === "/model") {
                                    if (!arg) {
                                        messageModel.append({
                                            sender: "system",
                                            text: "ℹ️ Model aktif saat ini: " + (coreClient ? coreClient.modelName : "Z") + "\nCara pakai: /model <nama_model> (contoh: /model Z)\nKetik /models untuk melihat daftar pilihan model.",
                                            callId: "", tool: "", summary: "", resume: "", graceSeconds: 0, undoSeconds: 0,
                                            remainingGrace: 0, remainingUndo: 0, status: "", statusSummary: "", risk: "", expiresAt: 0, isError: false
                                        });
                                    } else {
                                        if (coreClient) coreClient.setModel(arg);
                                        messageModel.append({
                                            sender: "system",
                                            text: "🔄 Model aktif diubah ke: " + arg,
                                            callId: "", tool: "", summary: "", resume: "", graceSeconds: 0, undoSeconds: 0,
                                            remainingGrace: 0, remainingUndo: 0, status: "", statusSummary: "", risk: "", expiresAt: 0, isError: false
                                        });
                                    }
                                    return;
                                }

                                if (cmd === "/models") {
                                    chatWindow.showModelPicker = true;
                                    if (coreClient) coreClient.requestModels();
                                    messageModel.append({
                                        sender: "system",
                                        text: "📋 Membuka daftar pilihan model LLM...",
                                        callId: "", tool: "", summary: "", resume: "", graceSeconds: 0, undoSeconds: 0,
                                        remainingGrace: 0, remainingUndo: 0, status: "", statusSummary: "", risk: "", expiresAt: 0, isError: false
                                    });
                                    return;
                                }

                                if (cmd === "/help") {
                                    messageModel.append({
                                        sender: "system",
                                        text: "💡 Panduan Perintah Slash:\n" +
                                              "• /resume [id] - Lanjutkan percakapan dari sesi sebelumnya\n" +
                                              "• /sessions - Buka menu popup riwayat sesi\n" +
                                              "• /new [judul] - Mulai sesi percakapan baru\n" +
                                              "• /clear - Bersihkan pesan pada sesi aktif saat ini\n" +
                                              "• /session - Info status sesi dan context\n" +
                                              "• /compact - Rangkum riwayat lama agar konteks ringan\n" +
                                              "• /model <nama> - Ganti model LLM secara instan\n" +
                                              "• /models - Buka menu popup pilihan model\n" +
                                              "• /help - Tampilkan bantuan ini",
                                        callId: "", tool: "", summary: "", resume: "", graceSeconds: 0, undoSeconds: 0,
                                        remainingGrace: 0, remainingUndo: 0, status: "", statusSummary: "", risk: "", expiresAt: 0, isError: false
                                    });
                                    return;
                                }

                                messageModel.append({
                                    sender: "system",
                                    text: "⚠️ Perintah tidak dikenal: " + cmd + ". Ketik /help untuk panduan.",
                                    isError: false
                                });
                                return;
                            }

                            // 2. Pesan Chat Biasa ke LLM Core
                            if (!coreClient || !coreClient.isConnected) {
                                messageModel.append({
                                    sender: "error",
                                    text: "⚠️ Core daemon belum terhubung. Pastikan 'arviine-core' aktif.",
                                    isError: true
                                });
                                return;
                            }

                            if (coreClient.isBusy) {
                                return; // Abaikan jika sedang sibuk
                            }

                            messageModel.append({
                                sender: "user",
                                text: query,
                                callId: "",
                                tool: "",
                                summary: "",
                                resume: "",
                                graceSeconds: 0,
                                undoSeconds: 0,
                                remainingGrace: 0,
                                remainingUndo: 0,
                                status: "",
                                statusSummary: "",
                                risk: "",
                                expiresAt: 0,
                                isError: false
                            });

                            coreClient.sendChat(query);
                            chatList.positionViewAtEnd();
                        }
                    }
                }

                // Tombol Stop (Hanya muncul saat run sedang aktif)
                Rectangle {
                    visible: coreClient && coreClient.isBusy
                    Layout.preferredWidth: 38
                    Layout.preferredHeight: 38
                    radius: 8
                    color: stopArea.containsMouse ? "#d32f2f" : "#f44336"

                    Text {
                        anchors.centerIn: parent
                        text: "■"
                        color: "#ffffff"
                        font.pixelSize: 14
                    }

                    MouseArea {
                        id: stopArea
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (coreClient) coreClient.sendCancel();
                        }
                    }
                }

                // Tombol Kirim
                Rectangle {
                    visible: !coreClient || !coreClient.isBusy
                    Layout.preferredWidth: 38
                    Layout.preferredHeight: 38
                    radius: 8
                    color: sendArea.containsMouse ? "#1e88e5" : "#2979ff"

                    Text {
                        anchors.centerIn: parent
                        text: "➤"
                        color: "#ffffff"
                        font.pixelSize: 14
                    }

                    MouseArea {
                        id: sendArea
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: inputField.accepted()
                    }
                }
            }
        }

        // 5. Autocomplete Dropdown Popup untuk Slash Commands
        Rectangle {
            id: slashSuggestPopup
            readonly property var currentList: chatWindow.getFilteredSlashCommands()
            visible: inputField.text.startsWith("/") && !inputField.text.includes(" ") && currentList.length > 0 && !chatWindow.showModelPicker && !chatWindow.showSessionPicker
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 58
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 14
            anchors.rightMargin: 14
            height: Math.min(210, currentList.length * 34 + 32)
            radius: 10
            color: Qt.rgba(0.08, 0.11, 0.20, 0.98)
            border.color: Qt.rgba(0.35, 0.55, 0.95, 0.5)
            border.width: 1.5
            clip: true
            z: 15

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 6
                spacing: 2

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 16
                    Text {
                        text: "Perintah Cepat (Tekan Tab / Enter untuk memilih)"
                        color: "#90caf9"
                        font.pixelSize: 10
                        font.bold: true
                        Layout.fillWidth: true
                    }
                }

                ListView {
                    id: suggestListView
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 2
                    model: slashSuggestPopup.currentList

                    delegate: Rectangle {
                        width: suggestListView.width
                        height: 30
                        radius: 6
                        color: {
                            if (index === chatWindow.selectedSlashIndex) return Qt.rgba(0.22, 0.35, 0.65, 0.85);
                            return itemSuggestArea.containsMouse ? Qt.rgba(0.18, 0.24, 0.40, 0.6) : "transparent";
                        }

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 8
                            anchors.rightMargin: 8
                            spacing: 8

                            Text {
                                text: modelData.cmd
                                color: "#80d8ff"
                                font.pixelSize: 11
                                font.bold: true
                            }

                            Text {
                                text: modelData.desc
                                color: "#cfd8dc"
                                font.pixelSize: 10
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                        }

                        MouseArea {
                            id: itemSuggestArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: chatWindow.selectSlashCommand(modelData)
                        }
                    }
                }
            }
        }

        // 6. Popup Overlay Pemilih Model LLM
        Rectangle {
            id: modelPickerOverlay
            visible: chatWindow.showModelPicker
            anchors.fill: parent
            color: Qt.rgba(0.06, 0.08, 0.14, 0.98)
            radius: 16
            border.color: Qt.rgba(0.4, 0.6, 1.0, 0.4)
            border.width: 1.5
            z: 20

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 16
                spacing: 10

                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        text: "Pilih Model LLM"
                        color: "#ffffff"
                        font.bold: true
                        font.pixelSize: 14
                        Layout.fillWidth: true
                    }
                    Rectangle {
                        width: 24
                        height: 24
                        radius: 12
                        color: closePickerArea.containsMouse ? Qt.rgba(1, 1, 1, 0.2) : "transparent"
                        Text {
                            anchors.centerIn: parent
                            text: "✕"
                            color: "#ffffff"
                            font.pixelSize: 12
                        }
                        MouseArea {
                            id: closePickerArea
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: chatWindow.showModelPicker = false
                        }
                    }
                }

                Text {
                    text: "Model aktif: " + ((coreClient && coreClient.modelName) ? coreClient.modelName : "Z")
                    color: "#64b5f6"
                    font.pixelSize: 11
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 1
                    color: Qt.rgba(1, 1, 1, 0.1)
                }

                // List model
                ListView {
                    id: modelListView
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 6

                    // Model list: default pilihan populer + daftar dari router
                    model: {
                        var defaults = [
                            "Z",
                            "gemini/gemini-3.8-flash",
                            "gemini/gemini-3.7-flash",
                            "gemini/gemini-3.6-flash",
                            "gemini/gemini-3.5-flash-lite",
                            "gemini/gemini-4-argon",
                            "nous/qwen/qwen4-max:free",
                            "nous/stepfun/step-3.7-flash:free"
                        ];
                        if (coreClient && coreClient.availableModels && coreClient.availableModels.length > 0) {
                            var set = {};
                            var res = [];
                            for (var i = 0; i < defaults.length; i++) {
                                set[defaults[i]] = true;
                                res.push(defaults[i]);
                            }
                            for (var j = 0; j < coreClient.availableModels.length; j++) {
                                var m = coreClient.availableModels[j];
                                if (!set[m]) {
                                    set[m] = true;
                                    res.push(m);
                                }
                            }
                            return res;
                        }
                        return defaults;
                    }

                    delegate: Rectangle {
                        width: modelListView.width
                        height: 34
                        radius: 6
                        color: {
                            var isCurrent = (coreClient && coreClient.modelName === modelData);
                            if (isCurrent) return Qt.rgba(0.16, 0.38, 0.78, 0.85);
                            return itemArea.containsMouse ? Qt.rgba(0.2, 0.28, 0.42, 0.6) : Qt.rgba(0.12, 0.16, 0.26, 0.6);
                        }
                        border.color: (coreClient && coreClient.modelName === modelData) ? "#42a5f5" : "transparent"
                        border.width: 1

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            spacing: 8

                            Text {
                                text: modelData
                                color: "#ffffff"
                                font.pixelSize: 11
                                font.bold: (coreClient && coreClient.modelName === modelData)
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }

                            Text {
                                visible: (coreClient && coreClient.modelName === modelData)
                                text: "Aktif ✓"
                                color: "#00e676"
                                font.pixelSize: 10
                                font.bold: true
                            }
                        }

                        MouseArea {
                            id: itemArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (coreClient) coreClient.setModel(modelData);
                                chatWindow.showModelPicker = false;
                                messageModel.append({
                                    sender: "system",
                                    text: "🔄 Model aktif berhasil diubah ke: " + modelData,
                                    isError: false
                                });
                            }
                        }
                    }
                }
            }
        }

        // 7. Popup Overlay Pemilih & Pengelola Sesi (Session Picker)
        Rectangle {
            id: sessionPickerOverlay
            visible: chatWindow.showSessionPicker
            anchors.fill: parent
            color: Qt.rgba(0.06, 0.08, 0.14, 0.98)
            radius: 16
            border.color: Qt.rgba(0.2, 0.8, 0.6, 0.4)
            border.width: 1.5
            z: 20

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 16
                spacing: 10

                // Header
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    Text {
                        text: "Riwayat Sesi Percakapan"
                        color: "#ffffff"
                        font.bold: true
                        font.pixelSize: 14
                        Layout.fillWidth: true
                    }

                    // Tombol Tambah Sesi Baru
                    Rectangle {
                        Layout.preferredHeight: 26
                        Layout.preferredWidth: 95
                        radius: 6
                        color: newSessBtnArea.containsMouse ? "#00897b" : Qt.rgba(0.0, 0.6, 0.5, 0.8)

                        RowLayout {
                            anchors.centerIn: parent
                            spacing: 4
                            Text { text: "＋"; color: "#ffffff"; font.pixelSize: 12; font.bold: true }
                            Text { text: "Sesi Baru"; color: "#ffffff"; font.pixelSize: 10; font.bold: true }
                        }

                        MouseArea {
                            id: newSessBtnArea
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (coreClient) coreClient.newSession("");
                                chatWindow.showSessionPicker = false;
                            }
                        }
                    }

                    // Tombol Tutup Overlay
                    Rectangle {
                        width: 24
                        height: 24
                        radius: 12
                        color: closeSessionPickerArea.containsMouse ? Qt.rgba(1, 1, 1, 0.2) : "transparent"
                        Text {
                            anchors.centerIn: parent
                            text: "✕"
                            color: "#ffffff"
                            font.pixelSize: 12
                        }
                        MouseArea {
                            id: closeSessionPickerArea
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: chatWindow.showSessionPicker = false
                        }
                    }
                }

                Text {
                    text: "Sesi aktif: " + ((coreClient && coreClient.activeSessionTitle) ? coreClient.activeSessionTitle : "Percakapan")
                    color: "#80cbc4"
                    font.pixelSize: 11
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 1
                    color: Qt.rgba(1, 1, 1, 0.1)
                }

                // List Sesi
                ListView {
                    id: sessionListView
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 6

                    model: (coreClient && coreClient.availableSessions) ? coreClient.availableSessions : []

                    delegate: Rectangle {
                        width: sessionListView.width
                        height: 52
                        radius: 8
                        color: {
                            var isActive = (coreClient && coreClient.activeSessionId === modelData.id);
                            if (isActive) return Qt.rgba(0.12, 0.35, 0.30, 0.85);
                            return sessItemArea.containsMouse ? Qt.rgba(0.16, 0.22, 0.32, 0.6) : Qt.rgba(0.11, 0.14, 0.22, 0.6);
                        }
                        border.color: (coreClient && coreClient.activeSessionId === modelData.id) ? "#26a69a" : Qt.rgba(1, 1, 1, 0.08)
                        border.width: 1

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            spacing: 8

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2

                                Text {
                                    text: modelData.title || "Sesi Tanpa Judul"
                                    color: "#ffffff"
                                    font.pixelSize: 12
                                    font.bold: true
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }

                                RowLayout {
                                    spacing: 8
                                    Text {
                                        text: (modelData.message_count || 0) + " pesan"
                                        color: "#b0bec5"
                                        font.pixelSize: 9
                                    }
                                    Text {
                                        text: "• " + modelData.model
                                        color: "#78909c"
                                        font.pixelSize: 9
                                    }
                                    Text {
                                        text: "• " + modelData.id
                                        color: "#546e7a"
                                        font.pixelSize: 8
                                        font.family: "monospace"
                                    }
                                }
                            }

                            // Badge Aktif jika sedang aktif
                            Text {
                                visible: (coreClient && coreClient.activeSessionId === modelData.id)
                                text: "Aktif ✓"
                                color: "#00e676"
                                font.pixelSize: 10
                                font.bold: true
                            }

                            // Tombol Lanjutkan jika bukan sesi aktif
                            Rectangle {
                                visible: (!coreClient || coreClient.activeSessionId !== modelData.id)
                                Layout.preferredHeight: 24
                                Layout.preferredWidth: 70
                                radius: 4
                                color: resumeBtnArea.containsMouse ? "#26a69a" : Qt.rgba(0.15, 0.5, 0.45, 0.8)

                                Text {
                                    anchors.centerIn: parent
                                    text: "Lanjut ↵"
                                    color: "#ffffff"
                                    font.pixelSize: 10
                                    font.bold: true
                                }

                                MouseArea {
                                    id: resumeBtnArea
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        if (coreClient) coreClient.resumeSession(modelData.id);
                                        chatWindow.showSessionPicker = false;
                                    }
                                }
                            }

                            // Tombol Hapus (sampah)
                            Rectangle {
                                Layout.preferredHeight: 24
                                Layout.preferredWidth: 24
                                radius: 4
                                color: delSessArea.containsMouse ? "#c62828" : "transparent"

                                Text {
                                    anchors.centerIn: parent
                                    text: "🗑"
                                    font.pixelSize: 10
                                }

                                MouseArea {
                                    id: delSessArea
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        if (coreClient) coreClient.deleteSession(modelData.id);
                                    }
                                }
                            }
                        }

                        MouseArea {
                            id: sessItemArea
                            anchors.fill: parent
                            z: -1
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (coreClient && coreClient.activeSessionId !== modelData.id) {
                                    coreClient.resumeSession(modelData.id);
                                    chatWindow.showSessionPicker = false;
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // Timer hitung mundur untuk Notice Card (jeda grace_s dan batas undo_s)
    Timer {
        id: cardCountdownTimer
        interval: 1000
        repeat: true
        running: true
        onTriggered: {
            for (var i = 0; i < messageModel.count; i++) {
                var item = messageModel.get(i);
                if (item.sender === "notice_card") {
                    if (item.status === "waiting_grace" && item.remainingGrace > 0) {
                        var nextGrace = item.remainingGrace - 1;
                        messageModel.setProperty(i, "remainingGrace", nextGrace);
                        if (nextGrace <= 0) {
                            messageModel.setProperty(i, "status", "running");
                            messageModel.setProperty(i, "statusSummary", "Mengeksekusi aksi...");
                        }
                    } else if (item.status === "ok" && item.remainingUndo > 0) {
                        messageModel.setProperty(i, "remainingUndo", item.remainingUndo - 1);
                    }
                }
            }
        }
    }

    // Koneksi handler sinyal CoreClient
    Connections {
        target: coreClient

        function onTokenReceived(runId, tokenText) {
            if (messageModel.count > 0) {
                var lastIdx = messageModel.count - 1;
                var current = messageModel.get(lastIdx);
                if (current.sender === "assistant") {
                    messageModel.setProperty(lastIdx, "text", current.text + tokenText);
                    chatList.positionViewAtEnd();
                    return;
                }
            }
            messageModel.append({
                sender: "assistant",
                text: tokenText,
                callId: "",
                tool: "",
                summary: "",
                resume: "",
                graceSeconds: 0,
                undoSeconds: 0,
                remainingGrace: 0,
                remainingUndo: 0,
                status: "",
                statusSummary: "",
                risk: "",
                expiresAt: 0,
                isError: false
            });
            chatList.positionViewAtEnd();
        }

        function onToolNoticeReceived(noticeMsg) {
            messageModel.append({
                sender: "notice_card",
                text: "",
                callId: noticeMsg.call_id || "",
                tool: noticeMsg.tool || "",
                summary: noticeMsg.summary || "",
                resume: noticeMsg.resume || "",
                graceSeconds: noticeMsg.grace_s || 0,
                undoSeconds: noticeMsg.undo_s || 0,
                remainingGrace: noticeMsg.grace_s || 0,
                remainingUndo: 0,
                status: (noticeMsg.grace_s > 0 ? "waiting_grace" : "running"),
                statusSummary: (noticeMsg.grace_s > 0 ? "Menunggu konfirmasi jeda..." : "Mengeksekusi aksi..."),
                risk: "notify",
                expiresAt: 0,
                isError: false
            });
            chatList.positionViewAtEnd();
        }

        function onToolRequestReceived(reqMsg) {
            messageModel.append({
                sender: "confirm_card",
                text: "",
                callId: reqMsg.call_id || "",
                tool: reqMsg.tool || "",
                summary: reqMsg.summary || "",
                resume: "",
                graceSeconds: 0,
                undoSeconds: 0,
                remainingGrace: 0,
                remainingUndo: 0,
                status: "pending",
                statusSummary: "Menunggu persetujuan pengguna",
                risk: reqMsg.risk || "confirm",
                expiresAt: reqMsg.expires_at || 0,
                isError: false
            });
            chatList.positionViewAtEnd();
        }

        function onToolStatusReceived(statusMsg) {
            var callId = statusMsg.call_id;
            var st = statusMsg.status;
            var sum = statusMsg.summary || "";
            for (var i = messageModel.count - 1; i >= 0; i--) {
                var item = messageModel.get(i);
                if ((item.sender === "notice_card" || item.sender === "confirm_card") && item.callId === callId) {
                    messageModel.setProperty(i, "status", st);
                    if (sum) {
                        messageModel.setProperty(i, "statusSummary", sum);
                    }
                    if (st === "ok" && item.sender === "notice_card" && item.undoSeconds > 0) {
                        messageModel.setProperty(i, "remainingUndo", item.undoSeconds);
                    }
                    break;
                }
            }
        }

        function onErrorReceived(runId, code, message) {
            if (messageModel.count > 0) {
                var lastIdx = messageModel.count - 1;
                var current = messageModel.get(lastIdx);
                if (current.sender === "assistant" && current.text === "") {
                    messageModel.setProperty(lastIdx, "text", "❌ Error [" + code + "]: " + message);
                    messageModel.setProperty(lastIdx, "isError", true);
                    return;
                }
            }
            messageModel.append({
                sender: "error",
                text: "❌ Error [" + code + "]: " + message,
                callId: "",
                tool: "",
                summary: "",
                resume: "",
                graceSeconds: 0,
                undoSeconds: 0,
                remainingGrace: 0,
                remainingUndo: 0,
                status: "",
                statusSummary: "",
                risk: "",
                expiresAt: 0,
                isError: true
            });
            chatList.positionViewAtEnd();
        }

        function onSessionCleared() {
            console.log("[ChatPanel] Sesi Core dibersihkan.");
        }

        function onSessionCompacted(info) {
            var txt;
            if (info && info.compacted) {
                txt = "✅ Riwayat dirangkum: " + info.compacted_messages + " pesan lama menjadi ringkasan (" +
                      info.summary_characters + " karakter). Pesan asli tetap tersimpan.";
            } else {
                txt = "ℹ️ Belum perlu compact: riwayat masih pendek (" + (info ? info.pending_messages : 0) + " pesan).";
            }
            messageModel.append({
                sender: "system",
                text: txt,
                callId: "", tool: "", summary: "", resume: "", graceSeconds: 0, undoSeconds: 0,
                remainingGrace: 0, remainingUndo: 0, status: "", statusSummary: "", risk: "", expiresAt: 0, isError: false
            });
            chatList.positionViewAtEnd();
        }

        function onModelChanged(newModel) {
            console.log("[ChatPanel] Model Core diganti ke:", newModel);
        }

        function onSessionResumed(sessionId, title, model, messages) {
            console.log("[ChatPanel] Memuat ulang pesan dari sesi:", sessionId, title, messages.length);
            messageModel.clear();
            if (messages && messages.length > 0) {
                for (var i = 0; i < messages.length; i++) {
                    messageModel.append(messages[i]);
                }
                messageModel.append({
                    sender: "system",
                    text: "✨ Sesi dilanjutkan: \"" + title + "\" (" + messages.length + " pesan dimuat).\nModel aktif: " + model + "\nID: " + sessionId,
                    callId: "",
                    tool: "",
                    summary: "",
                    resume: "",
                    graceSeconds: 0,
                    undoSeconds: 0,
                    remainingGrace: 0,
                    remainingUndo: 0,
                    status: "",
                    statusSummary: "",
                    risk: "",
                    expiresAt: 0,
                    isError: false
                });
            } else {
                messageModel.append({
                    sender: "assistant",
                    text: "Halo! Sesi \"" + title + "\" siap. Ada yang bisa kubantu?",
                    callId: "",
                    tool: "",
                    summary: "",
                    resume: "",
                    graceSeconds: 0,
                    undoSeconds: 0,
                    remainingGrace: 0,
                    remainingUndo: 0,
                    status: "",
                    statusSummary: "",
                    risk: "",
                    expiresAt: 0,
                    isError: false
                });
            }
            chatList.positionViewAtEnd();
        }

        function onSessionCreated(sessionId, title, model) {
            console.log("[ChatPanel] Sesi baru dibuat:", sessionId, title);
            messageModel.clear();
            messageModel.append({
                sender: "assistant",
                text: "✨ Sesi baru \"" + title + "\" dimulai. Silakan ajukan pertanyaan atau berikan perintah.",
                callId: "",
                tool: "",
                summary: "",
                resume: "",
                graceSeconds: 0,
                undoSeconds: 0,
                remainingGrace: 0,
                remainingUndo: 0,
                status: "",
                statusSummary: "",
                risk: "",
                expiresAt: 0,
                isError: false
            });
            chatList.positionViewAtEnd();
        }

        function onSessionsListReceived(sessions, activeId) {
            console.log("[ChatPanel] Daftar sesi diperbarui:", sessions.length);
        }

        function onSessionDeleted(sessionId) {
            messageModel.append({
                sender: "system",
                text: "🗑️ Sesi " + sessionId + " telah dihapus.",
                callId: "",
                tool: "",
                summary: "",
                resume: "",
                graceSeconds: 0,
                undoSeconds: 0,
                remainingGrace: 0,
                remainingUndo: 0,
                status: "",
                statusSummary: "",
                risk: "",
                expiresAt: 0,
                isError: false
            });
            chatList.positionViewAtEnd();
        }

        function onSessionInfoReceived(info) {
            messageModel.append({
                sender: "system",
                text: "📊 Info Sesi Aktif:\n" +
                      "• Judul: \"" + (info.session_title || "Percakapan") + "\"\n" +
                      "• ID: " + (info.session_id || "default") + "\n" +
                      "• Model: " + (info.active_model || "Z") + "\n" +
                      "• Pesan User: " + (info.user_messages || 0) + " | Asisten: " + (info.assistant_messages || 0) + "\n" +
                      "• Total Riwayat: " + (info.total_messages || 0) + " pesan (" + (info.total_characters || 0) + " karakter)\n" +
                      "• Ringkasan Kompaksi: " + (info.has_summary ? "aktif (" + (info.summary_characters || 0) + " karakter)" : "belum ada") + "\n\n" +
                      "Ketik '/sessions' atau '/resume' untuk berganti ke sesi lain.",
                callId: "",
                tool: "",
                summary: "",
                resume: "",
                graceSeconds: 0,
                undoSeconds: 0,
                remainingGrace: 0,
                remainingUndo: 0,
                status: "",
                statusSummary: "",
                risk: "",
                expiresAt: 0,
                isError: false
            });
            chatList.positionViewAtEnd();
        }
    }
}
