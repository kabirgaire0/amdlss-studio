"""Exercise a live CPU container with public/ mounted at /inputs."""
import http.client
import json
import os
from pathlib import Path
import time


def request(endpoint, body=None, expected=200):
    port=int(os.environ.get("FRAMELIFT_PORT",8766))
    connection=http.client.HTTPConnection("127.0.0.1",port,timeout=15)
    try:
        connection.request("GET" if body is None else "POST","/api/"+endpoint,
                           None if body is None else json.dumps(body),
                           headers={"X-FrameLift":"1","Origin":f"http://127.0.0.1:{port}"})
        response=connection.getresponse()
        data=response.read()
        assert response.status==expected,(response.status,data[:240])
        return json.loads(data) if response.getheader("Content-Type")=="application/json" else data
    finally:
        connection.close()


def run():
    assert request("health")=={"status":"ok"}
    studio=request("studio")
    assert studio["mounted"] and not studio["nr"] and not studio["amf"]
    assert any(f["name"]=="alpine.png" for f in request("local",{"browse":True})["entries"])
    request("local",{"path":"../public/alpine.png"},400)
    source=request("local",{"path":"alpine.png"},201)
    assert source["local"]
    job=request("jobs",dict(source=source["id"],settings=dict(engine="lanczos",scale=2,format="jpg"),
                            autoSave=True),202)
    path="jobs/"+job["id"]
    for _ in range(300):
        job=request(path)
        if job["state"] not in ("running","queued","finishing"):
            break
        time.sleep(.2)
    assert job["state"]=="done" and job.get("savedName"),job
    target=Path(os.environ.get("FRAMELIFT_EXPORTS","exports"))/job["savedName"]
    assert target.read_bytes()==request(path+"/output")
    assert request(path+"/frame").startswith(b"RIFF")
    print("Container health, read-only source, 2x render, preview and host export passed.")


if __name__=="__main__":
    run()
