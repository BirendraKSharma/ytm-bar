import QtQuick
import qs.Ui
import "../components"
import "../js/Format.js" as Format

// Local files in ~/Music: type to filter, click a row to play, hover for play next.
Column {
  id: view
  required property var app
  // Panel.qml focuses it when the tab opens.
  property alias field: filterField
  visible: app.page === null && app.tab === "local"
  width: parent.width
  readonly property var rows: {
    var query = view.app.localQuery
    return Format.filterLocal(view.app.localTracks, query)
  }
  readonly property bool filtering: app.localQuery.trim() !== ""

  Item {
    width: parent.width
    height: 14 + 40

    TextField {
      id: filterField
      x: 12
      y: 14
      width: parent.width - 24
      height: 40
      leftPadding: 36
      rightPadding: 12
      placeholderText: "Filter local music"
      placeholderTextColor: Theme.white(0.38)
      color: "#ffffff"
      foreground: "#ffffff"
      accent: Theme.accent
      font.family: Theme.sansFont
      font.pixelSize: 13
      background: Rectangle {
        radius: 12
        color: Theme.white(0.06)
        border.width: 1
        border.color: filterField.activeFocus ? Theme.white(0.18) : Theme.white(0.08)
      }
      onTextEdited: app.localQuery = text
      onAccepted: if (view.rows.length > 0) app.activate(view.rows[0])
      Keys.onEscapePressed: function(event) {
        if (text !== "") {
          text = ""
          app.localQuery = ""
        } else {
          app.close()
        }
        event.accepted = true
      }

      Icon {
        x: 13
        anchors.verticalCenter: parent.verticalCenter
        name: "search"
        size: 14
        stroke: 2.2
        color: Theme.white(0.45)
      }
    }
  }
  Item {
    x: 18
    width: parent.width - 36
    height: 28

    SectionHeader {
      anchors.left: parent.left
      anchors.leftMargin: 4
      anchors.verticalCenter: parent.verticalCenter
      text: "Local music"
    }
    Mono {
      anchors.right: parent.right
      anchors.rightMargin: 4
      anchors.verticalCenter: parent.verticalCenter
      text: {
        var total = view.app.localTracks.length
        var shown = view.rows.length
        if (view.app.localScanning)
          return total === 0 ? "scanning…" : view.filtering ? shown + " of " + total + " · scanning…"
                                                             : total + " songs · scanning…"
        if (view.filtering) return shown + " of " + total
        return total + (total === 1 ? " song" : " songs")
      }
      color: Theme.white(0.35)
    }
  }
  Note {
    visible: text !== ""
    text: {
      if (view.app.localError !== "") return view.app.localError
      if (view.app.localTracks.length === 0) {
        if (view.app.localScanning || !view.app.localLoaded) return "Scanning ~/Music…"
        return "No supported audio files found in ~/Music. Add music there and reopen this panel to rescan."
      }
      if (view.rows.length === 0 && view.filtering)
        return "No local songs match “" + view.app.localQuery.trim() + "”."
      return ""
    }
  }
  Item { width: 1; height: 4 }
  Column {
    x: 8
    width: parent.width - 16
    spacing: 1
    visible: view.rows.length > 0

    Repeater {
      model: view.rows
      delegate: EntryRow { app: view.app }
    }
  }
  Label {
    visible: view.rows.length > 0
    x: 18
    topPadding: 10
    bottomPadding: 14
    width: parent.width - 36
    horizontalAlignment: Text.AlignHCenter
    wrapMode: Text.Wrap
    text: "From ~/Music — click to play, or hover a song to queue it next."
    font.pixelSize: 11
    color: Theme.white(0.3)
  }
  Item { width: 1; height: 10 }
}
