"""Checks ytm-bar's result parsing, the service's request guard and error JSON:
python3 tests/test_cli.py   (needs no network, mpv or ytmusicapi)"""
import http.client
import json
import os
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

CLI = str(Path(__file__).resolve().parent.parent / "bin" / "ytm-bar")
spec = spec_from_loader("ytm_bar", SourceFileLoader("ytm_bar", CLI))
bar = module_from_spec(spec)
spec.loader.exec_module(bar)

assert bar.seconds_of("3:05") == 185
assert bar.seconds_of("1:02:03") == 3723
assert bar.seconds_of("") == 0 and bar.seconds_of("live") == 0
assert bar.clock(185) == "3:05"
assert bar.video_id_of("https://music.youtube.com/watch?v=12rsVkwSsXU") == "12rsVkwSsXU"
assert bar.video_id_of("https://example.com/a.mp3") is None

# Album art asks for a bigger square; video thumbnails take the widest.
assert bar.image_of({"thumbnails": [{"url": "https://lh3/x=w60-h60-l90-rj", "width": 60},
                                    {"url": "https://lh3/x=w120-h120-l90-rj", "width": 120}]}) \
    == "https://lh3/x=w544-h544-l90-rj"
assert bar.image_of({"thumbnail": [{"url": "a.jpg", "width": 400}, {"url": "b.jpg", "width": 800}]}) == "b.jpg"
assert bar.image_of({}) == ""

mitski = [{"name": "Mitski", "id": "UC1"}]
# A search result (duration, album) and a radio track (length, likeStatus).
song = {"videoId": "12rsVkwSsXU", "title": "Washing Machine Heart", "artists": mitski,
        "album": {"name": "Be the Cowboy"}, "duration": "2:09", "duration_seconds": 129,
        "thumbnails": [{"url": "https://lh3/a=w60-h60", "width": 60}], "resultType": "song"}
radio = {"videoId": "nonJBN_w9Z0", "title": "I Bet on Losing Dogs", "length": "2:51",
         "artists": mitski, "likeStatus": "LIKE", "thumbnail": [{"url": "t.jpg", "width": 400}]}
assert bar.track_of(song) == {"videoId": "12rsVkwSsXU", "title": "Washing Machine Heart",
                              "artist": "Mitski", "album": "Be the Cowboy", "length": "2:09",
                              "duration": 129, "image": "https://lh3/a=w544-h544", "like": None}
track = bar.track_of(radio)
assert track["duration"] == 171 and track["like"] == "LIKE" and track["album"] == ""
assert bar.track_of({**radio, "likeStatus": None})["like"] is None
# Album tracks name their album as a plain string.
assert bar.track_of({**radio, "album": "Puberty 2"})["album"] == "Puberty 2"

# Equalizer: flat is no filter; others lower the level by the biggest boost.
assert bar.eq_filter("flat") == ""
assert bar.eq_filter("bass") == ("lavfi=[volume=-5dB,equalizer=f=60:t=o:w=1.5:g=5,"
                                 "equalizer=f=230:t=o:w=1.5:g=4,equalizer=f=910:t=o:w=1.5:g=1]")
assert bar.eq_filter("night").startswith("lavfi=[volume=-2dB,")

# LRCLIB: an answer past the size cap is dropped, not read whole.
class FakeResponse:
    def __init__(self, body):
        self.body, self.asked = body, None
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        return False
    def read(self, size=-1):
        self.asked = size
        return self.body if size < 0 else self.body[:size]
synced = [{"syncedLyrics": "[00:01.00]Hi", "duration": 129}]
real_open = bar.LRCLIB_OPENER.open
try:
    small = FakeResponse(json.dumps(synced).encode())
    bar.LRCLIB_OPENER.open = lambda *a, **k: small
    assert bar.lrclib_search({"track_name": "x"}) == synced
    assert small.asked == bar.LRCLIB_MAX_BYTES + 1  # never an unbounded read
    big = FakeResponse(b"[" + b" " * bar.LRCLIB_MAX_BYTES + b"]")
    bar.LRCLIB_OPENER.open = lambda *a, **k: big
    assert bar.lrclib_search({"track_name": "x"}) == []
