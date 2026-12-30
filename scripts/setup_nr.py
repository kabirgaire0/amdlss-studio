"""Set up RedOtter's optional DLSSNR-AMD core without installing any game plugins."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess as sp
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".local" / "nr-build"
RUNTIME = ROOT / ".runtime"
DATA = RUNTIME / "dlssnr-amd"
WORKER = RUNTIME / "framelift-nr.exe"
PROJECT = "TheAutomatic/DLSSNR-AMD"
VERSION = "0.1.2m6"
SOURCE = f"DLSSNR-AMD-{VERSION}.zip"
RELEASE = f"DLSSNR-AMD-Vulkan-Windows-{VERSION}-preview-x86_64.zip"
BASE = f"https://github.com/{PROJECT}"
SMALL = "CC_SMALL_FP8.bin"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def fetch(url, name):
    dest = CACHE / name
    if dest.is_file():
        return dest
    print("Downloading", name, "from", BASE, flush=True)
    tmp = dest.with_suffix(".partial")
    request = urllib.request.Request(url, headers={"User-Agent": "FrameLift-Setup"})
    with urllib.request.urlopen(request, timeout=90) as response, tmp.open("wb") as stream:
        shutil.copyfileobj(response, stream)
    tmp.replace(dest)
    return dest


def unpack(archive, dest):
    with zipfile.ZipFile(archive) as files:
        for member in files.infolist():
            target = (dest / member.filename).resolve()
            require(target.is_relative_to(dest.resolve()), "Unsafe archive path")
        files.extractall(dest)
    return dest


def package(source, release):
    if not source:
        source = fetch(f"{BASE}/archive/refs/tags/v{VERSION}.zip", SOURCE)
    if not release:
        meta = fetch(f"https://api.github.com/repos/{PROJECT}/releases/tags/v{VERSION}", "release.json")
        asset = next((item for item in json.loads(meta.read_text(encoding="utf-8"))["assets"]
                      if item["name"] == RELEASE), None)
        require(asset and asset.get("digest", "").startswith("sha256:"), "Missing release checksum. Supply a verified --release ZIP.")
        release = fetch(f"{BASE}/releases/download/v{VERSION}/{RELEASE}", RELEASE)
        digest = hashlib.sha256(release.read_bytes()).hexdigest()
        require("sha256:"+digest == asset["digest"], "Unexpected release checksum. Remove the cached ZIP and retry.")
    return unpack(source, CACHE / "source"), unpack(release, CACHE / "release")


def find_model():
    # Only look in known game installation paths. Never scan or change game files.
    env = os.getenv("FRAMELIFT_MODEL")
    if env:
        return Path(env)
    roots = [Path(os.getenv("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Steam"]
    roots += [Path(f"{drive}:/SteamLibrary") for drive in "CDEFGHIJ"]
    for steam in roots:
        for game in ("War Thunder/win64", "Assetto Corsa EVO", "Aniimo"):
            path = steam / "steamapps/common" / game / "nvngx_dlssnr.dll"
            if path.is_file() and path.stat().st_size == 266424944:
                return path
    return None


def assets(release, dll):
    shaders = next((p for p in release.rglob("shaders") if p.parent.name.lower() == "dlssnr-amd"), None)
    if not shaders:
        shaders = next((p for p in release.rglob("shaders") if (p / "temporal").is_dir()), None)
    require(shaders, "Cannot find DLSSNR-AMD shaders in this Windows release.")
    shutil.copytree(shaders, DATA / "shaders", dirs_exist_ok=True)
    model = DATA / SMALL
    if dll:
        if dll.name.lower() == SMALL.lower():
            if dll.resolve() != model.resolve():
                shutil.copy2(dll, model)
        else:
            require(dll.name.lower()=="nvngx_dlssnr.dll" and dll.is_file(), "Use your own 310.9.16 nvngx_dlssnr.dll.")
            extractor = next(release.rglob("dlssnr_extract_model.exe"), None)
            require(extractor, "The required model tool is missing from the release.")
            # The upstream tool reads and validates model data. Never load or copy the DLL into the app.
            sp.run([extractor, dll.resolve(), DATA], cwd=extractor.parent, check=True)
    require(model.is_file() and model.stat().st_size == 113917248, "A 310.9.16 CC_SMALL_FP8.bin is required.")


def compiler():
    gxx = shutil.which("g++")
    require(gxx, "Add the MSYS2 UCRT64 g++ compiler and Vulkan development files to PATH.")
    # Other Windows apps may put incompatible MinGW DLLs first on PATH.
    # Link GCC, libstdc++ and winpthreads into the worker. Vulkan stays dynamic.
    return [gxx, "-std=c++20", "-O2", "-DNDEBUG", "-DNOMINMAX", "-DNR_NO_MAIN=1", "-pthread", "-static"]


def build(source, output=WORKER):
    cores = [header.parent for header in source.glob("*/windows/src/core/nr_runtime.hpp")
             if (header.parent / "nr_runtime.cpp").is_file() and (header.parent / "nr_native_plan.cpp").is_file()]
    require(cores, "This source package does not contain the expected Vulkan runtime API.")
    errors = CACHE / "compile.log"
    with errors.open("w", encoding="utf8") as log:
        for core in cores:
            print("Compiling against", core, flush=True)
            # Read literal product definitions only. Do not execute any build scripts from the archive.
            arch = core.parent.parent / "build" / "arch" / "rdna4.sh"
            defines = []
            if arch.is_file():
                script = arch.read_text(encoding="utf8")
                block = re.search(r"NR_PRODUCT_DEFINES\s*=\s*\((.*?)\)", script, re.S)
                if block:
                    defines = re.findall(r"-D[A-Za-z0-9_]+(?:=[A-Za-z0-9_]+)?",block[1])
            cmd = [*compiler(), *defines, "-I"+str(core), ROOT / "native/worker.cpp",
                   core / "nr_runtime.cpp", core / "nr_native_plan.cpp",
                   "-l:libvulkan-1.dll.a", "-o", output]
            result = sp.run(cmd, cwd=CACHE, stdout=log, stderr=log)
            if not result.returncode:
                return
    raise RuntimeError(f"Upstream core compilation failed. See {errors}")


def verify(worker=WORKER):
    print("Testing a real neural render on the local GPU. First-time shader compilation may take several minutes.", flush=True)
    w, h = 1280, 768
    pixels = sp.check_output(["ffmpeg","-v","error","-i", ROOT / "public/alpine.png",
                              "-vf",f"scale={w}:{h}","-frames:v","1","-pix_fmt","rgba","-f","rawvideo","pipe:1"])
    test = sp.run([worker, str(w), str(h), "90", "100", "100", "1", "style=1"], cwd=RUNTIME,
                  input=pixels, capture_output=True, timeout=600)
    log_path = CACHE / "verification.log"
    log_path.write_bytes(test.stderr)
    code = test.returncode & 0xffffffff
    if code in (0xC0000135, 0xC0000139):
        raise RuntimeError(f"Windows could not load the GPU worker (0x{code:08X}). Rebuild with python scripts/setup_nr.py and check the Vulkan driver.")
    require(code==0, f"GPU worker exited with 0x{code:08X}. See {log_path} for details.")
    result = test.stdout
    require(len(result)==len(pixels), f"Expected {len(pixels)} frame bytes, received {len(result)}. See {log_path}.")
    require(result[3::4]==pixels[3::4], "GPU worker did not preserve the alpha channel.")
    require(len(set(result[::4]))>16 and sum(a!=b for a,b in zip(pixels,result))>w*h//100,
            "The GPU worker did not produce a valid transformed frame.")
    if worker != WORKER:
        worker.replace(WORKER)
    (RUNTIME / "verified.json").write_text(json.dumps({"engine":PROJECT, "release":VERSION,
        "network":"CC_SMALL_FP8", "test":"passed","controls":2},indent=2),encoding="utf8")
    print("DLSSNR-AMD is ready. Reload FrameLift.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Trusted TheAutomatic source ZIP for v"+VERSION)
    parser.add_argument("--release", type=Path, help="Trusted Windows x64 release ZIP for v"+VERSION)
    parser.add_argument("--model", type=Path, help="Your local nvngx_dlssnr.dll or extracted CC_SMALL_FP8.bin")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    require(os.name=="nt", "This setup targets Windows x64 with an AMD RDNA4 GPU.")
    CACHE.mkdir(exist_ok=True,parents=True)
    DATA.mkdir(exist_ok=True,parents=True)
    if args.verify_only:
        (RUNTIME / "verified.json").unlink(missing_ok=True)
        verify()
    else:
        compiler()
        installed = DATA / SMALL
        dll = args.model or (None if installed.is_file() and installed.stat().st_size == 113917248 else find_model())
        require(dll or (DATA / SMALL).is_file(), "Pass --model with the path to your own nvngx_dlssnr.dll (310.9.16).")
        print("Found a local model source." if dll else "Using previously extracted model.")
        source, release = package(args.source,args.release)
        for notice in ("LICENSE","NOTICE","THIRD_PARTY.md"):
            item = next(source.rglob(notice),None)
            if item:
                shutil.copy2(item,RUNTIME / notice)
        candidate = RUNTIME / "framelift-nr-build.exe"
        try:
            build(source, candidate)
            (RUNTIME / "verified.json").unlink(missing_ok=True)
            assets(release,dll)
            verify(candidate)
        finally:
            candidate.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, sp.SubprocessError, zipfile.BadZipFile) as exc:
        sys.exit(f"Setup stopped: {exc}\nFrameLift can still run in Lanczos + CAS mode.")
