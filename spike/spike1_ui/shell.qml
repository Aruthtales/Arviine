import QtQuick
import Quickshell
import Quickshell.Wayland

ShellRoot {
    PanelWindow {
        id: panel
        
        WlrLayershell.layer: WlrLayer.Top
        WlrLayershell.namespace: "arviine-spike1"
        exclusionMode: ExclusionMode.Ignore
        
        color: "transparent"
        
        // Bentangkan ke seluruh layar agar jendela tidak pernah perlu digeser posisinya
        anchors {
            top: true
            bottom: true
            left: true
            right: true
        }
        
        // SANGAT PENTING:
        // Mask ini membuat seluruh layar 100% tembus klik (click-through) ke window lain di bawahnya,
        // HANYA area orb ini yang menangkap interaksi mouse.
        mask: Region {
            item: orb
        }
        
        Rectangle {
            id: orb
            // Posisi awal di layar
            x: 150
            y: 150
            width: 120
            height: 120
            radius: width / 2
            color: dragArea.pressed ? Qt.rgba(0.15, 0.25, 0.45, 0.95) : Qt.rgba(0.1, 0.12, 0.22, 0.88)
            border.color: dragArea.pressed ? "#82b1ff" : "#5b8cff"
            border.width: 2.5
            
            // Animasi transisi warna saat di-klik/drag
            Behavior on color { ColorAnimation { duration: 150 } }
            Behavior on border.color { ColorAnimation { duration: 150 } }
            
            Column {
                anchors.centerIn: parent
                spacing: 4
                
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "Arviine"
                    color: "#ffffff"
                    font.bold: true
                    font.pixelSize: 14
                }
                
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: dragArea.pressed ? "Dragging..." : "Spike 1 (Fixed)"
                    color: dragArea.pressed ? "#a0c4ff" : "#bbbbbb"
                    font.pixelSize: 11
                }
            }
            
            MouseArea {
                id: dragArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                
                // Gunakan drag native QML yang stabil dan dibatasi batas layar (clamped)
                drag.target: orb
                drag.axis: Drag.XAndYAxis
                drag.minimumX: 0
                drag.minimumY: 0
                drag.maximumX: panel.width > 0 ? panel.width - orb.width : 1920
                drag.maximumY: panel.height > 0 ? panel.height - orb.height : 1080
            }
        }
    }
}
