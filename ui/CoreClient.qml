import QtQuick
import Quickshell
import Quickshell.Io

Item {
    id: client

    property bool isConnected: false
    property string state: "idle"
    property string modelName: ""
    property string coreVersion: ""
    property bool isBusy: false
    property string activeRunId: ""
    property var availableModels: []
    property string activeSessionId: ""
    property string activeSessionTitle: ""
    property var availableSessions: []

    signal tokenReceived(string runId, string text)
    signal runStarted(string runId)
    signal runCompleted(string runId)
    signal errorReceived(string runId, string code, string message)
    signal sessionCleared()
    signal sessionCompacted(var info)
    signal modelChanged(string model)
    signal modelsListReceived(var models)
    signal sessionInfoReceived(var info)
    signal toolNoticeReceived(var notice)
    signal toolRequestReceived(var request)
    signal toolStatusReceived(var status)
    signal sessionsListReceived(var sessions, string activeId)
    signal sessionResumed(string sessionId, string title, string model, var messages)
    signal sessionCreated(string sessionId, string title, string model)
    signal sessionDeleted(string sessionId)

    readonly property string socketPath: {
        var runtime = Quickshell.env("XDG_RUNTIME_DIR");
        if (!runtime || runtime === "") {
            runtime = "/run/user/1000";
        }
        return runtime + "/arviine/core.sock";
    }

    Socket {
        id: sock
        path: client.socketPath
        connected: true

        onConnectedChanged: {
            if (connected) {
                console.log("[CoreClient] Socket terhubung ke", path);
                reconnectTimer.stop();
                handshakeTimer.restart();
            } else {
                console.log("[CoreClient] Socket terputus dari Core.");
                client.isConnected = false;
                client.isBusy = false;
                client.state = "error";
                reconnectTimer.start();
            }
        }

        parser: SplitParser {
            splitMarker: "\n"
            onRead: rawData => {
                var line = rawData.trim();
                if (!line) return;

                try {
                    var msg = JSON.parse(line);
                    client.handleMessage(msg);
                } catch (e) {
                    console.error("[CoreClient] Gagal parse JSON:", e, line);
                }
            }
        }
    }

    Component.onCompleted: {
        handshakeTimer.start();
    }

    // Timer handshake singkat setelah koneksi terbuka
    Timer {
        id: handshakeTimer
        interval: 100
        repeat: false
        onTriggered: {
            console.log("[CoreClient] Mengirim handshake hello ke Core...");
            client.send({
                "type": "hello",
                "v": 1,
                "client": "quickshell"
            });
        }
    }

    // Timer auto-reconnect jika Core mati/restart
    Timer {
        id: reconnectTimer
        interval: 2000
        repeat: true
        running: false
        onTriggered: {
            if (!sock.connected) {
                console.log("[CoreClient] Mencoba menghubungkan kembali ke Core...");
                sock.connected = false;
                sock.connected = true;
            }
        }
    }

    function send(data) {
        if (!sock.connected) {
            console.warn("[CoreClient] Tidak bisa mengirim pesan, socket belum terhubung.");
            return false;
        }
        try {
            var raw = JSON.stringify(data) + "\n";
            sock.write(raw);
            sock.flush();
            return true;
        } catch (e) {
            console.error("[CoreClient] Gagal menulis ke socket:", e);
            return false;
        }
    }

    function sendChat(text) {
        var cleanText = text.trim();
        if (!cleanText) return;

        return client.send({
            "type": "chat",
            "session_id": "session_default",
            "text": cleanText,
            "origin": "local"
        });
    }

    function sendCancel() {
        return client.send({
            "type": "cancel",
            "run_id": client.activeRunId
        });
    }

    function sendPing() {
        return client.send({
            "type": "ping"
        });
    }

    function clearSession() {
        return client.send({
            "type": "clear_session"
        });
    }

    function compactSession() {
        return client.send({
            "type": "compact_session"
        });
    }

    function setModel(newModel) {
        var cleanModel = newModel.trim();
        if (!cleanModel) return false;
        return client.send({
            "type": "set_model",
            "model": cleanModel
        });
    }

    function requestModels() {
        return client.send({
            "type": "get_models"
        });
    }

    function requestSessionInfo() {
        return client.send({
            "type": "get_session_info"
        });
    }

    function sendApproval(callId, decision) {
        return client.send({
            "type": "approval",
            "call_id": callId,
            "decision": decision
        });
    }

    function sendVeto(callId) {
        return client.send({
            "type": "veto",
            "call_id": callId
        });
    }

    function requestSessionsList(limit) {
        return client.send({
            "type": "list_sessions",
            "limit": limit || 30
        });
    }

    function requestCurrentSession() {
        return client.send({
            "type": "get_current_session"
        });
    }

    function resumeSession(sessionId) {
        var cleanId = sessionId.trim();
        if (!cleanId) return false;
        return client.send({
            "type": "resume_session",
            "session_id": cleanId
        });
    }

    function newSession(title) {
        return client.send({
            "type": "new_session",
            "title": title || ""
        });
    }

    function deleteSession(sessionId) {
        var cleanId = sessionId.trim();
        if (!cleanId) return false;
        return client.send({
            "type": "delete_session",
            "session_id": cleanId
        });
    }

    function handleMessage(msg) {
        var msgType = msg.type;

        if (msgType === "hello_ok") {
            client.isConnected = true;
            client.coreVersion = msg.core_version || "0.1.0";
            client.modelName = msg.model || "";
            console.log("[CoreClient] Handshake sukses. Core v" + client.coreVersion + ", model: " + client.modelName);
            // Minta daftar model & sesi aktif dari Core
            client.requestModels();
            client.requestCurrentSession();
            client.requestSessionsList();
        } else if (msgType === "state") {
            client.state = msg.state;
            console.log("[CoreClient] State karakter berubah:", msg.state);
        } else if (msgType === "run_started") {
            client.isBusy = true;
            client.activeRunId = msg.run_id;
            client.runStarted(msg.run_id);
        } else if (msgType === "token") {
            client.tokenReceived(msg.run_id, msg.text);
        } else if (msgType === "final") {
            client.isBusy = false;
            client.activeRunId = "";
            client.runCompleted(msg.run_id);
        } else if (msgType === "error") {
            client.isBusy = false;
            client.errorReceived(msg.run_id || "", msg.code || "internal", msg.message || "Error tidak diketahui");
        } else if (msgType === "session_cleared") {
            console.log("[CoreClient] Sesi percakapan telah dibersihkan.");
            client.sessionCleared();
        } else if (msgType === "session_compacted") {
            console.log("[CoreClient] Hasil compact sesi:", JSON.stringify(msg));
            client.sessionCompacted(msg);
        } else if (msgType === "model_changed") {
            client.modelName = msg.model || "";
            console.log("[CoreClient] Model aktif diubah ke:", client.modelName);
            client.modelChanged(client.modelName);
        } else if (msgType === "models_list") {
            client.availableModels = msg.models || [];
            console.log("[CoreClient] Daftar model diterima:", client.availableModels.length, "model.");
            client.modelsListReceived(client.availableModels);
        } else if (msgType === "session_info") {
            client.sessionInfoReceived(msg);
        } else if (msgType === "tool_notice") {
            client.toolNoticeReceived(msg);
        } else if (msgType === "tool_request") {
            client.toolRequestReceived(msg);
        } else if (msgType === "tool_status") {
            client.toolStatusReceived(msg);
        } else if (msgType === "sessions_list") {
            client.availableSessions = msg.sessions || [];
            client.activeSessionId = msg.active_session_id || client.activeSessionId;
            console.log("[CoreClient] Daftar sesi diterima:", client.availableSessions.length, "sesi. Aktif:", client.activeSessionId);
            client.sessionsListReceived(client.availableSessions, client.activeSessionId);
        } else if (msgType === "session_resumed") {
            client.activeSessionId = msg.session_id || "";
            client.activeSessionTitle = msg.title || "";
            if (msg.model) client.modelName = msg.model;
            console.log("[CoreClient] Sesi dilanjutkan:", client.activeSessionId, client.activeSessionTitle);
            client.sessionResumed(msg.session_id, msg.title, msg.model || client.modelName, msg.messages || []);
        } else if (msgType === "session_created") {
            client.activeSessionId = msg.session_id || "";
            client.activeSessionTitle = msg.title || "";
            if (msg.model) client.modelName = msg.model;
            console.log("[CoreClient] Sesi baru dibuat:", client.activeSessionId, client.activeSessionTitle);
            client.sessionCreated(msg.session_id, msg.title, msg.model || client.modelName);
        } else if (msgType === "session_deleted") {
            console.log("[CoreClient] Sesi dihapus:", msg.session_id);
            client.sessionDeleted(msg.session_id);
            client.requestSessionsList();
        }
    }
}
