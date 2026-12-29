.pragma library

// "m:ss" for a number of seconds.
function clock(seconds) {
  var s = Math.max(0, Math.floor(seconds || 0))
  var m = Math.floor(s / 60)
  s = s % 60
  return m + ":" + (s < 10 ? "0" : "") + s
}

// A stable hue per title, for the placeholder art gradient.
function hueOf(text) {
  var h = 0
  for (var i = 0; i < (text || "").length; i++) h = (h * 31 + text.charCodeAt(i)) % 360
  return h / 360
}

// Type-to-filter over the local library: every word must appear in the title
// or folder path, so "daft lucky" finds a file in the Daft Punk folder.
function filterLocal(tracks, query) {
  var list = Array.isArray(tracks) ? tracks : []
  var text = String(query === undefined || query === null ? "" : query).slice(0, 200).trim()
  if (text === "") return list
  var terms = text.toLowerCase().split(/\s+/)
  var out = []
  for (var i = 0; i < list.length; i++) {
    var t = list[i]
    if (!t) continue
    var hay = (String(t.title || "") + " " + String(t.subtitle || "")).toLowerCase()
    var hit = true
    for (var j = 0; j < terms.length; j++) {
      if (hay.indexOf(terms[j]) < 0) { hit = false; break }
    }
    if (hit) out.push(t)
  }
  return out
}

// An icon for a mood or genre tile and page, from its name.
function moodIcon(title) {
  var t = (title || "").toLowerCase()
  var rules = [
    [["sleep", "bedtime", "night"], "moon"], [["romance", "love"], "like"], [["family", "kids"], "family"],
    [["gaming"], "gamepad"], [["chill", "relax", "coffee"], "coffee"], [["workout", "fitness"], "dumbbell"],
    [["energ", "party", "dance"], "bolt"], [["feel good", "happy"], "sun"], [["focus", "study"], "target"],
    [["sad"], "rain"], [["commute", "drive"], "car"], [["decade", "19", "20"], "clock"],
    [["for you"], "sparkles"]
  ]
  for (var i = 0; i < rules.length; i++)
    for (var j = 0; j < rules[i][0].length; j++)
      if (t.indexOf(rules[i][0][j]) >= 0) return rules[i][1]
  return "music"  // genres
}
