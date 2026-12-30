"""Exercise the real Vulkan device and the FFmpeg pipes without needing any weights."""
import os
import subprocess as sp
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import media
from server import session_directory

with session_directory() as folder:
    worker = folder / "transfer.exe"
    sp.run(["g++","-std=c++20","-O2","-static","-DFRAME_TRANSFER_TEST",media.ROOT / "native/worker.cpp",
            "-o",worker,"-l:libvulkan-1.dll.a"],check=True)
    data = os.urandom(640*384*4*3)
    output = sp.check_output([worker,"640","384","80","100","100","2"],input=data,timeout=30)
    if data!=output:
        raise RuntimeError("RGBA round trip mismatch")
    print("3 frames, 2,949,120 bytes match exactly.")
    source=folder / "clip.mp4"
    sp.run([*media.FLAGS,"-f","lavfi","-i","testsrc2=size=320x180:duration=1:rate=12",
            "-f","lavfi","-i","sine=frequency=440:duration=1","-c:v","libx264","-c:a","aac",source],check=True)
    # This executable is never installed or enabled as a neural worker in the app.
    with patch.object(media,"WORKER",worker), patch.object(media,"RUNTIME",folder):
        src=media.inspect(source)
        opts=media.settings(src,{"scale":2})
        opts["engine"]="nr"
        dest=folder / "result.mp4"
        media.render(source,src,opts,dest)
        result=media.inspect(dest)
        if (result["width"],result["height"],result["audio"],result["fps"])!=(640,360,True,"12"):
            raise RuntimeError(result)
        print("FFmpeg -> Vulkan transfer -> FFmpeg with audio passed. No neural model used.")
