"""Media probe, output validation and streaming FFmpeg / DLSSNR-AMD pipeline."""
import contextlib
import json
import math
import os
import subprocess as sp
import tempfile
import threading
import time
from functools import lru_cache
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".runtime"
WORKER = RUNTIME / ("framelift-nr.exe" if os.name == "nt" else "framelift-nr")
MAX_PASSES = 30
MODELS = {"small": ("CC_SMALL_FP8.bin", 113917248), "silver": ("CC_SILVER_AARDWOLD.bin", 147756560)}
PASS_FIELDS = {"intensity": (0,200,80), "tone": (0,200,100), "structure": (0,200,100),
               "style": (0,2,0), "skin": (0,200,100)}
SWITCHES = {"mask":True, "linkSkin":True, "grade":True, "accelerate":True,
            "repeatTone":True, "sourceSize":False, "varyNoise":False, "temporal":False,
            "preHistory":True, "halfHistory":True, "detectCuts":True, "audio":True,
            "difference":False, "fullPreview":False}
FILTERS = ("lanczos","bicubic","bilinear","spline","neighbor")
HIDDEN = getattr(sp, "CREATE_NO_WINDOW", 0)
FLAGS = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y", "-filter_threads", "4"]
FORMATS = "mov,matroska,webm,png_pipe,jpeg_pipe,webp_pipe,bmp_pipe,avi"
AMF_DEVICE = ["-init_hw_device", "amf=amd", "-filter_hw_device", "amd"]


class MediaError(Exception):
    pass


def models():
    available = []
    for key,(name,size) in MODELS.items():
        file=RUNTIME / "dlssnr-amd" / name
        if file.is_file() and file.stat().st_size==size:
            available.append(key)
    return available


def has_nr():
    try:
        stamp=json.loads((RUNTIME / "verified.json").read_text(encoding="utf8"))
        return (WORKER.is_file() and stamp.get("test")=="passed" and stamp.get("controls")==2
                and "small" in models())
    except (OSError,ValueError):
        return False


def amf_scale(w, h, sharpness):
    return (f"format=bgra,hwupload,sr_amf=w={w}:h={h}:algorithm=sr1-1:sharpness={sharpness/100},"
            "hwdownload,format=bgra,setsar=1")


@lru_cache(maxsize=1)
def has_amf():
    # A filter listed by FFmpeg may still fail on the installed hardware or driver.
    try:
        pixels = sp.check_output([*FLAGS, *AMF_DEVICE, "-f", "lavfi", "-i", "testsrc2=s=256x144:d=1",
                                  "-vf", amf_scale(512, 288, 45), "-frames:v", "1",
                                  "-pix_fmt", "bgra", "-f", "rawvideo", "pipe:1"],
                                 timeout=12, creationflags=HIDDEN, stderr=sp.DEVNULL)
        return len(pixels)==512*288*4 and len(set(pixels[::4]))>10
    except (OSError, sp.SubprocessError):
        return False


def media_input(path):
    force = ["-f", "jpeg_pipe"] if path.suffix.lower() in (".jpg", ".jpeg") else []
    return ["-protocol_whitelist", "file", "-format_whitelist", FORMATS, *force, "-i", str(path)]


def inspect(path):
    args = ["ffprobe", "-v", "error", "-show_entries",
            "format=format_name,duration:stream=codec_type,width,height,avg_frame_rate,duration,pix_fmt:stream_side_data=rotation",
            "-of", "json", *media_input(path)]
    try:
        info = json.loads(sp.check_output(args, timeout=25, stderr=sp.DEVNULL, creationflags=HIDDEN))
        stream = next(s for s in info["streams"] if s["codec_type"] == "video")
        w, h = stream["width"], stream["height"]
        if any(round(d.get("rotation", 0)) % 180 == 90 for d in stream.get("side_data_list", [])):
            w, h = h, w
        video = not info["format"]["format_name"].endswith("_pipe")
        duration = float(stream.get("duration") or info["format"].get("duration", 0)) if video else 0
        fps = Fraction(stream.get("avg_frame_rate", "0/1")) if video and stream.get("avg_frame_rate") != "0/0" else 0
    except (sp.SubprocessError, KeyError, StopIteration, ValueError, ZeroDivisionError) as exc:
        raise MediaError("Can't read this file. Choose a supported still image or video.") from exc
    if min(w, h) < 1:
        raise MediaError("This file does not have valid frame dimensions.")
    if video and not (math.isfinite(duration) and duration > 0):
        raise MediaError("Choose a video with a readable duration.")
    alpha = stream.get("pix_fmt", "").startswith(("rgba", "bgra", "argb", "abgr", "ya", "yuva", "gbrap", "pal8"))
    return dict(width=w, height=h, video=video, duration=duration, bytes=path.stat().st_size,
                fps=str(fps) if 0 < fps <= 240 else "30", alpha=alpha,
                audio=any(s["codec_type"] == "audio" for s in info["streams"]))