finally:
    bar.LRCLIB_OPENER.open = real_open

# Login headers: Chromium's name/value lines and the raw "name: value" form.
chromium = ":authority\nmusic.youtube.com\n:method\nPOST\naccept\n*/*\ncookie\nSID=a; b=c\nx-goog-authuser\n0\n"
raw = ":authority: music.youtube.com\naccept: */*\ncookie: SID=a; b=c\nx-goog-authuser: 0"
expected = "accept: */*\ncookie: SID=a; b=c\nx-goog-authuser: 0"
assert bar.normalize_headers(chromium) == expected
assert bar.normalize_headers(raw) == expected
assert bar.normalize_headers("") == ""

# Every kind of item becomes a row; things the player can't use are dropped.
video = {"videoId": "3vjkh-acmTE", "title": "Washing Machine Heart", "artists": mitski,
         "views": "187M", "resultType": "video"}
album = {"resultType": "album", "title": "Be the Cowboy", "type": "Album", "year": "2018",
         "artists": mitski, "browseId": "MPREb_1", "playlistId": "OLAK5uy_1"}
artist = {"category": "Top result", "resultType": "artist", "subscribers": "68M", "artists": [{"name": "Mitski", "id": "UC1"}]}
playlist = {"resultType": "playlist", "title": "Sad songs", "author": "Someone", "browseId": "VLPL1"}
home_playlist = {"title": "Mix", "playlistId": "RDCLAK1"}
assert bar.entry_of(song) == {"type": "song", "id": "12rsVkwSsXU", "title": "Washing Machine Heart",
                              "subtitle": "Mitski", "length": "2:09", "image": "https://lh3/a=w120-h120"}
assert bar.entry_of(video)["type"] == "video" and bar.entry_of(video)["subtitle"] == "Mitski · 187M views"
assert bar.entry_of({**song, "artists": None})["subtitle"] == "Song"  # artist missing in the results
assert bar.entry_of(radio)["type"] == "song"  # album/playlist tracks have no resultType
assert bar.entry_of(album) == {"type": "album", "id": "MPREb_1", "title": "Be the Cowboy",
                               "subtitle": "Album · Mitski · 2018", "length": "", "image": ""}
assert bar.entry_of(artist)["type"] == "artist" and bar.entry_of(artist)["id"] == "UC1"
assert bar.entry_of(artist)["title"] == "Mitski" and bar.entry_of(artist)["subtitle"] == "Artist · 68M subscribers"
assert bar.entry_of(playlist)["id"] == "PL1" and bar.entry_of(playlist)["subtitle"] == "Playlist · Someone"
assert bar.entry_of(home_playlist)["type"] == "playlist" and bar.entry_of(home_playlist)["id"] == "RDCLAK1"
assert bar.entry_of({"resultType": "episode", "videoId": "x" * 11}) is None
assert bar.entry_of({**song, "isAvailable": False}) is None
assert bar.entry_of({"title": "Nothing to open"}) is None

# Numbered rows (album/playlist songs) count only the rows kept.
rows = bar.entries_of([song, {"title": "No id"}, song, radio], numbered=True)
assert [(r["id"], r["index"]) for r in rows] == [("12rsVkwSsXU", 0), ("nonJBN_w9Z0", 1)]

# "All": the top result, then one section per type, without repeating the top result.
sections = bar.search_sections([artist, song, album, video, {**artist, "category": None}, playlist])
assert [s["title"] for s in sections] == ["Top result", "Songs", "Videos", "Albums", "Playlists"]
many = [{**song, "videoId": f"s{i:010d}"} for i in range(20)]
assert len(bar.search_sections(many)[0]["items"]) == bar.FILTERS["songs"][2]
assert len(bar.search_sections(many, "songs")[0]["items"]) == bar.FILTERS["songs"][3]
assert bar.search_sections([], "albums") == [] and bar.search_sections(None) == []
# YouTube sometimes sends empty (None) items in home shelves and results.
assert bar.entries_of([None, song]) == bar.entries_of([song])
assert bar.search_sections([None, artist, song]) == bar.search_sections([artist, song])


