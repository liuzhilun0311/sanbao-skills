"""Loopback-only audition UI bundled with sanbao-audio-gen."""

import argparse
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser


ROOT = Path(__file__).resolve().parents[1]
BRIDGE_ROOT = ROOT.parent
sys.path.insert(0, str(BRIDGE_ROOT / "scripts"))
import voice_bridge as bridge
import voice_library as library
import model_parameters as model_inputs
from sample_management import manage, ordered_records

SERVER_VERSION = 5
BUILD_ID = hashlib.sha256(b"".join(path.read_bytes() for path in (
    Path(__file__), ROOT / "assets" / "app.js", ROOT / "assets" / "index.html",
    BRIDGE_ROOT / "scripts" / "voice_bridge.py", BRIDGE_ROOT / "scripts" / "voice_library.py",
    BRIDGE_ROOT / "scripts" / "model_parameters.py",
))).hexdigest()


def data_root():
    return Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "data" / "voice-library"


def validate_preferences(value, recover=False):
    if (not isinstance(value, dict) or value.get("version") != 1
            or set(value) - {"version", "current", "drafts", "revision"}
            or not isinstance(value.get("drafts"), dict)):
        raise bridge.BridgeError("Invalid library preferences.")
    result = {"version": 1, "current": value.get("current"), "drafts": {}}
    if not isinstance(result["current"], str) or result["current"] not in library.PROVIDERS:
        if not recover:
            raise bridge.BridgeError("Invalid current platform.")
        result["current"] = next(iter(library.PROVIDERS))
    if "revision" in value:
        revision = value["revision"]
        if type(revision) is not int or not 0 <= revision <= 9007199254740991:
            if not recover:
                raise bridge.BridgeError("Invalid preference revision.")
        else:
            result["revision"] = revision
    allowed = {"provider", "voice", "speed", "pause_after", "text", "instructions",
               "take", "vocal_position", "model_params", "input_mode", *library.GROUPS}
    for provider, draft in value["drafts"].items():
        if provider not in library.PROVIDERS or not isinstance(draft, dict) or not isinstance(draft.get("form"), dict):
            if recover:
                continue
            raise bridge.BridgeError("Invalid platform draft.")
        if not recover and (set(draft) != {"form", "voiceSearch", "sampleSearch"}
                            or set(draft["form"]) - allowed):
            raise bridge.BridgeError("Unsupported draft fields.")
        catalogue = library.catalog(bridge, provider)
        form = {"provider": provider}
        for key, item in draft["form"].items():
            try:
                if key not in allowed:
                    raise bridge.BridgeError("Unsupported preference field.")
                if key in ("speed", "pause_after"):
                    if not isinstance(item, (int, float)) or isinstance(item, bool):
                        raise bridge.BridgeError("Preference must be numeric.")
                    bridge.finite_number(item, key, .5 if key == "speed" else 0,
                                         2 if key == "speed" else 60)
                elif key == "model_params":
                    model_inputs.validate(provider, catalogue["model"], item, bridge)
                else:
                    if not isinstance(item, str) or len(item) > (2000 if key == "text" else 1000):
                        raise bridge.BridgeError("Invalid preference text.")
                    if key == "provider" and item != provider:
                        raise bridge.BridgeError("Mismatched platform.")
                    if key == "voice" and item and not any(v["id"] == item for v in catalogue["voices"]):
                        raise bridge.BridgeError("Unavailable voice.")
                    if key in library.GROUPS and item and not any(
                            option["tag"] == item for option in catalogue["controls"].get(key, [])):
                        raise bridge.BridgeError("Unavailable expression tag.")
                    if key == "input_mode" and item not in ("text", "ssml"):
                        raise bridge.BridgeError("Invalid input mode.")
                    if key == "vocal_position" and item not in ("start", "end"):
                        raise bridge.BridgeError("Invalid vocal position.")
                    if key == "take" and not re.fullmatch(r"[1-9][0-9]{0,3}", item):
                        raise bridge.BridgeError("Invalid cache version.")
                form[key] = item
            except (bridge.BridgeError, ValueError, TypeError):
                if not recover:
                    raise bridge.BridgeError(f"Invalid saved field: {key}") from None
        clean = {"form": form}
        for key in ("voiceSearch", "sampleSearch"):
            item = draft.get(key, "")
            if not isinstance(item, str) or len(item) > 1000:
                if not recover:
                    raise bridge.BridgeError("Invalid search text.")
                item = ""
            clean[key] = item
        result["drafts"][provider] = clean
    return result


def read_preferences():
    try:
        return validate_preferences(bridge.read_json(data_root() / "preferences.json"), recover=True)
    except (OSError, ValueError, TypeError, bridge.BridgeError):
        return None