def settings(src, values, *, helper=None):
    if not isinstance(values, dict):
        raise MediaError("Expected render settings.")
    opts = {}
    for name, (lo, hi, default) in {
        **PASS_FIELDS, "scale":(1,5,2), "sharpness":(0,100,45), "denoise":(0,100,10),
        "contrast":(-80,100,0), "brightness":(-50,50,0), "saturation":(0,250,100),
        "gamma":(20,300,100), "hue":(-180,180,0), "passes":(1,MAX_PASSES,1), "quality":(1,100,92),
        "retention":(0,100,100), "working":(25,200,100), "mix":(0,100,100),
        "light":(0,200,100), "colour":(0,400,100), "guard":(0,800,0),
        "history":(0,100,80), "cut":(1,100,28)
    }.items():
        value = values.get(name, default)
        if type(value) is not int or not lo <= value <= hi:
            raise MediaError(f"Invalid {name} value.")
        opts[name] = value
    if 0<opts["guard"]<100:
        raise MediaError("Set the highlight guard to at least 1× or disable it.")
    for name, default in SWITCHES.items():
        value=values.get(name,default)
        if type(value) is not bool:
            raise MediaError(f"Invalid {name} switch.")
        opts[name]=value
    model=values.get("model","small")
    method=values.get("filter","lanczos")
    if model not in ("small","silver") or method not in FILTERS:
        raise MediaError("Choose a supported model and resampling filter.")
    overrides=values.get("overrides",{})
    if not isinstance(overrides,dict) or len(overrides)>=MAX_PASSES:
        raise MediaError("Invalid pass settings.")
    for index,custom in overrides.items():
        if index not in {str(i) for i in range(2,opts["passes"]+1)} or not isinstance(custom,dict):
            raise MediaError("Invalid pass number.")
        for key,value in custom.items():
            if key in ("mask","linkSkin") and type(value) is bool:
                continue
            if key not in PASS_FIELDS or type(value) is not int or not PASS_FIELDS[key][0]<=value<=PASS_FIELDS[key][1]:
                raise MediaError(f"Invalid override on pass {index}.")
    opts.update(overrides=overrides,model=model,filter=method)
    for key in ("start","length"):
        value=values.get(key,0)
        if type(value) not in (int,float) or not 0<=value<1e12:
            raise MediaError("Set the clip start and duration to nonnegative seconds.")
        opts[key]=round(value,3) if src["video"] else 0
    if opts["start"] and opts["start"]>=src["duration"]:
        raise MediaError("Choose a clip start before the end of the video.")
    formats = ["mp4", "webm"] if src["video"] else ["png", "jpg", "webp"]
    fmt = values.get("format", formats[0])
    if fmt not in formats:
        raise MediaError("Unsupported output format.")
    engine = values.get("engine", "lanczos")
    if engine not in ("lanczos", "nr", "amf"):
        raise MediaError("Unknown engine.")
    if engine == "amf" and not (helper["amf"] if helper is not None else has_amf()):
        raise MediaError("AMD Video SR is unavailable. Check FFmpeg and your Radeon driver.")
    if engine == "nr" and helper is not None and not helper["nr"]:
        raise MediaError("Start the Radeon helper and reload FrameLift.")
    if engine == "nr" and helper is None and not has_nr():
        raise MediaError("Run Setup DLSSNR.cmd to install or update the neural worker.")
    if engine == "nr" and model not in (helper["models"] if helper is not None else models()):
        raise MediaError("This model is missing. Select Small FP8 or install both weights.")
    w, h = src["width"]*opts["scale"], src["height"]*opts["scale"]
    if src["video"]:
        w, h = w+w%2, h+h%2
    if fmt=="webp" and max(w,h)>16383:
        raise MediaError("WebP allows 16,383 pixels per side. Choose PNG for this resolution.")
    if fmt=="jpg" and max(w,h)>65535:
        raise MediaError("JPEG allows 65,535 pixels per side. Choose PNG for this resolution.")
    if fmt=="mp4" and max(w,h)>16384:
        raise MediaError("This H.264 encoder supports up to 16,384 pixels per side. Choose WebM or a smaller scale.")
    if w*h*4 >= 2**31:
        raise MediaError("A single RGBA frame exceeds FFmpeg's 2 GiB buffer. Choose a smaller scale.")
    return dict(opts, engine=engine, format=fmt, width=w, height=h)


