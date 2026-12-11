import QtQuick
import Quickshell
import Quickshell.Wayland
import Quickshell.Io

ShellRoot {
    id: root

    // FileView untuk persistensi posisi karakter ke ~/.config/arviine/ui-state.json
    FileView {
        id: stateView
        path: Quickshell.env("HOME") + "/.config/arviine/ui-state.json"
        watchChanges: true
        onAdapterUpdated: writeAdapter()
        
        JsonAdapter {
            id: stateAdapter
            property int x: 1380
            property int y: 660
            property string output: "eDP-1"
        }
    }

    // Client koneksi ke Python Daemon Agent Core lewat Unix Socket
    CoreClient {
        id: coreClient

        onStateChanged: {
            character.stateName = coreClient.state;
        }
    }

    // 1. Window Karakter Floating (System Orb)
    PanelWindow {
        id: characterWindow
        
        // Sesuai D6 & 5.1: Layer default Top, namespace resmi arviine-character
        WlrLayershell.layer: WlrLayer.Top
        WlrLayershell.namespace: "arviine-character"
        exclusionMode: ExclusionMode.Ignore
        
        // Karakter tidak pernah mengambil fokus keyboard
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        color: "transparent"
        
        // Full screen canvas dengan mask click-through
        anchors {
            top: true
            bottom: true
            left: true
            right: true
        }
        
        // HANYA area orb yang menangkap mouse, sisanya 100% tembus klik
        mask: Region {
            item: character
        }

        Character {
            id: character
            orbX: stateAdapter.x > 0 ? stateAdapter.x : 1380
            orbY: stateAdapter.y > 0 ? stateAdapter.y : 660
            stateName: coreClient.state
            
            // Klik membuka / menutup panel chat
            onClicked: {
                chatPanel.visible = !chatPanel.visible
            }
            
            // Simpan posisi baru ke ui-state.json saat selesai di-drag
            onPositionChanged: (newX, newY) => {
                stateAdapter.x = newX
                stateAdapter.y = newY
                stateView.writeAdapter()
                console.log("[Arviine UI] Posisi tersimpan:", newX, newY)
            }
        }
    }

    // 2. Window Panel Chat Terpisah
    ChatPanel {
        id: chatPanel
        targetOrbX: character.x
        targetOrbY: character.y
        targetOrbSize: character.width
        coreClient: coreClient
        
        // Ganti state animasi karakter dari tombol demo jika diinginkan
        onStateSelected: newState => {
            character.stateName = newState
        }
    }

    // 3. IPC Handler untuk Shortcut Global (misal Mod+X di Niri)
    IpcHandler {
        target: "arviine"

        // Dipanggil via: qs ipc call arviine toggle
        function toggle(): void {
            chatPanel.visible = !chatPanel.visible
        }

        // Sembunyikan/munculkan seluruh orb: qs ipc call arviine toggleOrb
        function toggleOrb(): void {
            characterWindow.visible = !characterWindow.visible
        }

        function openChat(): void {
            chatPanel.visible = true
        }

        function closeChat(): void {
            chatPanel.visible = false
        }
    }
}
