import QtQuick
import QtQuick.Shapes
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "tkabalin.claude-sessions"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  property bool popupOpen: false
  property var sessions: []
  readonly property int waiting: sessions.filter(function(s) { return s.needsInput }).length

  function close() { popupOpen = false }

  function modelLabel(id) {
    // claude-sonnet-5-5 -> Sonnet 5.5
    var m = /^claude-([a-z]+)-(\d+)(?:-(\d+))?/.exec(id || "")
    if (!m) return id || strings.t("unknownModel")
    return m[1].charAt(0).toUpperCase() + m[1].slice(1) + " " + m[2] + (m[3] ? "." + m[3] : "")
  }

  function stateLabel(s) {
    return s.needsInput ? strings.t("needsInput") : (s.status === "busy" ? strings.t("working") : strings.t("idle"))
  }

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  Process {
    id: collector
    command: ["python3", "-I", Qt.resolvedUrl("collect.py").toString().replace("file://", "")]
    stdout: StdioCollector {
      onStreamFinished: {
        try { root.sessions = JSON.parse(text) } catch (e) { root.sessions = [] }
      }
    }
  }

  // Polls faster while the card is open; the badge needs a slow poll to flag input requests.
  Timer {
    interval: root.popupOpen ? 2000 : 6000
    running: true
    repeat: true
    triggeredOnStart: true
    onTriggered: if (!collector.running) collector.running = true
  }

  // The Claude Code mascot (24 x 15 units), as an even-odd path so the eyes are holes.
  // Drawn in the bar's own icon colour, like the other widgets, and urgent when input is needed.
  readonly property color mascotColor: root.bar ? (waiting > 0 ? root.bar.urgent : root.bar.barForeground) : Commons.Color.foreground

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "x"
    labelVisible: false
    fixedWidth: row.implicitWidth + Style.spaceReal(17)
    tooltipText: strings.t("tooltip")
    onPressed: function(mouseButton) { root.popupOpen = !root.popupOpen }
  }

  Row {
    id: row
    x: Math.round((parent.width - width) / 2)
    y: Math.round((parent.height - height) / 2)

    Shape {
      id: mascotShape
      // The path is built from 1.5-unit blocks; 2 device pixels per block keeps the edges sharp.
      readonly property real unit: Style.spaceReal(2) / 1.5
      width: Math.round(24 * unit)
      height: Math.round(15 * unit)
      anchors.verticalCenter: parent.verticalCenter
      ShapePath {
        fillColor: root.mascotColor
        strokeColor: "transparent"
        fillRule: ShapePath.OddEvenFill
        PathSvg { path: "M20.998 10.949H24v3.102h-3v3.028h-1.487V20H18v-2.921h-1.487V20H15v-2.921H9V20H7.488v-2.921H6V20H4.487v-2.921H3V14.05H0V10.95h3V5h17.998v5.949zM6 10.949h1.488V8.102H6v2.847zm10.51 0H18V8.102h-1.49v2.847z" }
      }
      transform: [Scale { xScale: mascotShape.unit; yScale: mascotShape.unit }, Translate { y: -5 * mascotShape.unit }]
    }
  }

  readonly property string home: Quickshell.env("HOME") || ""
  function shortPath(path) {
    return home !== "" && path.indexOf(home) === 0 ? "~" + path.slice(home.length) : path
  }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(400))
    contentHeight: popup.fittedContentHeight(column.implicitHeight)

    readonly property color ink: Commons.Color.popups.text
    readonly property color dim: Qt.alpha(ink, 0.6)
    readonly property color tint: Qt.alpha(ink, 0.07)

    Column {
      id: column
      width: parent.width
      spacing: Style.space(10)

      Item {
        width: parent.width
        height: Math.max(title.implicitHeight, badge.height)

        Text {
          id: title
          textFormat: Text.PlainText
          text: strings.t("title")
          color: popup.ink
          font.family: Style.font.family
          font.pixelSize: Style.font.subtitle
          font.bold: true
        }
        Rectangle {
          id: badge
          visible: root.waiting > 0
          anchors.right: parent.right
          anchors.verticalCenter: parent.verticalCenter
          width: badgeText.implicitWidth + Style.space(14)
          height: badgeText.implicitHeight + Style.space(4)
          radius: height / 2
          color: Qt.alpha(Commons.Color.urgent, 0.18)
          Text {
            id: badgeText
            anchors.centerIn: parent
            textFormat: Text.PlainText
            text: strings.tn("waitingCount", root.waiting).arg(Commons.I18n.formatNumber(root.waiting))
            color: Commons.Color.urgent
            font.family: Style.font.family
            font.pixelSize: Style.font.bodySmall
            font.bold: true
          }
        }
      }

      Text {
        visible: root.sessions.length === 0
        width: parent.width
        topPadding: Style.space(6)
        bottomPadding: Style.space(6)
        horizontalAlignment: Text.AlignHCenter
        textFormat: Text.PlainText
        text: strings.t("empty")
        color: popup.dim
        font.family: Style.font.family
        font.pixelSize: Style.font.body
      }

      Repeater {
        model: root.sessions
        delegate: Rectangle {
          id: card
          readonly property bool busy: modelData.status === "busy" && !modelData.needsInput
          width: column.width
          height: content.implicitHeight + Style.space(20)
          radius: Style.space(8)
          color: popup.tint

          Rectangle {
            visible: modelData.needsInput
            width: Style.space(3)
            height: parent.height - Style.space(16)
            anchors.left: parent.left
            anchors.leftMargin: Style.space(4)
            anchors.verticalCenter: parent.verticalCenter
            radius: width / 2
            color: Commons.Color.urgent
          }

          MouseArea {
            id: hoverArea
            anchors.fill: parent
            enabled: /^0x[0-9a-f]+$/.test(modelData.window)
            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
            hoverEnabled: true
            onClicked: {
              // Focusing the window also switches to its workspace.
              root.bar.run("hyprctl dispatch 'hl.dsp.focus({window = hl.get_window(\"address:" + modelData.window + "\")})'")
              root.close()
            }
          }

          Rectangle {
            anchors.fill: parent
            radius: card.radius
            color: popup.ink
            opacity: 0.06
            visible: hoverArea.containsMouse
          }

          Column {
            id: content
            x: Style.space(14)
            y: Style.space(10)
            width: parent.width - Style.space(28)
            spacing: Style.space(5)

            Item {
              width: parent.width
              height: Math.max(nameText.implicitHeight, stateText.implicitHeight)

              Rectangle {
                id: dot
                width: Style.space(8); height: width; radius: width / 2
                anchors.verticalCenter: parent.verticalCenter
                color: modelData.needsInput ? Commons.Color.urgent : (card.busy ? Commons.Color.accent : popup.dim)
                SequentialAnimation on opacity {
                  running: card.busy && root.popupOpen
                  loops: Animation.Infinite
                  NumberAnimation { to: 0.35; duration: Style.duration(900); easing.type: Easing.InOutSine }
                  NumberAnimation { to: 1; duration: Style.duration(900); easing.type: Easing.InOutSine }
                }
              }
              Text {
                id: nameText
                anchors.left: dot.right
                anchors.leftMargin: Style.space(8)
                anchors.right: stateText.left
                anchors.rightMargin: Style.space(8)
                textFormat: Text.PlainText
                text: modelData.name
                elide: Text.ElideRight
                color: popup.ink
                font.family: Style.font.family
                font.pixelSize: Style.font.body
                font.bold: true
              }
              Text {
                id: stateText
                anchors.right: parent.right
                textFormat: Text.PlainText
                text: root.stateLabel(modelData)
                color: modelData.needsInput ? Commons.Color.urgent : popup.dim
                font.family: Style.font.family
                font.pixelSize: Style.font.bodySmall
                font.bold: modelData.needsInput
              }
            }

            Row {
              spacing: Style.space(6)
              Repeater {
                model: [root.modelLabel(modelData.model), modelData.effort].filter(function(t) { return t })
                delegate: Rectangle {
                  width: chip.implicitWidth + Style.space(12)
                  height: chip.implicitHeight + Style.space(4)
                  radius: Style.space(4)
                  color: Qt.alpha(popup.ink, 0.1)
                  Text {
                    id: chip
                    anchors.centerIn: parent
                    textFormat: Text.PlainText
                    text: modelData
                    color: popup.ink
                    font.family: Style.font.family
                    font.pixelSize: Style.font.caption
                  }
                }
              }
            }

            Text {
              visible: modelData.doing !== ""
              width: parent.width
              textFormat: Text.PlainText
              text: modelData.doing
              wrapMode: Text.Wrap
              maximumLineCount: 2
              elide: Text.ElideRight
              color: popup.ink
              opacity: 0.85
              font.family: Style.font.family
              font.pixelSize: Style.font.bodySmall
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.shortPath(modelData.cwd)
              elide: Text.ElideMiddle
              color: popup.dim
              font.family: Style.font.family
              font.pixelSize: Style.font.caption
            }
          }
        }
      }
    }
  }
}
