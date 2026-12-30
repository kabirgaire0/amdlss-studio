"""FrameLift local-only web server. Run with Python 3.10+."""
import argparse
import contextlib
import http.client
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid
import webbrowser
import radeon
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from media import ROOT, HIDDEN, MediaError, has_nr, has_amf, inspect, models, render, settings

PUBLIC = ROOT / "public"
TYPES = {".png":"image/png", ".jpg":"image/jpeg", ".webp":"image/webp", ".mp4":"video/mp4",
         ".webm":"video/webm", ".html":"text/html", ".css":"text/css", ".js":"text/javascript", ".svg":"image/svg+xml"}
ASSETS = {"/": "index.html", "/style.css": "style.css", "/studio.js": "studio.js", "/mark.svg":"mark.svg"}
SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".mp4", ".m4v", ".webm", ".mkv", ".mov", ".avi"}


def mounted_path(root, raw):
    """Map only relative paths or /inputs/... into the shared media directory."""
    if not isinstance(raw,str):
        raise MediaError("Choose a file in the inputs folder.")
    name=raw.strip().strip('"').replace("\\","/")
    if name=="/inputs":
        name=""
    elif name.startswith("/inputs/"):
        name=name[len("/inputs/"):]
    if (name.startswith("/") or ":" in name or ".." in name.split("/")
            or any(ord(c)<32 for c in name)):
        raise MediaError("Use a path relative to the shared inputs folder, such as videos/clip.mp4.")
    path=root/name
    try:
        actual=path.resolve(strict=True)
        if actual==path and actual.is_relative_to(root):
            return actual
    except (OSError,ValueError,RuntimeError):
        pass
    raise MediaError("Can't find that entry in the shared inputs folder.")


def input_listing(root, body):
    folder=mounted_path(root, body.get("folder",""))
    offset=body.get("offset",0)
    if type(offset) is not int or offset<0 or not folder.is_dir():
        raise MediaError("Choose a valid inputs folder.")
    entries=[]
    try:
        with os.scandir(folder) as children:
            for item in children:
                if item.name.startswith(".") or item.is_symlink():
                    continue
                directory=item.is_dir(follow_symlinks=False)
                if directory or (item.is_file(follow_symlinks=False) and Path(item.name).suffix.lower() in SUFFIXES):
                    entries.append({"name":item.name,"directory":directory})
    except OSError as exc:
        raise MediaError("Cannot read inputs. Check the Docker folder permissions.") from exc
    entries.sort(key=lambda item:(not item["directory"],item["name"].casefold()))
    return {"entries":entries[offset:offset+100],"more":len(entries)>offset+100}


def local_path(raw, root=None):
    if not isinstance(raw,str) or not raw.strip():
        raise MediaError("Enter a full local file path.")
    raw=raw.strip().strip('"')
    if root is not None:
        path=mounted_path(root,raw)
        if path.suffix.lower() in SUFFIXES and path.is_file() and path.stat().st_size:
            return path
        raise MediaError("Select a supported media file in the shared inputs folder.")
    path=Path(raw)
    if (not path.is_absolute() or raw.startswith(("\\\\","//")) or ":" in raw[len(path.drive):]
            or any(ord(c)<32 for c in raw) or path.suffix.lower() not in SUFFIXES):
        raise MediaError("Choose a supported image or video on a local drive using its full path.")
    try:
        path=path.resolve(strict=True)
        if (path.is_file() and path.suffix.lower() in SUFFIXES and not str(path).startswith("\\\\")
                and path.stat().st_size):
            return path
    except (ValueError,RuntimeError,OSError):
        pass
    raise MediaError("Can't open that media file. Check the path and that the drive is available.")


def pick_file():
    # A separate process gives Tk its own main thread. Only the server sees the selected path.
    from tkinter import Tk, filedialog
    window=Tk()
    window.withdraw()
    window.attributes("-topmost",True)
    try:
        selected=filedialog.askopenfilename(parent=window,title="Open media in FrameLift",
                                             filetypes=[("Images and videos"," ".join("*"+s for s in sorted(SUFFIXES)))])
        print(json.dumps(selected))
    finally:
        window.destroy()