# bin/ytm-ytdl: mpv's yt-dlp, handing over a saved answer when the service has one.
ytdl_spec = spec_from_loader("ytm_ytdl", SourceFileLoader("ytm_ytdl", str(bar.YTM_YTDL)))
ytdl = module_from_spec(ytdl_spec)
ytdl_spec.loader.exec_module(ytdl)
assert ytdl.FRESH == bar.YTDL_FRESH and ytdl.CACHE == bar.YTDL_CACHE
mpv_args = [*bar.YTDL_ARGS, "--", bar.WATCH_URL + "nujn6wbr-e8"]
assert ytdl.video_id(mpv_args) == "nujn6wbr-e8"
assert ytdl.video_id(["--version"]) is None and ytdl.video_id(["--", "https://example.com/a.mp3"]) is None
assert ytdl.yt_dlp_args(mpv_args) == [*bar.YTDL_ARGS, *ytdl.SKIP_HLS, "--", bar.WATCH_URL + "nujn6wbr-e8"]
assert ytdl.yt_dlp_args(["--version"]) == ["--version"]
with tempfile.TemporaryDirectory() as tmp:
    ytdl.CACHE = bar.YTDL_CACHE = Path(tmp, "ytdl")
    assert ytdl.saved_answer(mpv_args) is None and not bar.ytdl_answer_fresh("nujn6wbr-e8", time.time())
    bar.write_private(bar.ytdl_answer_path("nujn6wbr-e8"), '{"url": "x"}')
    assert ytdl.saved_answer(mpv_args) == b'{"url": "x"}'
    assert bar.ytdl_answer_fresh("nujn6wbr-e8", time.time())
    later = time.time() + bar.YTDL_FRESH + 1
    assert ytdl.saved_answer(mpv_args, now=later) is None  # stale: yt-dlp asks again
    assert not bar.ytdl_answer_fresh("nujn6wbr-e8", time.time() + bar.YTDL_FRESH - bar.YTDL_RENEW)
    bar.write_private(bar.ytdl_answer_path("gone-gone-1"), "{}")
    bar.forget_ytdl_answers({"nujn6wbr-e8"}, time.time())  # not coming up: deleted
    assert sorted(p.stem for p in bar.YTDL_CACHE.iterdir()) == ["nujn6wbr-e8"]
    bar.forget_ytdl_answers({"nujn6wbr-e8"}, later)  # stale: deleted
    assert list(bar.YTDL_CACHE.iterdir()) == []
    bar.save_ytdl_answer("../../etc/x")  # never a path outside the folder
    assert list(bar.YTDL_CACHE.iterdir()) == []

