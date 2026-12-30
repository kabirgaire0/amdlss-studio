"""Build a clean source ZIP and Git bundle, or publish the allowlisted files to a personal public repository."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "amdlss-studio"
DIST = ROOT / "dist"
FILES = (
    ".dockerignore", ".env.example", "Dockerfile", "compose.yaml", "compose.radeon.yaml",
    ".github/workflows/docker.yml", "inputs/.gitkeep", "exports/.gitkeep", "radeon.py", "test/docker_smoke.py",
    ".gitignore", "README.md", "docs/framelift.png", "Start FrameLift.cmd", "Setup DLSSNR.cmd", "Publish to GitHub.cmd",
    "media.py", "server.py", "native/worker.cpp", "scripts/setup_nr.py", "scripts/publish.py",
    "public/index.html", "public/studio.js", "public/style.css", "public/mark.svg", "public/alpine.png",
    "test/interface.cjs", "test/test_studio.py", "test/vulkan_smoke.py",
)
MESSAGE = "Build FrameLift for Docker and native Windows with optional Radeon rendering"


def run(*args, cwd=ROOT, capture=False):
    completed = subprocess.run(args, cwd=cwd, check=True, encoding="utf-8",
                               stdout=subprocess.PIPE if capture else None)
    if capture:
        return completed.stdout.strip()


def gather():
    for relative in FILES:
        path = ROOT / relative
        if path.resolve() != path or not path.is_file():
            raise RuntimeError("Missing or indirect release file: " + relative)
        yield relative, path


def commit(folder, author, email):
    for relative, path in gather():
        target = folder / relative
        if target.is_symlink() or not target.resolve().is_relative_to(folder.resolve()):
            raise RuntimeError("Unexpected link in checkout.")
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(path,target)
    run("git","-c","core.autocrlf=false","add","--",*FILES,cwd=folder)
    staged = run("git","diff","--cached","--name-only",cwd=folder,capture=True).splitlines()
    if not set(staged).issubset(FILES):
        raise RuntimeError("Unexpected paths staged.")
    if staged:
        run("git","-c","user.name="+author,"-c","user.email="+email,"commit","-m",MESSAGE,cwd=folder)
    return run("git","rev-parse","HEAD",cwd=folder,capture=True)


def package(folder):
    DIST.mkdir(exist_ok=True)
    with zipfile.ZipFile(DIST / (NAME+".zip"),"w",compression=zipfile.ZIP_DEFLATED) as archive:
        for relative, path in gather():
            archive.write(path,NAME+"/"+relative)
    run("git","init","-b","main",folder)
    commit(folder,"FrameLift","framelift@users.noreply.github.com")
    bundle = DIST / (NAME+".bundle")
    run("git","bundle","create",bundle,"main",cwd=folder)
    run("git","bundle","verify",bundle,cwd=folder)
    print("Created",bundle,"and the matching source ZIP.")


def publish(folder):
    # Never send model binaries, local Git configuration, runtime logs or session data.
    if not shutil.which("gh"):
        raise RuntimeError("Install GitHub CLI and run gh auth login first.")
    user = json.loads(run("gh","api","user",capture=True))
    owner=user["login"]
    repo=owner+"/"+NAME
    noreply=str(user["id"])+"+"+owner+"@users.noreply.github.com"
    print("Public destination: https://github.com/"+repo, flush=True)
    existing=run("gh","repo","list",owner,"--limit","1000","--json","name","--jq",".[].name",capture=True).splitlines()
    if NAME not in existing:
        run("gh","repo","create",repo,"--public","--description",
            "FrameLift: local image and video upscaling with AMD Video SR and optional DLSSNR-AMD")
    info=json.loads(run("gh","repo","view",repo,"--json","visibility,defaultBranchRef,url",capture=True))
    if info["visibility"]!="PUBLIC":
        raise RuntimeError("The destination is not public. No files sent.")
    branch=(info.get("defaultBranchRef") or {}).get("name") or "main"
    # Respect the configured GitHub transport, including accounts using SSH
    # for repositories with Actions workflows.
    run("gh","repo","clone",repo,folder)
    git=("git","-c","credential.https://github.com.helper=",
         "-c","credential.https://github.com.helper=!gh auth git-credential")
    tracked=set(run("git","ls-files",cwd=folder,capture=True).splitlines())
    if tracked - {"README.md"}:
        raise RuntimeError("The destination already has project files. No existing project was overwritten.")
    if tracked:
        recent=run("git","log","--oneline","-2",cwd=folder,capture=True)
        if len(recent.splitlines())>1:
            raise RuntimeError("The destination has existing history. No files sent.")
    head=commit(folder,owner,noreply)
    run(*git,"push","origin","HEAD:refs/heads/"+branch,cwd=folder)
    check=run("gh","api","repos/"+repo+"/commits/"+branch,"--jq",".sha",capture=True)
    if check!=head:
        raise RuntimeError("The published commit could not be verified.")
    print("Verified public repository:",info["url"],head)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public",action="store_true",help="Publish to the signed-in account's public amdlss-studio repo")
    args=parser.parse_args()
    for var in ("GIT_DIR","GIT_WORK_TREE","GIT_INDEX_FILE"):
        if os.environ.get(var):
            raise RuntimeError("Unset "+var+" before running this tool.")
    folder=ROOT / ".local" / ("release-"+uuid.uuid4().hex)
    folder.parent.mkdir(exist_ok=True)
    list(gather())
    try:
        (publish if args.public else package)(folder)
    finally:
        if folder.exists() and folder.resolve().parent==ROOT / ".local":
            shutil.rmtree(folder,ignore_errors=True)


if __name__=="__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Stopped: {exc}")