def save_export(status, out):
    folder=ROOT/"exports"
    folder.mkdir(exist_ok=True)
    if folder.resolve()!=folder:
        raise MediaError("The exports directory must be inside the project.")
    stem=re.sub(r'[<>:"/\\|?*\x00-\x1f]',"_",Path(status["source"]["name"]).stem)[:80]
    target=folder/f'{stem}-{status["settings"]["scale"]}x-{status["id"][:8]}{out.suffix}'
    try:
        try:
            # Both locations are on the same drive. A hard link survives session
            # cleanup and avoids an extra full copy of a potentially huge export.
            os.link(out,target)
        except FileExistsError:
            raise
        except OSError:
            # Some removable or virtual drives lack hard link support.
            with out.open("rb") as src, target.open("xb") as dest:
                try:
                    shutil.copyfileobj(src,dest,1024*1024)
                    dest.flush()
                except OSError:
                    dest.close()
                    target.unlink(missing_ok=True)
                    raise
    except FileExistsError as exc:
        raise MediaError("This export is already saved under exports/"+target.name) from exc
    return str(target)


class Studio(ThreadingHTTPServer):
    request_queue_size = 32

    def __init__(self, port, directory, *, inputs=None, bind="127.0.0.1", helper=False):
        self.directory = Path(directory)
        self.inputs = inputs.resolve(strict=True) if inputs is not None else None
        self.helper = self.directory.parent if helper else None
        self.sources, self.jobs = {}, {}
        self.local_files = {}
        self.picker = threading.Lock()
        self.lock = threading.RLock()
        self.imports = threading.BoundedSemaphore(2)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.amf = has_amf()
        self.add_source(PUBLIC / "alpine.png", "Alpine Drive.png", "sample")
        super().__init__((bind, port), Handler)

    def add_source(self, path, name, uid, *, local=False):
        src = dict(id=uid, name=name, local=local, **inspect(path))
        poster = self.directory / (uid + ".webp")
        try:
            render(path, src, {}, poster, preview=True, original=True)
        except Exception:
            poster.unlink(missing_ok=True)
            raise
        with self.lock:
            if local:
                self.local_files[uid]=(path.stat().st_mtime_ns,src["bytes"])
            self.sources[uid] = (src, path, poster, time.monotonic())
        return src

    def schedule(self, uid, values, preview, auto_save=False):
        with self.lock:
            if uid not in self.sources:
                raise MediaError("Source expired. Please upload it again.")
            src, path, poster, _ = self.sources[uid]
            if uid in self.local_files:
                try:
                    stat=path.stat()
                except OSError as exc:
                    raise MediaError("The local source was moved or is unavailable. Open it again.") from exc
                if (stat.st_mtime_ns,stat.st_size)!=self.local_files[uid]:
                    raise MediaError("The local source changed on disk. Open it again to update the preview.")
            self.sources[uid] = (src, path, poster, time.monotonic())
            opts = settings(src, values,helper=radeon.available(self.helper) if self.helper else None)
            if sum(j[0]["state"] in ("queued", "running") for j in self.jobs.values()) >= 4:
                raise MediaError("Render queue full. Wait for a render to finish.")
            jid = uuid.uuid4().hex
            out = self.directory / (jid + "." + ("webp" if preview else opts["format"]))
            status = dict(id=jid, state="queued", percent=0, source=src, settings=opts, autoSave=auto_save and not preview,
                          preview=preview, created=int(time.time()*1000))
            cancel = threading.Event()
            self.jobs[jid] = (status, out, cancel)
            self.pool.submit(self.run_job, path, status, out, cancel)
            return status.copy()

    def run_job(self, path, status, out, cancel):
        def progress(n):
            with self.lock:
                status["percent"] = n
        try:
            if cancel.is_set():
                raise MediaError("Render cancelled.")
            with self.lock:
                status["state"] = "running"
            if self.helper and status["settings"]["engine"] in ("nr","amf"):
                radeon.submit(self.inputs,path,status,out,cancel,progress)
            else:
                render(path, status["source"], status["settings"], out, preview=status["preview"],
                       cancel=cancel, progress=progress)
            if status["settings"]["start"] and not cancel.is_set():
                try:
                    render(path,status["source"],status["settings"],out.with_suffix(".original.webp"),
                           preview=True,original=True,cancel=cancel)
                except (OSError,MediaError):
                    status["originalUnavailable"]=True
            if not status["preview"] and not cancel.is_set():
                try:
                    render(out, inspect(out), {}, out.with_suffix(".frame.webp"),
                           preview=True, original=True, cancel=cancel)
                except (OSError,MediaError):
                    # A thumbnail failure must not discard a completed export.
                    status["frameUnavailable"]=True
            with self.lock:
                if cancel.is_set():
                    raise MediaError("Render cancelled.")
                status.update(bytes=out.stat().st_size, percent=99, state="finishing")
            if status["autoSave"]:
                try:
                    status["savedName"]=Path(save_export(status,out)).name
                except (OSError,MediaError):
                    status["saveError"]="Automatic save failed. Download the export or check the exports folder."
            with self.lock:
                status.update(percent=100, state="done")
        except Exception as exc:
            with contextlib.suppress(OSError):
                out.unlink(missing_ok=True)
                out.with_suffix(".frame.webp").unlink(missing_ok=True)
                out.with_suffix(".original.webp").unlink(missing_ok=True)
            with self.lock:
                status.update(state="cancelled" if cancel.is_set() else "error",
                              error=str(exc) if isinstance(exc, MediaError) else "Render failed. Check the server log.")
            if not isinstance(exc, MediaError):
                print("Export:", repr(exc), flush=True)
        finally:
            with self.lock:
                status["finished"] = int(time.time()*1000)

    def service_actions(self):
        # Keep exports for the session, limited to 12. Previews have a shorter lifetime.
        now = time.time()
        with self.lock:
            kept = 0
            for jid, (status, path, _) in reversed(list(self.jobs.items())):
                if not status.get("finished"):
                    continue
                age = now - status["finished"]/1000
                if status["preview"] or status["state"] != "done":
                    expire = age > 120
                else:
                    kept += 1
                    expire = kept > 12
                if expire:
                    with contextlib.suppress(OSError):
                        path.unlink(missing_ok=True)
                        path.with_suffix(".frame.webp").unlink(missing_ok=True)
                        path.with_suffix(".original.webp").unlink(missing_ok=True)
                        del self.jobs[jid]
            used = {j[0]["source"]["id"] for j in self.jobs.values()}
            for uid, (_, path, poster, at) in list(self.sources.items()):
                if uid != "sample" and uid not in used and uid not in self.local_files and time.monotonic()-at > 1800:
                    with contextlib.suppress(OSError):
                        # Only this server's generated upload can ever be unlinked.
                        if path==self.directory/(uid+".media"):
                            path.unlink(missing_ok=True)
                        poster.unlink(missing_ok=True)
                        del self.sources[uid]

    def server_close(self):
        for _, _, cancel in list(self.jobs.values()):
            cancel.set()
        self.pool.shutdown(wait=True, cancel_futures=True)
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    server_version = "FrameLift"
    timeout = 90

    def log_request(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' blob:; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
        super().end_headers()

    def reply(self, payload, code=200):
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, path, download=None):
        with path.open("rb") as f:
            size = path.stat().st_size
            start, end = 0, size-1
            partial = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
            if partial:
                start, end = int(partial[1]), min(end, int(partial[2] or end))
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
            self.send_response(206 if partial else 200)
            self.send_header("Content-Type", TYPES[path.suffix])
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end-start+1))
            if partial:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            if download:
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''"+urllib.parse.quote(download, safe=""))
            self.end_headers()
            f.seek(start)
            left = end-start+1
            while left:
                data = f.read(min(256*1024, left))
                if not data:
                    break
                self.wfile.write(data)
                left -= len(data)

    def upload(self, name, length):
        name = name.replace("\\", "/").split("/")[-1].strip()[-180:]
        if not name or any(ord(c)<32 for c in name) or Path(name).suffix.lower() not in SUFFIXES:
            raise MediaError("Choose a PNG, JPG, WebP, BMP, MP4, MOV, MKV, AVI or WebM file.")
        if length<=0:
            raise MediaError("Choose a non-empty file.")
        srv = self.server
        if not srv.imports.acquire(blocking=False):
            raise MediaError("Another file is loading. Try again in a moment.")
        uid = uuid.uuid4().hex
        path = srv.directory / (uid + ".media")
        try:
            if shutil.disk_usage(srv.directory).free < length+128*1024**2:
                raise MediaError("There isn't space for an upload copy. Use Open local instead.")
            with path.open("xb") as f:
                while length:
                    data = self.rfile.read(min(1024*1024, length))
                    if not data:
                        raise MediaError("Upload interrupted.")
                    f.write(data)
                    length -= len(data)
            src = srv.add_source(path, name, uid)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        finally:
            srv.imports.release()
        self.reply(src, 201)

    def open_local(self, body):
        if not isinstance(body,dict):
            raise MediaError("Invalid local file request.")
        if body.get("browse") is True:
            if self.server.inputs is not None:
                return self.reply(input_listing(self.server.inputs,body))
            if not self.server.picker.acquire(blocking=False):
                raise MediaError("Close the current file picker first.")
            try:
                result=subprocess.run([sys.executable, str(ROOT/"server.py"),"--pick-file"],
                                      capture_output=True,creationflags=HIDDEN,timeout=300,check=True)
                raw=json.loads(result.stdout)
            except (subprocess.SubprocessError, ValueError) as exc:
                raise MediaError("The desktop picker isn't available. Paste a full file path instead.") from exc
            finally:
                self.server.picker.release()
            if not raw:
                return self.reply({"cancelled":True})
        else:
            raw=body.get("path")
        path=local_path(raw,self.server.inputs)
        with self.server.imports:
            src=self.server.add_source(path,path.name,uuid.uuid4().hex,local=True)
        self.reply(src,201)

    def save_local(self, jid):
        with self.server.lock:
            status,out,_=self.server.jobs[jid]
            if status["preview"] or status["state"]!="done":
                raise MediaError("Wait for the export to finish.")
        target=save_export(status,out)
        with self.server.lock:
            status["savedName"]=Path(target).name
            status.pop("saveError",None)
        display="exports/"+status["savedName"] if self.server.inputs else target
        self.reply({"path":display,"name":status["savedName"]})

    def dispatch(self):
        srv = self.server
        method = self.command
        url = urllib.parse.urlsplit(self.path)
        host = self.headers.get("Host")
        if host not in (f"127.0.0.1:{srv.server_port}", f"localhost:{srv.server_port}") or (
                self.headers.get("Origin") not in (None, "http://"+host)) or (
                method != "GET" and self.headers.get("X-FrameLift") != "1"):
            return self.reply({"error":"Use FrameLift from the local studio address."}, 403)
        if method == "GET":
            if url.path == "/api/health":
                return self.reply({"status":"ok"})
            if url.path in ASSETS:
                return self.send_file(PUBLIC / ASSETS[url.path])
            if url.path == "/api/studio":
                with srv.lock:
                    data = {"sample": srv.sources["sample"][0], "nr":has_nr(), "models":models(),
                            "controls":2, "amf":srv.amf, "mounted":srv.inputs is not None,
                            "active":next((j.copy() for j,_,_ in srv.jobs.values() if not j["preview"]
                                          and j["state"] in ("queued","running","finishing")),None),
                            "history":[
                        j[0].copy() for j in reversed(list(srv.jobs.values()))
                        if not j[0]["preview"] and j[0]["state"] == "done"][:12]}
                if srv.helper:
                    data.update(radeon.available(srv.helper))
                return self.reply(data)
            match = re.fullmatch(r"/api/original/([a-z0-9]+)", url.path)
            if match:
                with srv.lock:
                    poster = srv.sources[match[1]][2]
                return self.send_file(poster)
        length = int(self.headers.get("Content-Length", "0"))
        if method == "POST" and url.path == "/api/upload":
            return self.upload(urllib.parse.parse_qs(url.query).get("name", [""])[0], length)
        if method=="POST" and url.path=="/api/local" and 0<length<131072:
            return self.open_local(json.loads(self.rfile.read(length)))
        save=re.fullmatch(r"/api/jobs/([a-f0-9]{32})/save",url.path)
        if method=="POST" and save:
            return self.save_local(save[1])
        if method == "POST" and url.path == "/api/jobs":
            if not 0 < length < 8192:
                raise MediaError("Invalid render request.")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict) or not isinstance(body.get("source"), str):
                raise MediaError("Select a source first.")
            return self.reply(srv.schedule(body["source"], body.get("settings", {}), body.get("preview") is True,
                                           body.get("autoSave") is True), 202)
        match = re.fullmatch(r"/api/jobs/([a-f0-9]{32})(/output|/frame|/original)?", url.path)
        if match:
            with srv.lock:
                status, out, cancel = srv.jobs[match[1]]
                if method == "DELETE" and not match[2]:
                    cancel.set()
                    return self.reply({"ok": True})
                if method == "GET" and not match[2]:
                    return self.reply(status.copy())
                if method != "GET" or status["state"] != "done":
                    raise MediaError("Output isn't ready.")
                if match[2] == "/frame":
                    out = out.with_suffix(".frame.webp")
                if match[2] == "/original":
                    out = out.with_suffix(".original.webp")
                stem = Path(status["source"]["name"]).stem
                name = f'{stem}-{status["settings"]["scale"]}x{out.suffix}'
            return self.send_file(out, name if url.query == "download" else None)
        self.reply({"error":"Not found."}, 404)

    def handle_request(self):
        try:
            self.dispatch()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            pass
        except MediaError as exc:
            self.reply({"error": str(exc)}, 400)
        except (ValueError, TypeError, KeyError, FileNotFoundError):
            self.reply({"error":"Invalid request or expired file."}, 400)
        except OSError as exc:
            print("Server:", repr(exc), flush=True)
            self.reply({"error":"Could not access local storage."}, 500)

    do_GET = do_POST = do_DELETE = handle_request


