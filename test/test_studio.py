import http.client
import json
import os
from pathlib import Path
import subprocess as sp
import threading
import time
import unittest
from unittest.mock import patch

import media
import radeon
from server import Studio, session_directory


class StudioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = session_directory()
        cls.folder = cls.temp.__enter__()
        cls.server = Studio(0, cls.folder)
        cls.thread = threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.image = cls.folder / "alpha.png"
        cls.clip = cls.folder / "tiny.mp4"
        sp.run([*media.FLAGS,"-f","lavfi","-i","color=c=red@0.4:s=192x128:d=1,format=rgba",
                "-frames:v","1",cls.image], check=True)
        sp.run([*media.FLAGS,"-f","lavfi","-i","testsrc2=size=160x90:duration=1:rate=12",
                "-f","lavfi","-i","sine=frequency=220:duration=1","-c:v","libx264","-c:a","aac",cls.clip], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()
        cls.temp.__exit__(None,None,None)

    def request(self, method, path, data=None, headers=None, expected=200):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=20)
        if isinstance(data, dict):
            data=json.dumps(data)
        conn.request(method, path, body=data, headers={"X-FrameLift":"1", **(headers or {})})
        response = conn.getresponse()
        body = response.read()
        conn.close()
        self.assertEqual(response.status,expected,body[:120])
        if response.getheader("Content-Type")=="application/json":
            return json.loads(body)
        return body

    def upload(self, path):
        return self.request("POST","/api/upload?name="+path.name,path.read_bytes(),expected=201)

    def job(self, uid, opts, preview=False):
        response = self.request("POST","/api/jobs",dict(source=uid,settings=opts,preview=preview),expected=202)
        return "/api/jobs/"+response["id"]

    def wait(self, path):
        for _ in range(1800):
            job=self.request("GET",path)
            if job["state"] not in ("queued","running","finishing"):
                return job
            time.sleep(.08)
        self.fail("Job timed out")

    def finished(self, path):
        job=self.wait(path)
        self.assertEqual(job["state"],"done",job)
        self.assertEqual(job["percent"],100)
        data=self.request("GET",path+"/output?download")
        out=self.folder/("check."+job["settings"]["format"])
        out.write_bytes(data)
        self.assertEqual(job["bytes"],len(data))
        return out

    def test_ui_and_poster(self):
        self.assertEqual(self.request("GET","/api/health"),{"status":"ok"})
        self.assertIn(b"FrameLift",self.request("GET","/"))
        for path in ("/style.css","/studio.js","/mark.svg"):
            self.assertGreater(len(self.request("GET",path)),80)
        self.assertEqual(self.request("GET","/api/original/sample")[:4],b"RIFF")
        self.assertEqual(self.request("GET","/api/studio")["sample"]["id"],"sample")

    def test_mounted_inputs(self):
        root=self.folder/"inputs"
        folder=root/"my photos"
        folder.mkdir(parents=True)
        path=folder/"sample 1.png"
        path.write_bytes(self.image.read_bytes())
        (root/"readme.txt").write_text("not media")
        for i in range(100):
            (root/f"clip{i}.mp4").touch()
        try:
            (root/"linked.png").symlink_to(self.image)
        except OSError:
            pass
        with patch.object(self.server,"inputs",root):
            self.assertTrue(self.request("GET","/api/studio")["mounted"])
            listing=self.request("POST","/api/local",dict(browse=True))
            self.assertTrue(listing["more"])
            self.assertEqual(listing["entries"][0],dict(name="my photos",directory=True))
            remaining=self.request("POST","/api/local",dict(browse=True,offset=100))
            self.assertEqual(len(remaining["entries"]),1)
            listing=self.request("POST","/api/local",dict(browse=True,folder="my photos"))
            self.assertEqual(listing["entries"],[dict(name=path.name,directory=False)])
            for name in ("my photos/sample 1.png","/inputs/my photos/sample 1.png",r"my photos\sample 1.png"):
                src=self.request("POST","/api/local",dict(path=name),expected=201)
                self.assertEqual(self.server.sources[src["id"]][1],path)
            for name in ("../alpha.png","/inputs/../alpha.png","/etc/passwd","linked.png",
                         "C:/outside.png",r"..\alpha.png",str(self.image)):
                self.request("POST","/api/local",dict(path=name),expected=400)
            self.request("POST","/api/local",dict(browse=True,folder=".."),expected=400)
            self.request("POST","/api/local",dict(browse=True),headers={"Origin":"https://others.example"},expected=403)
            result=self.finished(self.job(src["id"],dict(format="png",scale=2)))
            self.assertEqual(media.inspect(result)["width"],384)

    def test_helper_without_host(self):
        share=self.folder/"disconnected"
        with patch.object(self.server,"helper",share):
            caps=self.request("GET","/api/studio")
            self.assertFalse(caps["nr"] or caps["amf"])
            self.request("POST","/api/jobs",dict(source="sample",settings=dict(engine="nr")),expected=400)
            self.assertEqual(self.wait(self.job("sample",dict(engine="lanczos"),True))["state"],"done")

    def test_radeon_helper_if_installed(self):
        if not media.has_nr():
            self.skipTest("No verified native GPU worker")
        share=self.folder/"helper"
        stop=threading.Event()
        agent=threading.Thread(target=radeon.serve,args=(share,self.folder,stop),daemon=True)
        agent.start()
        try:
            for i in range(100):
                if radeon.available(share)["nr"]:
                    break
                time.sleep(.05)
            self.assertTrue(radeon.available(share)["nr"])
            with session_directory(share) as scratch, Studio(0,scratch,inputs=self.folder,helper=True) as server:
                thread=threading.Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    with patch.object(self,"server",server):
                        src=self.request("POST","/api/local",dict(path="tiny.mp4"),expected=201)
                        job=self.job(src["id"],dict(engine="nr",passes=2,length=.5))
                        out=self.finished(job)
                        self.assertTrue(media.inspect(out)["audio"])
                        self.assertAlmostEqual(media.inspect(out)["duration"],.5,delta=.05)
                        uploaded=self.upload(self.image)
                        self.assertEqual(self.wait(self.job(uploaded["id"],dict(engine="nr"),True))["state"],"done")
                        if self.server.amf:
                            self.assertEqual(self.wait(self.job("sample",dict(engine="amf"),True))["state"],"done")
                finally:
                    server.shutdown()
                    thread.join()
        finally:
            stop.set()
            agent.join(10)
        self.assertFalse(radeon.available(share)["nr"])

    def test_local_open_render_and_save(self):
        original=self.image.read_bytes()
        src=self.request("POST","/api/local",{"path":f'"{self.image}"'},expected=201)
        uid=src["id"]
        self.assertTrue(src["local"])
        self.assertNotIn("path",src)
        self.assertEqual(self.server.sources[uid][1],self.image.resolve())
        self.assertFalse((self.folder/(uid+".media")).exists())
        path=self.job(uid,dict(scale=2,filter="spline",gamma=112,hue=-20,saturation=120))
        self.assertEqual(self.wait(path)["state"],"done")
        self.assertEqual(self.request("GET",path+"/frame")[:4],b"RIFF")
        with patch("server.ROOT",self.folder):
            target=Path(self.request("POST",path+"/save",{})["path"])
            self.assertEqual(target.parent,self.folder/"exports")
            self.assertEqual(target.read_bytes(), self.request("GET",path+"/output"))
            self.request("POST",path+"/save",{},expected=400)
        self.assertEqual(original,self.image.read_bytes())

    def test_background_export(self):
        event=threading.Event()
        def pause(*args,**kwargs):
            event.wait(15)
            return media.render(*args,**kwargs)
        with patch("server.ROOT",self.folder),patch("server.render",side_effect=pause):
            status=self.request("POST","/api/jobs",dict(source="sample",settings=dict(scale=1,format="jpg"),
                                                       autoSave=True),expected=202)
            try:
                current=self.request("GET","/api/studio")["active"]
                self.assertEqual(status["id"],current["id"])
                self.assertTrue(current["autoSave"])
            finally:
                event.set()
            job=self.wait("/api/jobs/"+status["id"])
            self.assertEqual(job["state"],"done")
            self.assertIsNone(self.request("GET","/api/studio")["active"])
            target=self.folder/"exports"/job["savedName"]
            self.assertEqual(job["bytes"],target.stat().st_size)
            self.assertEqual(media.inspect(target)["width"],1586)

    def test_large_local_video(self):
        # A valid padding atom creates a sparse movie over 2 GiB without filling the drive.
        path=self.folder/"large clip.mp4"
        with path.open("wb") as f:
            if os.name=="nt":
                import ctypes
                import msvcrt
                count=ctypes.c_uint32()
                if not ctypes.windll.kernel32.DeviceIoControl(
                        ctypes.c_void_p(msvcrt.get_osfhandle(f.fileno())),0x900c4,
                        None,0,None,0,ctypes.byref(count),None):
                    self.skipTest("Sparse files unavailable")
            f.write(self.clip.read_bytes())
            f.write((2**31).to_bytes(4,"big")+b"free")
            f.truncate(f.tell()+2**31-8)
        src=self.request("POST","/api/local",{"path":str(path)},expected=201)
        self.assertGreater(src["bytes"],2**31)
        self.assertEqual(self.server.sources[src["id"]][1],path)
        self.assertFalse((self.folder/(src["id"]+".media")).exists())
        result=self.finished(self.job(src["id"],dict(scale=2,audio=False)))
        self.assertFalse(media.inspect(result)["audio"])
        self.assertEqual(path.stat().st_size,src["bytes"])

    def test_local_rejections(self):
        for p in ["../clip.mp4",str(self.folder),r"\\host\video.mp4","https://example.org/clip.mp4",
                  str(self.image)+":more.jpg",str(self.folder/"no.exe")]:
            self.request("POST","/api/local",{"path":p},expected=400)
        self.request("POST","/api/local",{"path":str(self.image)},headers={"X-FrameLift":""},expected=403)
        path=self.folder/"updated.png"
        path.write_bytes(self.image.read_bytes())
        src=self.request("POST","/api/local",{"path":str(path)},expected=201)
        path.write_bytes(b"replacement")
        self.request("POST","/api/jobs",dict(source=src["id"]),expected=400)
        self.assertEqual(path.read_bytes(),b"replacement")

    def test_stack_and_resolution(self):
        image=dict(width=3840,height=2160,video=False)
        opts=media.settings(image,dict(scale=5,passes=30,intensity=180,retention=50,repeatTone=False,
                            overrides={"3":{"tone":145,"intensity":167,"linkSkin":False,"skin":49}}))
        self.assertEqual((opts["width"],opts["height"]),(19200,10800))
        self.assertEqual(media.working_size(image,opts,True)[0],1920)
        self.assertEqual(media.working_size(image,dict(opts,fullPreview=True),True)[0],3840)
        args=media.neural_args(opts,False,False)
        for opt in ["p2.intensity=90","p2.tone=0","p3.intensity=167","p3.skin=49","p3.tone=145","p30.tone=0"]:
            self.assertIn(opt,args)
        for invalid in (dict(model="other"),dict(passes=31),dict(intensity=201),dict(temporal=1),
                        dict(passes=3,overrides={"4":{}}),dict(passes=2,overrides={"2":{"style":3}}),
                        dict(format="webp",scale=5)):
            with self.assertRaises(media.MediaError):
                media.settings(image,invalid)

    def test_images(self):
        src=self.upload(self.image)
        for fmt in ("png","webp","jpg"):
            path=self.job(src["id"],dict(format=fmt,scale=5,contrast=6))
            out=self.finished(path)
            info=media.inspect(out)
            self.assertEqual((info["width"],info["height"]),(960,640))
            if fmt!="jpg":
                rgba=sp.check_output([*media.FLAGS,"-i",out,"-f","rawvideo","-pix_fmt","rgba","pipe:1"])
                self.assertEqual(set(rgba[3::4]),{102})
        self.assertFalse(self.upload(out)["video"])

    def test_video(self):
        src=self.upload(self.clip)
        self.assertTrue(src["audio"])
        for fmt in ("mp4","webm"):
            path=self.job(src["id"],dict(format=fmt,scale=2))
            out=self.finished(path)
            info=media.inspect(out)
            self.assertEqual((info["width"],info["height"]),(320,180))
            self.assertTrue(info["audio"])
            self.assertEqual(info["fps"],"12")
            self.assertAlmostEqual(info["duration"],1,delta=.1)
            part=self.request("GET",path+"/output",headers={"Range":"bytes=1-127"},expected=206)
            self.assertEqual(part,out.read_bytes()[1:128])
            self.assertEqual(self.request("GET",path+"/frame")[:4],b"RIFF")
        self.assertIn(path.rsplit("/",1)[1], [j["id"] for j in self.request("GET","/api/studio")["history"]])

    def test_seek_and_trim(self):
        src=self.request("POST","/api/local",{"path":str(self.clip)},expected=201)
        for engine in (["lanczos","nr"] if media.has_nr() else ["lanczos"]):
            values=dict(scale=2,start=0.25,length=0.5,engine=engine)
            job=self.job(src["id"],values)
            out=self.finished(job)
            info=media.inspect(out)
            self.assertAlmostEqual(info["duration"],0.5,delta=0.05)
            self.assertTrue(info["audio"])
            self.assertNotEqual(self.request("GET",job+"/original"),self.request("GET","/api/original/"+src["id"]))
            frames=sp.check_output(["ffprobe","-v","error","-count_frames","-select_streams","v:0",
                                    "-show_entries","stream=nb_read_frames","-of","csv=p=0",out])
            self.assertEqual(int(frames),6)
        self.request("POST","/api/jobs",dict(source=src["id"],settings=dict(start=1)),expected=400)

    def test_preview_and_settings(self):
        src=self.upload(self.clip)
        frames=[]
        for sharpness in (0,90):
            path=self.job(src["id"],dict(sharpness=sharpness),True)
            self.assertEqual(self.wait(path)["state"],"done")
            frames.append(self.request("GET",path+"/output"))
        self.assertNotEqual(*frames)
        self.assertFalse(any(j["preview"] for j in self.request("GET","/api/studio")["history"]))

    def test_amf_on_supported_hardware(self):
        if not self.server.amf:
            self.skipTest("AMD Video SR unavailable")
        for path, fmt in ((self.image, "png"), (self.clip, "mp4")):
            src = self.upload(path)
            out = self.finished(self.job(src["id"],dict(scale=5,engine="amf",format=fmt)))
            info = media.inspect(out)
            self.assertEqual(info["width"],5*src["width"])
            self.assertEqual(info["height"],5*src["height"])
            self.assertEqual(info["audio"],src["audio"])
            self.assertEqual(info["alpha"],src["alpha"])

    def test_cancel(self):
        path=self.job("sample",dict(scale=5))
        self.request("DELETE",path)
        self.assertEqual(self.wait(path)["state"],"cancelled")
        self.request("GET",path+"/output",expected=400)

    def test_bad_inputs(self):
        for values in ({"scale":0},{"scale":True},{"scale":7},{"format":"../abc"},{"engine":"none"},
                       {"contrast":"0,evil"},{"denoise":101},{"quality":-99},{"passes":0}):
            self.request("POST","/api/jobs",dict(source="sample",settings=values),expected=400)
        self.request("POST","/api/upload?name=test.png",b"not an image",expected=400)
        self.request("POST","/api/upload?name=bad.ps1",b"test",expected=400)
        self.request("GET","/.runtime/verified.json",expected=404)
        self.request("GET","/api/studio",headers={"Host":"example.com"},expected=403)
        self.request("POST","/api/jobs",dict(source="sample"),headers={"Origin":"https://other.example"},expected=403)
        self.request("POST","/api/jobs",dict(source="sample"),headers={"X-FrameLift":""},expected=403)
        with patch("media.has_nr",return_value=False):
            self.request("POST","/api/jobs",dict(source="sample",settings={"engine":"nr"}),expected=400)
        with self.assertRaises(media.MediaError):
            media.settings(dict(width=3840,height=2160,video=True),dict(scale=5))

    def test_real_neural_render_if_installed(self):
        if not media.has_nr():
            self.skipTest("DLSSNR-AMD has not passed local verification")
        original=self.finished(self.job("sample",dict(scale=1)))
        before=original.read_bytes()
        result=self.finished(self.job("sample",dict(scale=1,engine="nr")))
        self.assertNotEqual(before,result.read_bytes())
        self.assertEqual(media.inspect(result)["width"], self.server.sources["sample"][0]["width"])

    def test_real_neural_video_if_installed(self):
        if not media.has_nr():
            self.skipTest("DLSSNR-AMD has not passed local verification")
        src = self.upload(self.clip)
        out = self.finished(self.job(src["id"],dict(scale=5,engine="nr",passes=2,temporal=True,
                                overrides={"2":{"style":2,"tone":125}})))
        info = media.inspect(out)
        self.assertEqual((info["width"],info["height"]),(800,450))
        self.assertTrue(info["audio"])
        self.assertEqual(info["fps"],"12")
        frames = sp.check_output(["ffprobe","-v","error","-count_frames","-select_streams","v:0",
                                  "-show_entries","stream=nb_read_frames","-of","csv=p=0",out])
        self.assertEqual(int(frames),12)


if __name__=="__main__":
    unittest.main()