def preview_args(payload, root, dry_run=False):
    allowed = {"provider", "voice", "speed", "pause_after", "text", "instructions", "take", "vocal_position",
               "model_params", "input_mode", *library.GROUPS}
    if not isinstance(payload, dict) or set(payload) - allowed:
        raise bridge.BridgeError("Unsupported preview fields.")
    if payload.get("provider", "doubao") not in library.PROVIDERS:
        raise bridge.BridgeError("Unknown preview platform.")
    if payload.get("vocal_position", "end") not in ("start", "end"):
        raise bridge.BridgeError("Invalid vocal position.")
    values = ["preview", "--library", str(root)]
    for key, value in payload.items():
        if key == "model_params":
            if not isinstance(value, dict):
                raise bridge.BridgeError("model_params must be an object.")
            value = json.dumps(value, ensure_ascii=False)
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise bridge.BridgeError("Preview values must be text or numbers.")
        if len(str(value)) > 2000:
            raise bridge.BridgeError("Preview field is too long.")
        # Equals form prevents user text beginning with '--' becoming an option.
        values.append(f"--{key.replace('_', '-')}={value}")
    if dry_run:
        values.append("--dry-run")
    try:
        return bridge.parser().parse_args(values)
    except SystemExit:
        raise bridge.BridgeError("Invalid preview options.") from None


class App(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port=0, root=None, token=None):
        self.token = token or secrets.token_urlsafe(32)
        self.library_root = root or library.library_path(argparse.Namespace(library=None))
        self.generation_lock = threading.Lock()
        self.preference_lock = threading.Lock()
        super().__init__(("127.0.0.1", port), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self, code, body, kind="application/json; charset=utf-8", extra=None):
        data = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8") if isinstance(body, dict) else body
        self.send_response(code)
        for key, value in {
            "Content-Type": kind, "Content-Length": str(len(data)), "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; media-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            **(extra or {}),
        }.items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def allowed(self, require_token=True):
        if self.headers.get("Host") != urllib.parse.urlsplit(self.server.origin).netloc:
            self.send(403, {"error": "Invalid local host."})
            return False
        origin = self.headers.get("Origin")
        if origin and origin != self.server.origin:
            self.send(403, {"error": "Cross-origin requests are not allowed."})
            return False
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        supplied = self.headers.get("X-Session-Token", "") or query.get("token", [""])[0]
        if require_token and not hmac.compare_digest(supplied, self.server.token):
            self.send(403, {"error": "Open the voice library through the sanbao-audio-gen skill."})
            return False
        return True

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if not self.allowed(require_token=path not in ("/", "/app.js")):
            return
        try:
            if path in ("/", "/app.js"):
                file = ROOT / "assets" / ("index.html" if path == "/" else "app.js")
                data = file.read_bytes()
                if path == "/":
                    data = data.replace(b"</head>", (
                        f'<meta name="voice-library-session" content="{self.server.token}"></head>'
                    ).encode("ascii"))
                self.send(200, data, "text/html; charset=utf-8" if path == "/" else "text/javascript; charset=utf-8")
            elif path == "/api/health":
                self.send(200, {"app": "voice-library", "version": SERVER_VERSION, "build": BUILD_ID,
                                "skillRoot": str(BRIDGE_ROOT), "sampleLibrary": str(self.server.library_root),
                                "generating": self.server.generation_lock.locked()})
            elif path == "/api/catalog":
                status = bridge.status()["providers"]
                providers = []
                for key, definition in library.PROVIDERS.items():
                    data = library.catalog(bridge, key)
                    settings = status[key]
                    providers.append({
                        "id": key, "name": definition["name"], **data,
                        "defaultVoice": settings["voice"],
                        "credentialAvailable": settings["credentialAvailable"],
                        "modelMatches": settings["model"] == data["model"],
                        "workspaceAvailable": key != "bailian" or bool(bridge.settings_for(key).get("workspace")),
                        "inlineTags": definition["inlineTags"],
                        "modelInputs": model_inputs.schema(key),
                    })
                self.send(200, {"providers": providers, "sampleText": library.SAMPLE_TEXT})
            elif path == "/api/samples":
                self.send(200, {"samples": ordered_records(self.server.library_root, bridge, library),
                                "library": str(self.server.library_root)})
            elif path == "/api/preferences":
                self.send(200, {"preferences": read_preferences()})
            elif re.fullmatch(r"/audio/[a-f0-9]{64}/(audio\.wav|provider-audio\.(wav|pcm|mp3|ogg|opus))", path):
                fingerprint = path.split("/")[2]
                folder = self.server.library_root / fingerprint
                record = library.cached_record(folder, fingerprint, bridge)
                filename = path.rsplit("/", 1)[1]
                if not record or (filename != "audio.wav" and filename != record.get("providerAudio", {}).get("file")):
                    self.send(404, {"error": "Sample not found."})
                    return
                kind = {"wav":"audio/wav", "mp3":"audio/mpeg", "ogg":"audio/ogg", "opus":"audio/ogg", "pcm":"application/octet-stream"}[filename.rsplit(".",1)[1]]
                self.send(200, (folder / filename).read_bytes(), kind,
                          {"Content-Disposition": f'inline; filename="{filename}"'})
            else:
                self.send(404, {"error": "Not found."})
        except Exception:
            self.send(500, {"error": "Cannot read local library files. Check the saved catalogue or samples."})

    def do_POST(self):
        # Consume bounded request bodies so rejected POSTs receive a complete
        # HTTP response instead of a reset when Windows closes the socket.
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send(400, {"error": "Invalid request size."})
            return
        if not 0 < length <= 128000:
            self.send(413, {"error": "Invalid request size."})
            return
        raw = self.rfile.read(length)
        if not self.allowed():
            return
        path = urllib.parse.urlsplit(self.path).path
        if path not in ("/api/check", "/api/preview", "/api/preferences", "/api/samples/move", "/api/samples/delete"):
            self.send(404, {"error": "Not found."})
            return
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            self.send(415, {"error": "JSON is required."})
            return
        try:
            if not 0 < length <= (128000 if path == "/api/preferences" else 16000):
                self.send(413, {"error": "Invalid request size."})
                return
            payload = json.loads(raw)
            if path == "/api/preferences":
                value = validate_preferences(payload)
                with self.server.preference_lock:
                    previous = read_preferences() or {}
                    saved = not previous or value.get("revision", 0) >= previous.get("revision", 0)
                    if saved:
                        bridge.atomic_json(data_root() / "preferences.json", value)
                self.send(200, {"saved": saved})
                return
            if path.startswith("/api/samples/"):
                if not self.server.generation_lock.acquire(blocking=False):
                    self.send(409, {"error": "A sample is generating. Wait before managing records."})
                    return
                try:
                    result = manage(self.server.library_root, payload, path.rsplit("/", 1)[1], bridge, library)
                finally:
                    self.server.generation_lock.release()
                self.send(200, result)
                return
            args = preview_args(payload, self.server.library_root, dry_run=path == "/api/check")
            if args.dry_run:
                result = library.preview(args, bridge)
            else:
                if not self.server.generation_lock.acquire(blocking=False):
                    self.send(409, {"error": "A sample is generating. Wait before requesting another."})
                    return
                try:
                    result = library.preview(args, bridge)
                finally:
                    self.server.generation_lock.release()
            self.send(200, result)
        except bridge.BridgeError as error:
            self.send(400, {"error": str(error)})
        except Exception:
            self.send(400, {"error": "Preview failed. Check local settings and files; no automatic paid retry was made."})