# Local music: ~/Music scanned recursively, cached, and kept inside it.
with tempfile.TemporaryDirectory() as tmp:
    old_home, old_library = os.environ.get("HOME"), bar.LOCAL_LIBRARY
    os.environ["HOME"] = tmp
    bar.LOCAL_LIBRARY = Path(tmp, "state/ytm-bar/local-library.json")
    try:
        root = Path(tmp, "Music")
        (root / "alpha").mkdir(parents=True)
        (root / "Zed.mp3").write_text("x")
        (root / "alpha" / "Beta Song.FLAC").write_text("x")
        (root / "alpha" / "notes.txt").write_text("x")
        (root / ".hidden.mp3").write_text("x")
        (root / ".secret").mkdir()
        (root / ".secret" / "HiddenDir.ogg").write_text("x")
        (root / "link.mp3").symlink_to(root / "Zed.mp3")
        (root / "linkdir").symlink_to(root / "alpha", target_is_directory=True)

        tracks = bar.scan_local_music(root)
        assert [t["title"] for t in tracks] == ["Beta Song", "Zed"]
        assert [t["path"] for t in tracks] == [str(root / "alpha" / "Beta Song.FLAC"),
                                               str(root / "Zed.mp3")]
        rows = bar.local_rows(tracks)
        assert rows[0]["type"] == "local" and bar.is_local_id(rows[0]["id"])
        assert rows[0]["subtitle"] == "Local file · alpha"
        assert rows[1]["subtitle"] == "Local file"
        assert rows[1]["id"] == bar.local_id(str(root / "Zed.mp3"))
        track = bar.local_track(tracks[0]["path"])
        assert track["local"] is True and track["path"] == tracks[0]["path"]
        assert track["artist"] == "Local file" and track["album"] == "alpha"
        assert bar.track_id_of_filename(tracks[0]["path"]) == bar.local_id(tracks[0]["path"])
        assert bar.track_id_of_filename("/music/a?v=12rsVkwSsXU.mp3") == \
            bar.local_id("/music/a?v=12rsVkwSsXU.mp3")
        assert bar.track_id_of_filename(bar.WATCH_URL + "12rsVkwSsXU") == "12rsVkwSsXU"
        assert bar.clean_local_path(tracks[0]["path"]) == tracks[0]["path"]
        assert bar.clean_local_path("relative.mp3") == ""
        assert bar.clean_local_path(str(root / "alpha" / "notes.txt")) == ""
        assert bar.clean_local_path(str(root / ("a" * 5000 + ".mp3"))) == ""
        assert bar.clean_local_path("/tmp/a\nb.mp3") == ""

        sig = bar.local_signature(root)
        bar.write_private(bar.LOCAL_LIBRARY, json.dumps(
            {"v": 1, "signature": sig, "scannedAt": 123, "tracks": tracks}))
        cache = bar.read_local_cache()
        assert cache["tracks"] == tracks and cache["scannedAt"] == 123
        assert bar.find_local_track(bar.local_id(str(root / "Zed.mp3"))) == tracks[1]
        assert bar.find_local_track("local-0000000000000000") is None

        # A cache file can't point outside ~/Music or smuggle control characters.
        bar.write_private(bar.LOCAL_LIBRARY, json.dumps(
            {"signature": "old", "scannedAt": "bad", "tracks": [
                {"path": str(root / "Zed.mp3"), "title": "Zed\nTitle"},
                {"path": str(Path(tmp, "outside.mp3"))},
                {"path": "relative.mp3"},
                {"path": str(root / "alpha" / "notes.txt")},
                "nope"]}))
        cache = bar.read_local_cache()
        assert [t["title"] for t in cache["tracks"]] == ["Zed Title"]
        assert cache["signature"] == "old" and cache["scannedAt"] == 0

        # Adding a file changes the directory signature, without reading audio.
        (root / "New.m4a").write_text("x")
        assert bar.local_signature(root) != sig
    finally:
        if old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = old_home
        bar.LOCAL_LIBRARY = old_library

# Local playback, queueing and session restore, with a stand-in for mpv.
class FakeMpv:
    def __init__(self):
        self.items, self.pos = [], 0
        self.props = {"pause": True, "time-pos": 0, "duration": 100}
    def get(self, name, default=None):
        if name == "playlist":
            return [{"filename": item["filename"], "current": i == self.pos}
                    for i, item in enumerate(self.items)]
        if name == "idle-active":
            return not self.items
        if name == "playlist-pos":
            return self.pos
        return self.props.get(name, default)
    def set(self, name, value):
        if name == "playlist-pos":
            self.pos = value
        else:
            self.props[name] = value
    def command(self, name, *args):
        if name == "loadfile":
            filename, mode = args[0], args[1]
            item = {"filename": filename}
            if mode == "replace":
                self.items, self.pos = [item], 0
            elif mode == "append-play":
                self.items.append(item)
                self.pos = len(self.items) - 1
            elif mode == "insert-next":
                self.items.insert(self.pos + 1, item)
            elif mode == "append":
                self.items.append(item)
        elif name == "playlist-next":
            self.pos = min(self.pos + 1, len(self.items) - 1)
        elif name == "playlist-play-index":
            self.pos = args[0]


