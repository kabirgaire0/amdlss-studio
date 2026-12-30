"""Optional native GPU helper for FrameLift's Docker service.

Only validated media settings cross the shared job directory. The host chooses
the executable, source root, output name and every FFmpeg argument itself.
"""
import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time

import media

SHARE = media.ROOT / ".local" / "docker-radeon"
TOKEN = re.compile("[0-9a-f]{32}")


def write_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(value,f)
    try:
        os.replace(f.name,path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def read_json(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>65536:
        raise ValueError("Invalid job file")
    return json.loads(path.read_text(encoding="utf8"))


def live(path):
    try:
        return abs(time.time()-path.stat().st_mtime)<30
    except OSError:
        return False


def available(share):
    marker=share/"ready.json"
    if live(marker):
        with contextlib.suppress(OSError,ValueError,TypeError,KeyError):
            data=read_json(marker)
            return dict(nr=data["nr"] is True,amf=data["amf"] is True,
                        models=[key for key in media.MODELS if key in data["models"]])
    return dict(nr=False,amf=False,models=[])


def submit(inputs,path,status,out,cancel,progress):
    request=out.with_suffix(".request")
    response=out.with_suffix(".response")
    source=status["source"]
    item=dict(settings=status["settings"],preview=status["preview"],source=source["id"],
              size=source["bytes"])
    if source["local"]:
        item["input"]=path.relative_to(inputs).as_posix()
    write_json(request,item)
    try:
        refresh=time.monotonic()+3
        while not cancel.wait(.15):
            if response.exists():
                data=read_json(response)
                if "error" in data:
                    raise media.MediaError(data["error"])
                if data.get("done") and out.is_file():
                    return
                progress(data.get("percent",0))
            if time.monotonic()>=refresh:
                if not live(out.parent.parent/"ready.json"):
                    raise media.MediaError("The Radeon helper stopped. Restart it and try again.")
                request.touch(exist_ok=True)
                refresh=time.monotonic()+3
        raise media.MediaError("Render cancelled.")
    finally:
        request.unlink(missing_ok=True)
        response.unlink(missing_ok=True)
        out.with_suffix(".claim").unlink(missing_ok=True)


class Lease:
    def __init__(self, request, stop):
        self.request,self.stop=request,stop

    def is_set(self):
        return self.stop.is_set() or not live(self.request)


def process(request,inputs,stop):
    from server import local_path, session_directory
    response=request.with_suffix(".response")
    lease=Lease(request,stop)
    def report(**values):
        if not lease.is_set():
            write_json(response,values)
    try:
        item=read_json(request)
        if "input" in item:
            src=local_path(item["input"],inputs)
        elif item["source"]=="sample":
            src=media.ROOT/"public"/"alpine.png"
        elif TOKEN.fullmatch(item["source"]):
            src=request.parent/(item["source"]+".media")
            if src.resolve(strict=True)!=src or not src.is_file():
                raise ValueError("Invalid upload")
        else:
            raise ValueError("Invalid source")
        if src.stat().st_size!=item["size"]:
            raise media.MediaError("Check that the helper and Docker share the same inputs folder.")
        info=media.inspect(src)
        opts=media.settings(info,item["settings"])
        if opts["engine"] not in ("nr","amf"):
            raise ValueError("Unknown GPU engine")
        preview=item["preview"] is True
        suffix=".webp" if preview else "."+opts["format"]
        # Render in a private sibling directory before moving the completed file
        # onto the share. Never point FFmpeg's overwrite mode at a shared file.
        with session_directory(request.parents[2]) as folder:
            result=folder/("render"+suffix)
            media.render(src,info,opts,result,preview=preview,cancel=lease,
                         progress=lambda n:report(percent=n))
            if not lease.is_set():
                result.replace(request.with_suffix(suffix))
                report(done=True)
    except media.MediaError as exc:
        report(error=str(exc))
    except (OSError,ValueError,TypeError,KeyError):
        report(error="Could not process the shared GPU job. Check its input and folder permissions.")


def serve(share,inputs,stop):
    share.mkdir(parents=True,exist_ok=True)
    if share.resolve()!=share or not inputs.is_dir():
        raise SystemExit("Check the helper and media directories.")
    capabilities=dict(nr=media.has_nr(),amf=media.has_amf(),models=media.models())
    if not (capabilities["nr"] or capabilities["amf"]):
        raise SystemExit("No verified GPU engine. Run Setup DLSSNR.cmd or use the default CPU container.")
    marker=share/"ready.json"
    if live(marker):
        raise SystemExit("A helper is already running. After a crash, wait 30 seconds before restarting.")
    write_json(marker,capabilities)
    def heartbeat():
        while not stop.wait(2):
            marker.touch()
    thread=threading.Thread(target=heartbeat,daemon=True)
    thread.start()
    print("Radeon helper ready",capabilities,flush=True)
    try:
        while not stop.wait(.2):
            for request in share.glob("*/*.request"):
                if (not TOKEN.fullmatch(request.parent.name) or not TOKEN.fullmatch(request.stem)
                        or request.resolve()!=request or not live(request)):
                    continue
                try:
                    request.with_suffix(".claim").touch(exist_ok=False)
                except (FileExistsError,FileNotFoundError):
                    continue
                with contextlib.suppress(FileNotFoundError):
                    process(request,inputs,stop)
    finally:
        stop.set()
        thread.join()
        marker.unlink(missing_ok=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs",type=Path,default=media.ROOT/"inputs")
    with contextlib.suppress(KeyboardInterrupt):
        serve(SHARE,parser.parse_args().inputs.resolve(strict=True),threading.Event())