@contextlib.contextmanager
def session_directory(parent=None):
    folder = (parent or ROOT / ".local") / uuid.uuid4().hex
    folder.mkdir(parents=True)
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FrameLift local media studio")
    parser.add_argument("--port", type=int)
    parser.add_argument("--container", action="store_true", help="Use Docker's /inputs mount and published port")
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--pick-file",action="store_true",help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.port is None:
        args.port=int(os.getenv("FRAMELIFT_PORT","8766")) if args.container else 8765
    if args.pick_file:
        pick_file()
        raise SystemExit(0)
    if not all(shutil.which(name) for name in ("ffmpeg", "ffprobe")):
        raise SystemExit("Install FFmpeg with ffprobe and add both to PATH first.")
    if args.open:
        with contextlib.suppress(OSError, http.client.HTTPException, ValueError):
            conn = http.client.HTTPConnection("127.0.0.1", args.port, timeout=2)
            conn.request("GET", "/api/studio")
            existing = conn.getresponse()
            if existing.status == 200 and "sample" in json.loads(existing.read(256*1024)):
                webbrowser.open(f"http://127.0.0.1:{args.port}")
                raise SystemExit(0)
    bind,inputs,scratch="127.0.0.1",None,None
    helper=args.container and os.getenv("FRAMELIFT_RADEON")=="1"
    if args.container:
        bind,inputs,scratch="0.0.0.0",Path("/inputs"),Path(tempfile.gettempdir())
        if helper:
            scratch=ROOT/".local"
        if not inputs.is_dir():
            raise SystemExit("Mount your input folder at /inputs.")
        if not os.access(ROOT/"exports",os.W_OK):
            print("Exports is not writable. Check the shared directory and FRAMELIFT_UID/FRAMELIFT_GID.",flush=True)
        signal.signal(signal.SIGTERM,signal.default_int_handler)
    with session_directory(scratch) as directory, Studio(args.port, directory,inputs=inputs,bind=bind,helper=helper) as studio:
        address = f"http://127.0.0.1:{studio.server_port}"
        print(f"FrameLift  {address}   |   Ctrl+C to stop and clear this session", flush=True)
        if args.open:
            webbrowser.open(address)
        with contextlib.suppress(KeyboardInterrupt):
            studio.serve_forever()