def fit(w, h, limit):
    factor = min(1, limit/max(w, h))
    return max(1, round(w*factor)), max(1, round(h*factor))


def resize(w, h, method="lanczos"):
    return f"scale={w}:{h}:flags={method}+accurate_rnd,setsar=1"


def working_size(src, opts, preview=False):
    size = src if opts["sourceSize"] else opts
    w,h = fit(*(max(1,round(size[k]*opts["working"]/100)) for k in ("width","height")),
              1920 if preview and not opts["fullPreview"] else 3840)
    return tuple(max(256,math.ceil(n/32)*32) for n in (w,h))


def neural_args(opts, video, preview):
    switches = ("grade","accelerate","halfHistory","preHistory")
    args = {k:int(opts[k]) for k in switches}
    args.update(silver=int(opts["model"]=="silver"), temporal=int(video and opts["temporal"]),
                varyNoise=int(video and opts["varyNoise"]), cut=opts["cut"] if opts["detectCuts"] else 0,
                history=opts["history"], mix=opts["mix"], light=opts["light"], colour=opts["colour"],
                guard=opts["guard"], difference=int(preview and opts["difference"]))
    for i in range(1,opts["passes"]+1):
        override=opts["overrides"].get(str(i),{})
        current={**opts,**override}
        if i>1:
            current["intensity"]=override.get("intensity",round(opts["intensity"]*(opts["retention"]/100)**(i-1)))
            if not opts["repeatTone"]:
                current["tone"]=override.get("tone",0)
        if current["linkSkin"]:
            current["skin"]=-100
        for k in (*PASS_FIELDS,"mask"):
            args[f"p{i}.{k}"]=int(current[k])
    return [f"{k}={v}" for k,v in args.items()]


def filters(src, opts, preview):
    chain = []
    w, h = opts["width"], opts["height"]
    if preview:
        w, h = fit(w, h, 2560)
    grade=opts["contrast"] or opts["brightness"] or opts["gamma"]!=100 or opts["saturation"]!=100
    if grade or any(opts[key] for key in ("denoise", "sharpness", "hue")):
        chain.append("format=yuv444p")
    if opts["denoise"]:
        d = opts["denoise"] * 0.07
        chain.append(f"hqdn3d={d}:{d*.75}:{d*1.5}:{d}")
    if grade:
        chain.append(f'eq=contrast={1+opts["contrast"]/100}:brightness={opts["brightness"]/100}'
                     f':saturation={opts["saturation"]/100}:gamma={opts["gamma"]/100}')
    if opts["hue"]:
        chain.append(f'hue=h={opts["hue"]}')
    if opts["engine"] == "amf":
        if w < src["width"] or h < src["height"]:
            chain.append(resize(w, h))
        chain.append(amf_scale(w, h, opts["sharpness"]))
    else:
        chain.append(resize(w, h,opts["filter"]))
        if opts["sharpness"]:
            chain.append(f'cas=strength={opts["sharpness"]/100}:planes=1')
    if preview and max(w, h) > 1600:
        w, h = fit(w, h, 1600)
        chain.append(resize(w, h))
    if src["alpha"] and not src["video"] and opts["format"] != "jpg":
        # hqdn3d and eq operate on colour planes. Keep alpha on its own branch.
        return (f"format=rgba,split=2[p][a];[a]alphaextract,{resize(w,h)}[alpha];"
                f"[p]{','.join(chain)},format=rgb24[c];[c][alpha]alphamerge")
    return ",".join(chain)


def codec(fmt, q):
    if fmt == "mp4":
        return ["-c:v", "libx264", "-threads", "8", "-preset", "veryfast", "-crf", str(round(46-.32*q)),
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
    if fmt == "webm":
        return ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", str(round(58-.4*q)),
                "-threads", "8", "-row-mt", "1", "-cpu-used", "4", "-pix_fmt", "yuv420p",
                "-c:a", "libopus", "-b:a", "160k"]
    return ["-frames:v", "1", *{
        "png": ["-c:v", "png", "-pix_fmt", "rgba", "-compression_level", "4"],
        "jpg": ["-c:v", "mjpeg", "-pix_fmt", "yuvj444p", "-q:v", str(round(31-.29*q))],
        "webp": ["-c:v", "libwebp", "-quality", str(q)],
    }[fmt]]