def serve(port, root):
    state_path = data_root() / "server.json"
    app = App(port, root)
    bridge.atomic_json(state_path, {"port": app.server_port, "token": app.token, "pid": os.getpid()})
    try:
        app.serve_forever()
    finally:
        app.server_close()
        if state_path.exists() and bridge.read_json(state_path).get("pid") == os.getpid():
            state_path.unlink()


def running_url(root=None):
    state_path = data_root() / "server.json"
    try:
        state = bridge.read_json(state_path)
        port = int(state["port"])
        if not 1 <= port <= 65535 or not re.fullmatch(r"[A-Za-z0-9_-]{30,80}", state["token"]):
            return None
        origin = f"http://127.0.0.1:{port}"
        request = urllib.request.Request(origin + "/api/health", headers={"X-Session-Token": state["token"]})
        with urllib.request.urlopen(request, timeout=1) as response:
            health = json.load(response)
            expected_root = root or library.library_path(argparse.Namespace(library=None))
            if (health.get("app") == "voice-library" and health.get("version") == SERVER_VERSION
                    and health.get("build") == BUILD_ID and health.get("skillRoot") == str(BRIDGE_ROOT)
                    and health.get("sampleLibrary") == str(expected_root)):
                return origin + "/"
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--library")
    args = parser.parse_args()
    root = Path(args.library).resolve() if args.library else None
    if args.serve:
        serve(args.port, root)
        return
    url = running_url(root)
    if not url:
        folder = data_root()
        folder.mkdir(parents=True, exist_ok=True)
        python = Path(sys.executable)
        if os.name == "nt" and python.with_name("pythonw.exe").exists():
            python = python.with_name("pythonw.exe")
        command = [str(python), "-X", "utf8", "-B", str(Path(__file__).resolve()), "--serve", "--port", str(args.port)]
        if root:
            command += ["--library", str(root)]
        with (folder / "server.log").open("ab") as log:
            subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                             creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                             start_new_session=os.name != "nt")
        for _ in range(60):
            url = running_url(root)
            if url:
                break
            time.sleep(0.1)
    if not url:
        raise SystemExit("Voice Library did not start. Check its local server.log.")
    if args.open:
        webbrowser.open(url)
    print(json.dumps({"url": url, "sampleLibrary": str(root or library.library_path(argparse.Namespace(library=None))),
                      "networkRequestsMade": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
