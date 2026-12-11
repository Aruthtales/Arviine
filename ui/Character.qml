import QtQuick
import Quickshell
import Quickshell.Wayland

Item {
    id: root
    
    // Properti posisi publik
    property int orbX: 1380
    property int orbY: 400
    property int orbSize: 96 // Ukuran compact yang pas di layar
    
    // State animasi saat ini (7 state resmi):
    // "idle" | "listening" | "thinking" | "working" | "speaking" | "success" | "error"
    property string stateName: "idle"
    
    signal clicked()
    signal positionChanged(int newX, int newY)
    
    width: orbSize
    height: orbSize
    x: orbX
    y: orbY

    // Pemetaan warna glow dan sprite resmi per state
    readonly property var stateConfigs: ({
        "idle":      { glowColor: "#ffd54f", sprite: "assets/orb_idle.png",     swayMs: 3200 },
        "listening": { glowColor: "#81d4fa", sprite: "assets/orb_idle.png",     swayMs: 2600 },
        "thinking":  { glowColor: "#448aff", sprite: "assets/orb_thinking.png", swayMs: 2000 },
        "working":   { glowColor: "#18ffff", sprite: "assets/orb_thinking.png", swayMs: 1800 },
        "approval":  { glowColor: "#ff9100", sprite: "assets/orb_thinking.png", swayMs: 1500 },
        "speaking":  { glowColor: "#d1c4e9", sprite: "assets/orb_speaking.png", swayMs: 2200 },
        "success":   { glowColor: "#ffd700", sprite: "assets/orb_idle.png",     swayMs: 2800 },
        "error":     { glowColor: "#ff5252", sprite: "assets/orb_error.png",    swayMs: 0 }
    })
    
    readonly property var currentCfg: stateConfigs[stateName] || stateConfigs["idle"]

    // Wadah visual dengan rotasi ambient lembut
    Item {
        id: visualContainer
        anchors.fill: parent
        transformOrigin: Item.Center
        layer.enabled: true
        layer.smooth: true
        
        // Ambient sway lembut (±2.0 derajat)
        SequentialAnimation on rotation {
            running: currentCfg.swayMs > 0
            loops: Animation.Infinite
            NumberAnimation { to: 2.0; duration: currentCfg.swayMs; easing.type: Easing.InOutSine }
            NumberAnimation { to: -2.0; duration: currentCfg.swayMs; easing.type: Easing.InOutSine }
        }

        // 1. Soft Ambient Glow (Cahaya lembut melingkar di belakang sprite, tanpa garis vektor kaku)
        Rectangle {
            id: softGlow
            anchors.centerIn: parent
            width: root.orbSize * 0.94
            height: root.orbSize * 0.94
            radius: width / 2
            color: currentCfg.glowColor
            opacity: root.stateName === "error" ? 0.35 : (root.stateName === "thinking" || root.stateName === "speaking" ? 0.45 : 0.25)
            z: -1
            
            Behavior on color { ColorAnimation { duration: 350 } }
            Behavior on opacity { NumberAnimation { duration: 350 } }
        }

        // 2. Sprite Liontin Jam Resmi (Asli dari referensi v2.2, bersih & presisi)
        Image {
            id: mainOrbSprite
            anchors.centerIn: parent
            width: root.orbSize
            height: root.orbSize
            source: currentCfg.sprite
            fillMode: Image.PreserveAspectFit
            smooth: true
            mipmap: true
            
            // Animasi napas lembut (breathing flutter)
            scale: 1.0
            SequentialAnimation on scale {
                running: root.stateName !== "error"
                loops: Animation.Infinite
                NumberAnimation { to: 1.025; duration: root.stateName === "thinking" ? 600 : 1600; easing.type: Easing.InOutSine }
                NumberAnimation { to: 1.0; duration: root.stateName === "thinking" ? 600 : 1600; easing.type: Easing.InOutSine }
            }
        }

        // 3. Tanda Warning Halus saat State "error"
        Rectangle {
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.topMargin: 4
            anchors.rightMargin: 4
            width: 18
            height: 18
            radius: 9
            color: "#ff1744"
            visible: root.stateName === "error"
            
            Text {
                anchors.centerIn: parent
                text: "!"
                color: "#ffffff"
                font.bold: true
                font.pixelSize: 11
            }
        }
    }

    // Handler Drag vs Klik (Threshold 6px)
    MouseArea {
        id: interactionArea
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: pressed ? Qt.ClosedHandCursor : Qt.PointingHandCursor
        
        property point startPos: "0,0"
        property bool isDragging: false
        
        onPressed: mouse => {
            startPos = Qt.point(mouse.x, mouse.y)
            isDragging = false
        }
        
        onPositionChanged: mouse => {
            if (pressed) {
                var dx = mouse.x - startPos.x
                var dy = mouse.y - startPos.y
                var distSq = dx * dx + dy * dy
                
                if (!isDragging && distSq >= 36) { // 6 * 6 = 36
                    isDragging = true
                }
                
                if (isDragging) {
                    var newX = Math.max(0, Math.min(Screen.width - root.width, root.x + dx))
                    var newY = Math.max(0, Math.min(Screen.height - root.height, root.y + dy))
                    root.x = newX
                    root.y = newY
                }
            }
        }
        
        onReleased: mouse => {
            if (isDragging) {
                root.orbX = root.x
                root.orbY = root.y
                root.positionChanged(root.x, root.y)
                isDragging = false
            } else {
                root.clicked()
            }
        }
    }
}