def commands(path, src, opts, out, preview=False, original=False):
    video = src["video"] and not preview
    nr = not original and opts["engine"] == "nr"
    vf = resize(*fit(src["width"], src["height"], 1600)) if original else filters(src, opts, preview)
    # Seek both readers before decoding. In neural mode the last FFmpeg
    # process has a separate input for audio, alongside the raw video pipe.
    trim=[]
    if opts.get("start"):
        trim.extend(["-ss",str(opts["start"])])
    if video and opts.get("length"):
        trim.extend(["-t",str(opts["length"])])
    source=[*trim,*media_input(path)]
    args = source
    if nr:
        w,h=working_size(src,opts,preview)
        rate = src["fps"] if video else "1"
        yield [*FLAGS, *args, "-map", "0:v:0", "-an", "-vf", resize(w,h,opts["filter"]),
               *(["-r", rate] if video else ["-frames:v", "1"]), "-pix_fmt", "rgba", "-f", "rawvideo", "pipe:1"]
        yield [str(WORKER), str(w), str(h), *(str(opts[k]) for k in ("intensity", "tone", "structure", "passes")),
               *neural_args(opts,video,preview)]
        args = ["-f", "rawvideo", "-pix_fmt", "rgba", "-video_size", f"{w}x{h}", "-framerate", rate, "-i", "pipe:0"]
        if video and src["audio"] and opts["audio"]:
            args += source
    audio = ["-map", "1:a:0?" if nr else "0:a:0?"] if video and src["audio"] and opts["audio"] else []
    encoding = codec("webp", 94) if preview else codec(opts["format"], opts["quality"])
    hw = AMF_DEVICE if opts.get("engine") == "amf" else []
    yield [*FLAGS, *hw, *args, "-map", "0:v:0", *audio, "-map_metadata", "-1", "-map_chapters", "-1",
           "-vf", vf, *encoding, "-progress", "pipe:1", "-nostats", str(out)]


def render(path, src, opts, out, *, preview=False, original=False, cancel=None, progress=None):
    stages = list(commands(path, src, opts, out, preview, original))
    procs = []
    deadline = time.monotonic() + 600 if preview else None
    duration=src["duration"]-opts.get("start",0)
    duration=min(duration,opts.get("length") or duration)
    with contextlib.ExitStack() as stack:
        log = stack.enter_context(tempfile.TemporaryFile())
        try:
            for cmd in stages:
                previous = procs[-1].stdout if procs else None
                proc = sp.Popen(cmd, stdin=previous or sp.DEVNULL, stdout=sp.PIPE, stderr=log,
                                cwd=RUNTIME if cmd[0] == str(WORKER) else ROOT, creationflags=HIDDEN)
                procs.append(proc)
                if previous:
                    previous.close()

            def read_progress():
                for line in procs[-1].stdout:
                    if progress and duration>0 and line.startswith(b"out_time_us="):
                        with contextlib.suppress(ValueError):
                            micros = int(line.split(b"=")[1])
                            progress(max(1, min(99, round(micros/10000/duration))))

            reader = threading.Thread(target=read_progress, daemon=True)
            reader.start()
            while any(p.poll() is None for p in procs):
                if cancel and cancel.is_set():
                    raise MediaError("Render cancelled.")
                if deadline is not None and time.monotonic() > deadline:
                    raise MediaError("Preview timed out. Reduce preview resolution or pass count.")
                if any(p.returncode for p in procs):
                    break
                time.sleep(.04)
            if any(p.returncode for p in procs) or not out.exists() or not out.stat().st_size:
                log.seek(max(0,log.seek(0,os.SEEK_END)-1600))
                detail=log.read().decode(errors="replace")
                print(detail, flush=True)
                if "no space left" in detail.lower():
                    raise MediaError("The export drive ran out of disk space.")
                if len(procs) > 1:
                    raise MediaError("Neural rendering failed. Check the model, GPU driver and available VRAM.")
                if opts.get("engine") == "amf":
                    raise MediaError("AMD Video SR could not process this size. Reduce the scale or select Lanczos + CAS.")
                raise MediaError("Export failed. Check the file format, dimensions and free disk space.")
            reader.join()
        finally:
            for proc in procs:
                if proc.poll() is None:
                    proc.kill()
            for proc in procs:
                proc.wait()
                proc.stdout.close()
