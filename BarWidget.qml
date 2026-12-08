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

  // Hop the mascot and pop the badge only when another session starts waiting, not on the
  // first poll after the shell starts.
  property int lastWaiting: 0
  property bool polled: false
  property int failedPolls: 0
  onWaitingChanged: {
    if (polled && waiting > lastWaiting) {
      hop.restart()
      badgePop.restart()
    }
    lastWaiting = waiting
  }

  function close() { popupOpen = false }

  // Cards only slide when the order changes while the card is open, not when the first
  // fresh poll after opening catches up with changes made while it was closed.
  property bool animateMoves: false
  property bool caughtUp: false
  onPopupOpenChanged: {
    animateMoves = false
    caughtUp = false
    if (popupOpen && !collector.running) collector.running = true
  }

  // Updates the cards in place, keyed by pid, so they keep their delegates and slide when reordered.
  ListModel { id: sessionModel }
  function syncModel(list) {
    var pids = list.map(function(s) { return s.pid })
    for (var i = sessionModel.count - 1; i >= 0; i--)
      if (pids.indexOf(sessionModel.get(i).pid) < 0) sessionModel.remove(i)
    for (var j = 0; j < list.length; j++) {
      var at = -1
      for (var k = j; k < sessionModel.count; k++)
        if (sessionModel.get(k).pid === list[j].pid) { at = k; break }
      if (at < 0) {
        sessionModel.insert(j, list[j])
      } else {
        if (at !== j) sessionModel.move(at, j, 1)
        sessionModel.set(j, list[j])
      }
    }
  }

  function modelLabel(id) {
    // claude-sonnet-5-5 -> Sonnet 5.5; claude-sonnet-4-20250514 -> Sonnet 4 (a date is not a minor version)
    var m = /^claude-([a-z]+)-(\d+)(?:-(\d{1,2})(?!\d))?/.exec(id || "")
    if (!m) return id || strings.t("unknownModel")
    return m[1].charAt(0).toUpperCase() + m[1].slice(1) + " " + m[2] + (m[3] ? "." + m[3] : "")
  }

  // Refreshed on every poll, so the durations below tick without a timer of their own.
  property real now: Date.now()

  function ago(ms) {
    var minutes = Math.floor((root.now - ms) / 60000)
    if (!ms || minutes < 1) return ""
    if (minutes < 60) return strings.tn("minutes", minutes).arg(Commons.I18n.formatNumber(minutes))
    var hours = Math.floor(minutes / 60)
    return strings.tn("hours", hours).arg(Commons.I18n.formatNumber(hours))
  }

  function stateLabel(s) {
    var label = s.needsInput ? strings.t("needsInput") : (s.status === "busy" ? strings.t("working") : strings.t("idle"))
    var elapsed = ago(s.since)
    return elapsed ? strings.t("stateElapsed").arg(label).arg(elapsed) : label
  }

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  Process {
    id: collector
    command: ["python3", "-I", "-S", decodeURIComponent(Qt.resolvedUrl("collect.py").toString().replace("file://", ""))]
    stdout: StdioCollector {
      onStreamFinished: {
        // A failed run keeps the last good list rather than claim no session is running, but
        // only for a few polls: after that the list is cleared so ended sessions don't linger.
        var parsed
        try { parsed = JSON.parse(text) } catch (e) { parsed = null }
        root.now = Date.now()
        if (!Array.isArray(parsed)) {
          console.warn("claude-sessions: collector gave no session list")
          if (++root.failedPolls < 3) return
          parsed = []
        } else {
          root.failedPolls = 0
        }
        root.sessions = parsed
        root.polled = true
        root.animateMoves = root.popupOpen && root.caughtUp
        root.syncModel(root.sessions)
        root.caughtUp = root.popupOpen
      }
    }
  }

  // Polls faster while the card is open; the badge needs a slow poll to flag input requests.
  // Paused under the lock screen, a fullscreen window or a hidden bar, where nobody sees the
  // badge; it polls at once when it starts again.
  Timer {
    interval: root.popupOpen ? 2000 : 6000
    running: root.popupOpen || (!!root.bar && !root.bar.barHidden && !root.underFullscreen && !root.bar.sessionLocked)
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
    // On a vertical bar the width is the bar's own; the mascot is scaled down to fit it.
    fixedWidth: root.vertical ? -1 : row.implicitWidth + Style.spaceReal(17)
    fixedHeight: root.vertical ? Style.bar.iconSlot : -1
    tooltipText: strings.t("tooltip")
    onPressed: function(mouseButton) { root.popupOpen = !root.popupOpen }
  }

  Row {
    id: row
    x: Math.round((parent.width - width) / 2)
    y: Math.round((parent.height - height) / 2)
    scale: button.pressScale
    transform: Translate { id: hopShift }

    SequentialAnimation {
      id: hop
      NumberAnimation { target: hopShift; property: "y"; to: -3; duration: Style.duration(100); easing.type: Easing.OutCubic }
      NumberAnimation { target: hopShift; property: "y"; to: 0; duration: Style.duration(140); easing.type: Easing.OutCubic }
    }

    Item {
      id: mascot
      width: mascotShape.width
      height: mascotShape.height
      anchors.verticalCenter: parent.verticalCenter

      Shape {
        id: mascotShape
        // The path is built from 1.5-unit blocks; 2 device pixels per block keeps the edges sharp.
        readonly property real unit: root.vertical
          ? Math.min(Style.spaceReal(2) / 1.5, (root.barSize - Style.spaceReal(8)) / 24)
          : Style.spaceReal(2) / 1.5
        width: Math.round(24 * unit)
        height: Math.round(15 * unit)
        ShapePath {
          id: mascotPath
          fillColor: root.mascotColor
          strokeColor: "transparent"
          fillRule: ShapePath.OddEvenFill
          Behavior on fillColor { ColorAnimation { duration: Style.duration(200) } }
          PathSvg { path: "M20.998 10.949H24v3.102h-3v3.028h-1.487V20H18v-2.921h-1.487V20H15v-2.921H9V20H7.488v-2.921H6V20H4.487v-2.921H3V14.05H0V10.95h3V5h17.998v5.949zM6 10.949h1.488V8.102H6v2.847zm10.51 0H18V8.102h-1.49v2.847z" }
        }
        transform: [Scale { xScale: mascotShape.unit; yScale: mascotShape.unit }, Translate { y: -5 * mascotShape.unit }]
      }

      // Eyelids: filled over the eye holes from their middle, then opened again.
      property real lid: 0
      Repeater {
        model: [6, 16.51]
        delegate: Rectangle {
          readonly property real u: mascotShape.unit
          x: modelData * u
          width: 1.488 * u
          height: mascot.lid * 2.847 * u
          y: (3.102 + 2.847 / 2) * u - height / 2
          color: mascotPath.fillColor
        }
      }
      SequentialAnimation {
        id: blink
        NumberAnimation { target: mascot; property: "lid"; to: 1; duration: Style.duration(70) }
        NumberAnimation { target: mascot; property: "lid"; to: 0; duration: Style.duration(90) }
      }
      Timer {
        // Only while this bar is on screen: nobody sees a blink under a fullscreen window or the lock.
        running: !Style.reduceMotion && root.visible && !!root.bar && !root.bar.barHidden && !root.underFullscreen && !root.bar.sessionLocked
        repeat: true
        interval: 5000
        onTriggered: {
          blink.restart()
          interval = 3000 + Math.random() * 4000
        }
      }
    }
  }

  readonly property string home: Quickshell.env("HOME") || ""
  function shortPath(path) {
    return home !== "" && (path === home || path.indexOf(home + "/") === 0) ? "~" + path.slice(home.length) : path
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

      move: Transition { enabled: root.animateMoves; NumberAnimation { property: "y"; duration: Style.duration(250); easing.type: Easing.OutCubic } }

      Item {
        width: parent.width
        height: Math.max(title.implicitHeight, badge.height)

        Text {
          id: title
          anchors.left: parent.left
          anchors.verticalCenter: parent.verticalCenter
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
          SequentialAnimation {
            id: badgePop
            NumberAnimation { target: badge; property: "scale"; to: 1.08; duration: Style.duration(90); easing.type: Easing.OutCubic }
            NumberAnimation { target: badge; property: "scale"; to: 1; duration: Style.duration(140); easing.type: Easing.OutCubic }
          }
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
        model: sessionModel
        delegate: Rectangle {
          id: card
          required property string name
          required property string cwd
          required property string window
          required property string status
          required property bool needsInput
          required property string model
          required property string effort
          required property string doing
          required property real since
          readonly property bool busy: card.status === "busy" && !card.needsInput
          width: column.width
          height: content.implicitHeight + Style.space(20)
          radius: Style.space(8)
          color: popup.tint

          // Fades in on the card itself: a Column add transition is cut short when a reorder
          // moves the card mid-fade, which leaves it stuck half transparent.
          NumberAnimation on opacity { from: 0; to: 1; duration: Style.duration(180) }

          Rectangle {
            visible: card.needsInput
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
            enabled: /^0x[0-9a-f]+$/.test(card.window)
            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
            hoverEnabled: true
            onClicked: {
              // Focusing the window also switches to its workspace. Hyprland's Lua config needs the first form;
              // older versions only know the second.
              root.bar.run("hyprctl dispatch 'hl.dsp.focus({window = hl.get_window(\"address:" + card.window + "\")})' || hyprctl dispatch focuswindow address:" + card.window)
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
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                color: card.needsInput ? Commons.Color.urgent : (card.busy ? Commons.Color.accent : popup.dim)
                SequentialAnimation on scale {
                  running: card.busy && root.popupOpen && !Style.reduceMotion
                  // Stopped mid-pulse, the dot would keep whatever size it had reached.
                  onRunningChanged: if (!running) dot.scale = 1
                  loops: Animation.Infinite
                  NumberAnimation { to: 0.65; duration: Style.duration(900); easing.type: Easing.InOutSine }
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
                text: card.name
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
                text: root.stateLabel(card)
                color: card.needsInput ? Commons.Color.urgent : (card.busy ? Commons.Color.accent : popup.dim)
                font.family: Style.font.family
                font.pixelSize: Style.font.bodySmall
                font.bold: card.needsInput
              }
            }

            Row {
              anchors.left: parent.left
              spacing: Style.space(6)
              Repeater {
                model: [root.modelLabel(card.model), card.effort].filter(function(t) { return t })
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
              visible: card.doing !== ""
              width: parent.width
              textFormat: Text.PlainText
              text: card.doing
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
              text: root.shortPath(card.cwd)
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