with tempfile.TemporaryDirectory() as tmp:
    old_home, old_state = os.environ.get("HOME"), bar.STATE_FILE
    old_session, old_library = bar.SESSION_FILE, bar.LOCAL_LIBRARY
    os.environ["HOME"] = tmp
    bar.STATE_FILE = Path(tmp, "state/ytm-bar/state.json")
    bar.SESSION_FILE = bar.STATE_FILE.parent / "session.json"
    bar.LOCAL_LIBRARY = bar.STATE_FILE.parent / "local-library.json"
    try:
        root = Path(tmp, "Music")
        root.mkdir()
        one, two = root / "One.mp3", root / "Two.flac"
        one.write_text("x")
        two.write_text("x")

        def attach(player):
            fake = FakeMpv()
            player.mpv = fake
            player.player = lambda start=True: fake
            return fake

        player = bar.Player()
        rows = player.localscan([])["tracks"]
        id1, id2 = rows[0]["id"], rows[1]["id"]
        assert [row["title"] for row in rows] == ["One", "Two"]
        fake = attach(player)
        player.playlocal([id1])
        assert [item["filename"] for item in fake.items] == [str(one)]
        assert fake.get("pause") is False
        assert player.current()[0]["videoId"] == id1 and player.song([])["local"] is True
        for call in (lambda: player.lyrics([]), lambda: player.rate("LIKE")):
            try:
                call()
                raise AssertionError("local file should not be rated or sent for lyrics")
            except bar.ApiError as e:
                assert "local" in str(e).lower()

        player.addlocal([id2])
        assert [item["filename"] for item in fake.items] == [str(one), str(two)]
        queue = player.queue([])["queue"]
        assert [row["title"] for row in queue] == ["One", "Two"]
        assert queue[1]["artist"] == "Local file"
        player.next([])
        assert player.current()[0]["videoId"] == id2
        try:
            player.next([])  # the last local file: there is no radio to fetch
            raise AssertionError("next on the last local file should stop at the end")
        except bar.ApiError as e:
            assert "end of the queue" in str(e)
        fake.props["time-pos"] = 42.3
        player.save_session()
        session = json.loads(bar.SESSION_FILE.read_text())
        assert session["queue"] == [id1, id2] and session["index"] == 1
        assert session["position"] == 42.3
        assert session["tracks"][id2]["local"] is True and session["tracks"][id2]["path"] == str(two)

        restored = bar.Player()
        fake2 = attach(restored)
        restored.restore_session()
        assert [item["filename"] for item in fake2.items] == [str(one), str(two)]
        assert fake2.pos == 1 and fake2.get("pause") is True
        assert restored.current()[0]["videoId"] == id2
        assert restored._resuming == (id2, 42.3)

        # A local file gone from disk is skipped when the queue comes back.
        two.unlink()
        skipped = bar.Player()
        fake3 = attach(skipped)
        skipped.restore_session()
        assert [item["filename"] for item in fake3.items] == [str(one)]
        assert fake3.pos == 0 and fake3.get("pause") is True
        assert skipped.current()[0]["videoId"] == id1 and skipped._resuming is None
    finally:
        if old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = old_home
        bar.STATE_FILE, bar.SESSION_FILE, bar.LOCAL_LIBRARY = old_state, old_session, old_library

# write_private: a new file and folder only this user can open, whatever the umask.
with tempfile.TemporaryDirectory() as tmp:
    old = os.umask(0o022)
    try:
        bar.write_private(Path(tmp, "new/session.json"), "{}")
    finally:
        os.umask(old)
    assert os.stat(Path(tmp, "new")).st_mode & 0o777 == 0o700
    assert os.stat(Path(tmp, "new/session.json")).st_mode & 0o777 == 0o600
    assert os.listdir(Path(tmp, "new")) == ["session.json"]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


