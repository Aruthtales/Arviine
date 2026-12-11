import QtQuick
import Quickshell
import Quickshell.Io

ShellRoot {
    Socket {
        id: sock
        path: "/run/user/1000/arviine/spike2.sock"
        connected: true

        Component.onCompleted: {
            console.log("[Quickshell] Mengirim pesan ping...");
            sock.write(JSON.stringify({
                "type": "ping",
                "client": "quickshell-spike2",
                "message": "Halo dari Quickshell!"
            }) + "\n");
            sock.flush();
        }

        parser: SplitParser {
            splitMarker: "\n"
            onRead: data => {
                if (!data || data.trim() === "") return;
                console.log("[Quickshell] Menerima balasan dari Core:", data);
                try {
                    var obj = JSON.parse(data);
                    console.log("[Quickshell] Status respons:", obj.type, obj.status);
                } catch (e) {
                    console.error("[Quickshell] Gagal parse JSON:", e);
                }
                Qt.quit();
            }
        }
    }
}
