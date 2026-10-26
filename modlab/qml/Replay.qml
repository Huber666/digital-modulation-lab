import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick3D
import Modlab 1.0

Rectangle {
    id: root
    width: 1500; height: 960
    color: "#edf2f6"
    property real yaw: -32
    property real pitch: -24
    property real distance: 650
    property int cameraMode: 0
    property bool compact: height < 840
    property bool showBefore: true
    property bool showAfter: true
    property bool focus3D: false
    function resetCamera() { cameraMode = 0; yaw = -32; pitch = -24; distance = 650 }
    focus: true
    Keys.onSpacePressed: replay.toggle()
    Keys.onLeftPressed: replay.step(-1)
    Keys.onRightPressed: replay.step(1)
    component Action: Button {
        id: action
        font.family: "Microsoft YaHei UI"; font.pixelSize: 13
        padding: 10
        contentItem: Text {
            text: action.text; font: action.font
            color: !action.enabled ? "#9ba9b4" : action.highlighted ? "white" : "#28475c"
            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: 7
            color: action.highlighted ? (action.down ? "#076873" : "#087f8c") : (action.hovered ? "#e0f0f1" : "white")
            border.color: action.highlighted ? "#087f8c" : "#d4e0e8"
        }
    }
    component Choice: ComboBox {
        id: choice
        implicitHeight: 36
        font.family: "Microsoft YaHei UI"; font.pixelSize: 12
        palette.button: "white"; palette.buttonText: "#28475c"
        palette.base: "white"; palette.text: "#28475c"
        palette.highlight: "#087f8c"; palette.highlightedText: "white"
        background: Rectangle { radius: 7; color: "white"; border.color: "#d4e0e8" }
        contentItem: Text { text: choice.displayText; color: "#28475c"; font: choice.font; verticalAlignment: Text.AlignVCenter; leftPadding: 12; rightPadding: 28; elide: Text.ElideRight }
        indicator: Text { x: choice.width-24; y: choice.height/2-height/2; text: "⌄"; font.pixelSize: 20; color: "#527589" }
        delegate: ItemDelegate {
            required property int index
            required property var modelData
            width: choice.width; height: 38
            highlighted: choice.highlightedIndex === index
            contentItem: Text { text: modelData; color: highlighted ? "white" : "#28475c"; font: choice.font; verticalAlignment: Text.AlignVCenter; leftPadding: 8 }
            background: Rectangle { color: parent.highlighted ? "#087f8c" : "white"; radius: 4 }
        }
        popup: Popup {
            y: choice.height+4; width: choice.width; padding: 4
            implicitHeight: contentItem.implicitHeight+8
            contentItem: ListView { clip: true; implicitHeight: contentHeight; model: choice.popup.visible ? choice.delegateModel : null; currentIndex: choice.highlightedIndex }
            background: Rectangle { color: "white"; border.color: "#c8d9e3"; radius: 7 }
        }
    }
    component Scene: Rectangle {
        id: scene
        required property bool corrected
        color: "#102b40"; radius: 12
        clip: true
        View3D {
            id: view3d
            anchors { fill: parent; topMargin: 52; bottomMargin: 30 }
            environment: SceneEnvironment {
                backgroundMode: SceneEnvironment.Color
                clearColor: "#102b40"
                antialiasingMode: SceneEnvironment.MSAA
                antialiasingQuality: SceneEnvironment.High
            }
            Node {
                eulerRotation: Qt.vector3d(root.pitch, root.yaw, 0)
                PerspectiveCamera { id: camera; z: root.distance; fieldOfView: 45; clipNear: 1; clipFar: 2500 }
                OrthographicCamera { id: flatCamera; z: root.distance; horizontalMagnification: view3d.height/370*650/root.distance; verticalMagnification: horizontalMagnification; clipNear: 1; clipFar: 2500 }
            }
            camera: root.cameraMode === 0 ? camera : flatCamera
            Model {
                geometry: gridTrace
                materials: PrincipledMaterial { baseColor: "#426174"; lighting: PrincipledMaterial.NoLighting }
            }
            Model {
                visible: scene.corrected ? root.showAfter : root.showBefore
                geometry: scene.corrected ? afterTrace : beforeTrace
                materials: PrincipledMaterial { baseColor: scene.corrected ? "#346b72" : "#786756"; lighting: PrincipledMaterial.NoLighting }
            }
            Model {
                geometry: scene.corrected ? afterTrail : beforeTrail
                materials: PrincipledMaterial {
                    baseColor: scene.corrected ? "#63f5df" : "#ffc982"
                    lighting: PrincipledMaterial.NoLighting
                    vertexColorsEnabled: true
                    cullMode: Material.NoCulling
                }
            }
            Model {
                source: "#Sphere"
                position: scene.corrected ? replay.afterCursor : replay.beforeCursor
                scale: Qt.vector3d(0.105, 0.105, 0.105)
                materials: PrincipledMaterial { baseColor: scene.corrected ? "#89ffec" : "#ffdc9f"; lighting: PrincipledMaterial.NoLighting }
            }
            Model {
                visible: scene.corrected ? root.showAfter : root.showBefore
                source: "#Sphere"
                position: scene.corrected ? replay.afterMarker : replay.beforeMarker
                scale: Qt.vector3d(0.12, 0.12, 0.12)
                materials: PrincipledMaterial { baseColor: "#ffffff"; lighting: PrincipledMaterial.NoLighting }
            }
        }
        Repeater {
            model: [ { name: "I", pos: Qt.vector3d(150,-150,-160) }, { name: "Q", pos: Qt.vector3d(-150,150,-160) }, { name: "t/T", pos: Qt.vector3d(-150,-150,160) } ]
            Text {
                required property var modelData
                property vector3d projected: {
                    const transform = view3d.camera.sceneTransform
                    const size = view3d.width + view3d.height
                    return view3d.mapFrom3DScene(modelData.pos)
                }
                x: Math.max(10, Math.min(scene.width-width-10, projected.x+view3d.x+4))
                y: Math.max(66, Math.min(scene.height-height-30, projected.y+view3d.y-8))
                text: modelData.name; color: "#bcdde6"; font.pixelSize: 13; font.bold: true
                visible: projected.z > 0
            }
        }
        MouseArea {
            objectName: scene.corrected ? "afterScene" : "beforeScene"
            anchors.fill: parent
            property real lastX
            property real lastY
            onPressed: mouse => { lastX = mouse.x; lastY = mouse.y; root.forceActiveFocus() }
            onPositionChanged: mouse => {
                if (pressed) {
                    root.cameraMode = 0
                    root.yaw -= (mouse.x-lastX)*0.4
                    root.pitch = Math.max(-89, Math.min(89, root.pitch-(mouse.y-lastY)*0.4))
                    lastX = mouse.x; lastY = mouse.y
                }
            }
            onWheel: wheel => { root.distance = Math.max(360, Math.min(1200, root.distance-wheel.angleDelta.y*0.6)) }
            onDoubleClicked: root.resetCamera()
        }
        Column {
            anchors { top: parent.top; left: parent.left; margins: 18 } spacing: 4
            Text { text: scene.corrected ? "同步后" : "同步前"; color: "white"; font.family: "Microsoft YaHei UI"; font.pixelSize: 19; font.bold: true }
            Text { text: scene.corrected ? "载波与定时校正 · 同一接收输入" : "接收滤波输出 · 未校正偏移"; color: "#93b0c5"; font.pixelSize: 11 }
        }
        Text {
            anchors { bottom: parent.bottom; left: parent.left; margins: 16 }
            text: "亮色尾迹 5T · 彩色球 连续游标 · 白点 符号采样"; color: "#adc4d5"; font.pixelSize: 11
        }
    }
    component ProjectionCard: Rectangle {
        required property string title
        required property int kind
        radius: 10; color: "white"; border.color: "#dce5ec"
        Text {
            x: 14; y: 10; text: parent.title; color: "#29465c"
            font.family: "Microsoft YaHei UI"; font.pixelSize: 13; font.bold: true
        }
        Projection {
            objectName: "projection" + parent.kind
            anchors { fill: parent; topMargin: 30; bottomMargin: 3; leftMargin: 2; rightMargin: 2 }
            kind: parent.kind; bridge: replay
        }
    }
    ColumnLayout {
        anchors { fill: parent; margins: root.compact ? 10 : 18 } spacing: root.compact ? 6 : 11
        Rectangle {
            Layout.fillWidth: true; Layout.preferredHeight: root.compact ? 56 : 74; radius: 12; color: "#142c44"
            RowLayout {
                anchors { fill: parent; margins: root.compact ? 8 : 17 } spacing: 16
                ColumnLayout {
                    spacing: 3
                    Text { text: "通信原理大作业"; color: "white"; font.family: "Microsoft YaHei UI"; font.pixelSize: root.compact ? 20 : 23; font.bold: true }
                    Text { text: "光电2401 贺博"; color: "#b8c9da"; font.pixelSize: 11 }
                }
                Item { Layout.fillWidth: true }
                Text { text: "动态演示"; color: "#77d9d3"; font.pixelSize: 18; font.bold: true }
                Action { objectName: "saveFrame"; text: "保存画面"; onClicked: replay.saveFrame() }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Choice {
                id: sourceChoice; objectName: "sourceChoice"
                model: ["当前链路配置", "载波与定时 · 演示预设"]
                currentIndex: replay.mode
                Layout.preferredWidth: 240; enabled: !replay.busy
                font.family: "Microsoft YaHei UI"; font.pixelSize: 12
                onActivated: replay.load(currentIndex)
            }
            Text { text: replay.summary; color: "#4e6b7f"; font.pixelSize: 12; Layout.fillWidth: true; elide: Text.ElideRight }
            Action { objectName: "camera3D"; text: "三维"; onClicked: root.resetCamera() }
            Action { objectName: "cameraIQ"; text: "I-Q"; onClicked: { root.cameraMode = 1; root.yaw = 0; root.pitch = 0; root.distance = 650 } }
            Action { objectName: "cameraIT"; text: "I-t"; onClicked: { root.cameraMode = 1; root.yaw = 0; root.pitch = -90; root.distance = 650 } }
            Action { objectName: "cameraQT"; text: "Q-t"; onClicked: { root.cameraMode = 1; root.yaw = 90; root.pitch = 0; root.distance = 650 } }
            Action { objectName: "focusMode"; text: root.focus3D ? "展开投影" : "专注三维"; highlighted: root.focus3D; onClicked: root.focus3D = !root.focus3D }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            Text { text: replay.rangeLabel; color: "#637e92"; font.pixelSize: 11; Layout.fillWidth: true }
            Choice { objectName: "spanChoice"; model: ["8T 细看", "16T 标准", "32T 全览"]; currentIndex: 1; Layout.preferredWidth: 118; implicitHeight: 30; onActivated: replay.setSpan([8,16,32][currentIndex]) }
            Text { text: "拖动旋转 · 滚轮缩放 · 双击复位"; color: "#637e92"; font.pixelSize: 11 }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: root.compact && !root.focus3D ? 130 : 200; spacing: 11
            Scene { Layout.fillWidth: true; Layout.fillHeight: true; corrected: false }
            Scene { Layout.fillWidth: true; Layout.fillHeight: true; corrected: true }
        }
        RowLayout {
            visible: !root.focus3D
            Layout.fillWidth: true; Layout.preferredHeight: root.compact ? 150 : 205; Layout.minimumHeight: root.compact ? 150 : 205; spacing: 9
            ProjectionCard { Layout.fillWidth: true; Layout.fillHeight: true; title: "星座累积 · 同步前"; kind: 0 }
            ProjectionCard { Layout.fillWidth: true; Layout.fillHeight: true; title: "星座累积 · 同步后"; kind: 1 }
            ProjectionCard { Layout.fillWidth: true; Layout.fillHeight: true; title: "I-t 投影"; kind: 2 }
            ProjectionCard { Layout.fillWidth: true; Layout.fillHeight: true; title: "Q-t 投影"; kind: 3 }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.preferredHeight: root.compact ? 54 : 70
            color: "#e1eef0"; radius: 9
            Text { anchors { fill: parent; margins: 12 } text: replay.readout; color: "#205261"; font.pixelSize: 12; font.family: "Microsoft YaHei UI"; wrapMode: Text.Wrap; verticalAlignment: Text.AlignVCenter }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.preferredHeight: root.compact ? 82 : 100; color: "white"; radius: 11
            ColumnLayout {
                anchors { fill: parent; margins: 10 } spacing: 3
                Slider {
                    id: timeline; objectName: "timeline"
                    Layout.fillWidth: true; from: 0; to: Math.max(1, replay.count-1); stepSize: 1
                    value: replay.position; enabled: !replay.busy
                    onMoved: { const selected = Math.round(value); replay.step(0); replay.seek(selected) }
                    implicitHeight: 26
                    background: Rectangle {
                        x: timeline.leftPadding; y: timeline.topPadding + timeline.availableHeight/2-3
                        width: timeline.availableWidth; height: 6; radius: 3; color: "#dbe7ec"
                        Rectangle { width: timeline.visualPosition*parent.width; height: parent.height; radius: 3; color: "#087f8c" }
                    }
                    handle: Rectangle {
                        x: timeline.leftPadding+timeline.visualPosition*(timeline.availableWidth-width)
                        y: timeline.topPadding+timeline.availableHeight/2-height/2
                        width: 18; height: 18; radius: 9; color: "#087f8c"; border.color: "white"; border.width: 2
                    }
                }
                RowLayout {
                    Layout.fillWidth: true; spacing: 7
                    Action { text: "上一符号"; enabled: !replay.busy; onClicked: replay.step(-1) }
                    Action { objectName: "playButton"; text: replay.playing ? "暂停" : "播放"; highlighted: true; enabled: !replay.busy; onClicked: { replay.toggle(); root.forceActiveFocus() } }
                    Action { text: "下一符号"; enabled: !replay.busy; onClicked: replay.step(1) }
                    Action { text: "从头"; enabled: !replay.busy; onClicked: { replay.step(0); replay.seek(0) } }
                    Choice { objectName: "speedChoice"; model: ["2 符号/s", "8 符号/s", "32 符号/s", "128 符号/s"]; currentIndex: 1; Layout.preferredWidth: 120; onActivated: replay.setSpeed([2,8,32,128][currentIndex]) }
                    CheckBox {
                        id: loopControl; objectName: "loopChoice"; text: "循环"; checked: true
                        onToggled: replay.setLoop(checked); font.pixelSize: 12
                        indicator: Rectangle {
                            x: loopControl.leftPadding; y: loopControl.height/2-9
                            width: 18; height: 18; radius: 4; color: loopControl.checked ? "#087f8c" : "white"; border.color: "#a8c4ce"
                            Text { anchors.centerIn: parent; text: loopControl.checked ? "✓" : ""; color: "white"; font.pixelSize: 14 }
                        }
                        contentItem: Text { text: loopControl.text; color: "#28475c"; leftPadding: 24; verticalAlignment: Text.AlignVCenter; font: loopControl.font }
                    }
                    Item { Layout.fillWidth: true }
                    Text { text: replay.cursorLabel; color: "#5a758a"; font.pixelSize: 11 }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Text { objectName: "metricsText"; text: replay.metrics; color: "#35596b"; font.pixelSize: 12; Layout.fillWidth: true; elide: Text.ElideRight }
            Text { objectName: "statusText"; text: replay.status; color: "#708598"; font.pixelSize: 10 }
        }
    }
    Rectangle {
        anchors.fill: parent; color: "#e8edf3"; opacity: 0.94; visible: replay.busy
        Column { anchors.centerIn: parent; spacing: 16
            BusyIndicator { anchors.horizontalCenter: parent.horizontalCenter; running: replay.busy }
            Text { text: "正在准备真实链路数据"; color: "#506e83"; font.pixelSize: 22 }
        }
    }
}