with tempfile.TemporaryDirectory() as home:
    port = free_port()
    env = {**os.environ, "HOME": home, "YTM_BAR_PORT": str(port),
           "XDG_STATE_HOME": home + "/state", "XDG_RUNTIME_DIR": home}

    def cli(*args):
        out = subprocess.run([CLI, *args], capture_output=True, text=True, env=env)
        return out.returncode, json.loads(out.stdout)

    # Nothing listens yet.
    code, result = cli("next")
    assert code == 1 and result["code"] == "offline"
    assert cli("seek", "soon")[1]["error"] == "Usage: ytm-bar seek NUMBER"
    assert cli("search", " ")[1]["error"] == bar.USAGE["search"]
    assert cli("search", "x", "--filter", "podcasts")[1]["error"] == bar.USAGE["search"]
    assert cli("open", "song", "x")[1]["error"] == bar.USAGE["open"]
    assert cli("playall", "album")[1]["error"] == bar.USAGE["playall"]
    assert cli("play")[1]["error"] == "Usage: ytm-bar play VIDEO_ID"
    assert cli("playlocal")[1]["error"] == "Usage: ytm-bar playlocal ID"
    assert cli("addlocal")[1]["error"] == "Usage: ytm-bar addlocal ID"
    assert cli("dance")[1]["code"] == "failed"

    # What an older version left with umask 022: readable by other accounts.
    state_dir = Path(home, "state/ytm-bar")
    state_dir.mkdir(parents=True, mode=0o755)
    os.chmod(state_dir, 0o755)
    for name in ("state.json", "session.json"):
        Path(state_dir, name).write_text("{}")
        os.chmod(state_dir / name, 0o644)

    def mode(path):
        return os.stat(path).st_mode & 0o777

    # An expired login, and the token 1.0.1 and older kept in ~/.config/ytm-bar.
    config_dir = Path(home, ".config/ytm-bar")
    config_dir.mkdir(parents=True)
    Path(config_dir, "browser.expired").write_text("{}")
    Path(config_dir, "token").write_text("old")

    # The service, with nothing playing (mpv only starts on first play).
    daemon = subprocess.Popen([CLI, "daemon"], env=env, umask=0o022)
    try:
        for _ in range(50):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                    break
            except OSError:
                time.sleep(0.1)

        def get(headers):
            req = urllib.request.Request(f"http://127.0.0.1:{port}/song", headers=headers)
            try:
                with urllib.request.urlopen(req) as resp:
                    return resp.status
            except urllib.error.HTTPError as e:
                return e.code

        token_file = os.path.join(home, "ytm-bar", "token")
        assert mode(token_file) == 0o600
        # Recent searches and the queue are closed up when the service starts.
        assert mode(state_dir) == 0o700
        assert mode(state_dir / "state.json") == 0o600 and mode(state_dir / "session.json") == 0o600
        assert not Path(config_dir, "token").exists()
        token = open(token_file).read()
        assert get({bar.HEADER: token}) == 204
        assert get({}) == 403  # a web page can't send the header
        assert get({bar.HEADER: "1"}) == 403  # another account can't read the secret
        assert get({bar.HEADER: token, "Host": "evil.example:80"}) == 403  # DNS rebinding

        # Bad sizes and bodies get an answer; the service carries on.
        def post(body, length=None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.putrequest("POST", "/sleep")
            conn.putheader(bar.HEADER, token)
            conn.putheader("Content-Length", str(len(body) if length is None else length))
            conn.endheaders(body)
            resp = conn.getresponse()
            return resp.status, json.loads(resp.read())
        assert post(b"[1]") == (200, {"ok": False, "code": "failed", "error": 'Bad request: expected {"args": [...]}'})
        assert post(b'{"args": "30"}')[1]["error"] == 'Bad request: expected {"args": [...]}'
        assert post(b'{"args": ["1e400"]}')[1]["ok"] is False
        assert post(b"{}", length=-1)[0] == 413
        assert post(b"{}", length=bar.MAX_BODY + 1)[0] == 413
        assert get({bar.HEADER: token}) == 204

        # Only this user's programs: another account's listener is sent nothing,
        # and the service closes another account's connections unread.
        bar.PORT = port
        assert bar.port_owner() == "me"
        real_getuid = os.getuid
        os.getuid = lambda: real_getuid() + 1
        try:
            assert bar.port_owner() == "other"
            try:
                bar.request("GET", "/song")
                raise AssertionError("sent a request to another account's program")
            except bar.ApiError as e:
                assert e.code == "taken"
            with socket.create_connection(("127.0.0.1", port)) as conn:
                assert not bar.peer_is_me(conn.getsockname()[1])
        finally:
            os.getuid = real_getuid
        with socket.create_connection(("127.0.0.1", port)) as conn:
            assert bar.peer_is_me(conn.getsockname()[1])
        bar.PORT = int(os.environ.get("YTM_BAR_PORT", "26539"))

        # Same version as the files on disk: `start` leaves it running.
        assert cli("state")[1]["version"] == bar.VERSION == json.loads(Path(CLI).parent.parent.joinpath("manifest.json").read_text())["version"]
        assert cli("start")[0] == 0 and daemon.poll() is None

        assert cli("song") == (0, {"ok": True, "song": None})
        code, state = cli("state")
        assert code == 0 and state["queue"] == [] and state["loggedIn"] is False
        assert cli("toggle") == (0, {"ok": True})  # nothing loaded: a no-op
        assert cli("account") == (0, {"ok": True, "loggedIn": False, "name": "", "photo": ""})
        assert cli("library")[1]["code"] == "unauthorized"
        assert cli("repeat") == (0, {"ok": True}) and cli("state")[1]["repeat"] == "ALL"
        assert cli("volume", "250") == (0, {"ok": True}) and cli("state")[1]["volume"] == 100
        assert json.loads(Path(home, "state/ytm-bar/state.json").read_text()) == {"volume": 100, "eq": "flat", "boost": False, "autoPause": True, "lrclib": False, "view": "large", "recent": []}

        # LRCLIB (a third party) is off until turned on; the choice is kept.
        assert cli("state")[1]["lrclib"] is False
        assert cli("lrclib") == (0, {"ok": True, "lrclib": True}) and cli("state")[1]["lrclib"] is True
        assert json.loads(Path(home, "state/ytm-bar/state.json").read_text())["lrclib"] is True
        assert cli("lrclib")[1]["lrclib"] is False

        # Recent searches: newest first, no repeats (ignoring case), kept in state.json.
        assert cli("recentadd", "daft", "punk")[1]["recent"] == ["daft punk"]
        assert cli("recentadd", "Nepathya")[1]["recent"] == ["Nepathya", "daft punk"]
        assert cli("recentadd", "DAFT PUNK")[1]["recent"] == ["DAFT PUNK", "Nepathya"]
        assert json.loads(Path(home, "state/ytm-bar/state.json").read_text())["recent"] == ["DAFT PUNK", "Nepathya"]
        assert mode(state_dir / "state.json") == 0o600  # rewritten private, despite umask 022
        assert sorted(f.name for f in state_dir.iterdir()) == ["session.json", "state.json"]  # no temp files left
        assert cli("recentclear") == (0, {"ok": True, "recent": []})
        assert cli("recentadd")[1]["code"] == "failed"
        assert cli("open", "mood")[1]["code"] == "failed" and cli("playall", "mood", "x")[1]["code"] == "failed"

        # Local files: local shows the cache, localscan rescans only when changed.
        assert cli("local") == (0, {"ok": True, "tracks": [], "scannedAt": 0, "root": "~/Music"})
        music = Path(home, "Music")
        (music / "Set").mkdir(parents=True)
        (music / "One.mp3").write_text("x")
        (music / "Set" / "Two.opus").write_text("x")
        code, found = cli("localscan")
        assert code == 0 and found["ok"] and found["changed"] is True
        assert [t["title"] for t in found["tracks"]] == ["One", "Two"]
        assert [t["subtitle"] for t in found["tracks"]] == ["Local file", "Local file · Set"]
        assert found["scannedAt"] > 0 and found["root"] == "~/Music" and len(found["tracks"]) == 2
        library_file = state_dir / "local-library.json"
        assert mode(library_file) == 0o600
        assert cli("local") == (0, {"ok": True, "tracks": found["tracks"],
                                     "scannedAt": found["scannedAt"], "root": "~/Music"})
        code, again = cli("localscan")
        assert code == 0 and again["changed"] is False and again["tracks"] == found["tracks"]
        (music / "Three.flac").write_text("x")
        code, more = cli("localscan")
        assert code == 0 and more["changed"] is True
        assert [t["title"] for t in more["tracks"]] == ["One", "Three", "Two"]
        assert cli("playlocal", "local-0000000000000000")[1] == {
            "ok": False, "code": "failed", "error": "That local song isn't in ~/Music any more"}
        assert cli("addlocal", "../../etc/x.mp3")[1]["code"] == "failed"
        assert not Path(home, "ytm-bar/mpv.sock").exists()

        # Boost raises the limit to 150; turning it off brings the volume back to 100.
        assert cli("boost") == (0, {"ok": True})
        assert cli("volume", "140") == (0, {"ok": True}) and cli("state")[1]["volume"] == 140
        assert cli("state")[1]["maxVolume"] == 150
        cli("boost")
        assert cli("state")[1]["volume"] == 100 and cli("state")[1]["boost"] is False

        assert cli("eq", "Bass") == (0, {"ok": True}) and cli("state")[1]["eq"] == "bass"
        assert cli("eq", "disco")[1]["error"] == bar.USAGE["eq"]
        assert json.loads(Path(home, "state/ytm-bar/state.json").read_text())["eq"] == "bass"

        # View size: large until set, kept in state.json.
        assert cli("state")[1]["view"] == "large"
        assert cli("view", "Compact") == (0, {"ok": True}) and cli("state")[1]["view"] == "compact"
        assert cli("view", "tiny")[1]["error"] == bar.USAGE["view"]
        assert json.loads(Path(home, "state/ytm-bar/state.json").read_text())["view"] == "compact"

        assert cli("sleep", "30") == (0, {"ok": True})
        assert cli("state")[1]["sleep"] == {"mode": "min", "left": 1800, "minutes": 30}
        cli("sleep", "end")
        assert cli("state")[1]["sleep"] == {"mode": "end"}
        cli("sleep", "off")
        assert cli("state")[1]["sleep"] is None
        assert cli("sleep", "soon")[1]["error"] == bar.USAGE["sleep"]

        assert cli("mute") == (0, {"ok": True}) and cli("state")[1]["muted"] is True
        assert cli("remove", "3")[1]["error"] == "That song isn't in the queue any more"
        assert cli("move", "3")[1]["error"] == bar.USAGE["move"]
        assert not Path(home, "ytm-bar/mpv.sock").exists()

        assert cli("logout") == (0, {"ok": True, "loggedIn": False})
        assert not Path(config_dir, "browser.expired").exists()  # an expired login is forgotten too

        # An update: `start` stops the older service on the port (here one started
        # without systemd, so with SIGTERM), which saves and exits cleanly.
        bar.PORT = port
        assert bar.listener_pid() == daemon.pid
        bar.stop_old_service()
        assert daemon.wait(5) == 0 and bar.port_owner() is None
        bar.PORT = int(os.environ.get("YTM_BAR_PORT", "26539"))
    finally:
        daemon.terminate()
        daemon.wait(5)
    assert not os.path.exists(token_file)  # a stopped service leaves no secret behind

# ytm-tui: input parsing and fitting text into cells.
spec = spec_from_loader("ytm_tui", SourceFileLoader("ytm_tui", str(Path(CLI).parent / "ytm-tui")))
tui = module_from_spec(spec)
spec.loader.exec_module(tui)
assert len(tui.TABS) == 5 and tui.TABS[-1] == ("local", "Local")
assert tui.read_keys("a\r\x1b[A\x1b\x7f\t\x1b[Z") == ["a", "enter", "up", "esc", "backspace", "tab", "shift-tab"]
assert tui.read_keys("\x1b[<0;20;2M\x1b[<65;3;4M") == [("mouse", 0, 19, 1, True), ("mouse", 65, 2, 3, True)]
assert tui.text_width("夜に駆ける") == 10 and tui.clip("夜に駆ける", 6) == "夜に…"
assert tui.clip("Short", 10) == "Short" and tui.clip("A long title", 6) == "A lon…"
canvas = tui.Canvas(6, 1)
canvas.put(0, 0, "ab夜cdef", fg=tui.WHITE)
assert canvas.chars[0] == ["a", "b", "夜", "", "c", "d"]
canvas = tui.Canvas(6, 1)
canvas.put(0, 0, "a\x1b]52;c;eA==\x07b")  # an escape sequence in a title stays text
assert "\x1b" not in "".join(canvas.chars[0]) and "\x07" not in "".join(canvas.chars[0])
assert tui.clock(185) == "3:05" and tui.white(0) == tui.BASE

print("ok")
