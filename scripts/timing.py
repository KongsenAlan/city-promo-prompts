"""Frame-accurate timing and soundtrack primitives. pts and edges include the exclusive end."""
import hashlib
import json
import subprocess as sp
from fractions import Fraction
from pathlib import Path

import numpy as np

T = 60000
FF = ["ffmpeg", "-nostdin", "-v", "error", "-xerror"]
MASTER = Path(__file__).resolve().parents[1] / "references" / "重庆的弧度.mp4"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for buf in iter(lambda: f.read(1024 * 1024), b""):
            h.update(buf)
    return h.hexdigest()


def probe(path, *args):
    return json.loads(sp.check_output(["ffprobe", "-v", "error", *args, "-of", "json", path]))


def video_info(path):
    info = probe(path, "-select_streams", "v:0", "-show_entries",
                 "stream=width,height,codec_name,pix_fmt,color_space,time_base,duration_ts:"
                 "frame=pts,key_frame")
    v = info["streams"][0]
    unit = Fraction(v["time_base"]) * T
    pts = [round(f["pts"] * unit) for f in info["frames"]]
    require(pts and pts[0] == 0, "视频首帧时间应为零")
    pts.append(round(int(v["duration_ts"]) * unit))
    require(all(a < b for a,b in zip(pts, pts[1:])), "视频时间戳异常")
    keys = [i for i,f in enumerate(info["frames"]) if f["key_frame"]]
    return v, pts, keys


def decoded(path, w=320, h=180, start=0, count=None):
    seek = ["-ss",f"{max(0,start/T-.0001):.8f}"] if start else []
    limit = ["-frames:v",str(count)] if count else []
    cmd = FF + seek + ["-i", path, "-map", "0:v:0", *limit, "-vf", f"scale={w}:{h}:flags=area",
                "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    with sp.Popen(cmd, stdout=sp.PIPE) as p:
        try:
            while True:
                data = p.stdout.read(w*h*3)
                if not data:
                    break
                yield np.frombuffer(data, np.uint8).reshape(h, w, 3)
        finally:
            p.stdout.close()
        require(p.wait() == 0, "解码失败")


def audio_info(path):
    audio = probe(path, "-select_streams", "a:0", "-show_entries",
                  "stream=codec_name,sample_rate,channels,duration,time_base:packet=pts")
    require(audio.get("streams"), f"{path} 缺少音轨")
    a = audio["streams"][0]
    stamp = Fraction(a["time_base"])
    identity = sp.check_output(FF + ["-i", path, "-map", "0:a:0", "-c:a", "copy",
                                    "-f", "hash", "-"]).decode().strip()
    return a, [int(x["pts"])*stamp for x in audio["packets"]], identity


def delta(a, b):
    return float(np.abs(a.astype(np.int16)-b).mean())


def validate(t):
    pts, edges = t["pts"], t["edges"]
    require(t["ticks_per_second"] == T and len(edges) >= 2, "时间基或镜头表不正确")
    for seq in (pts, edges):
        require(seq[0] == 0 and all(type(k) is int and j < k for j,k in zip(seq,seq[1:])),
                "时间点与分镜边界必须是从零开始的严格递增整数")
    require(edges[-1] == len(pts)-1, "帧范围不完整")
    return t


def extract(master=MASTER):
    """Check the approved release using both visible hard cuts and key frames."""
    v, pts, keys = video_info(master)
    old, edges, count = None, [], 0
    for i, frame in enumerate(decoded(master)):
        if old is None or delta(frame,old)>12:
            edges.append(i)
        old = frame
        count += 1
    require(len(edges)==51 and count==1178 and count==len(pts)-1
            and edges==keys and pts[-1]==1179700, "与定稿的镜头、帧数或时基不符，请核查母版")
    audio, _, audio_hash = audio_info(master)
    require(audio["codec_name"] == "aac" and (v["width"],v["height"]) == (1920,1080),
            "母版格式不符")
    return validate(dict(ticks_per_second=T, source_sha256=digest(master),
                         audio_hash=audio_hash, pts=pts, edges=edges+[count]))


def recut(cut_file):
    """Quantize a new beat sheet at 60 fps."""
    seconds = read_json(cut_file)
    require(isinstance(seconds,list) and len(seconds)>1 and seconds[0]==0,
            "切点 JSON 是从 0 到片尾秒数的数组")
    edges = [round(Fraction(str(t))*60) for t in seconds]
    require(all(a<b for a,b in zip(edges,edges[1:])), "新曲切点须严格递增，量化后至少间隔一帧")
    return validate(dict(ticks_per_second=T, pts=list(range(0,edges[-1]*1000+1,1000)),
                         edges=edges, requested_seconds=seconds))


def expression(pts):
    # Sparse corrections to a nominal 60 fps time grid, preserving half-frames.
    terms = ["1000*N"]
    for i,(a,b) in enumerate(zip(pts,pts[1:-1]), 1):
        d = b-a-1000
        if d:
            terms.append(f"{d:+d}*gte(N,{i})")
    return "".join(terms)


def soundtrack(source, output, t):
    default = "source_sha256" in t
    if default:
        require(digest(source)==t["source_sha256"], "母版文件与时间轴不匹配")
    seconds = t["pts"][-1]/T
    args = ["-c:a","copy"] if default else [
        "-af", f"aresample=48000,atrim=duration={seconds:.9f},asetpts=PTS-STARTPTS",
        "-c:a","aac","-b:a","256k","-ac","2"]
    sp.run(FF + ["-n","-i",source,"-map","0:a:0","-map_metadata","-1",*args,
                 "-movie_timescale","240000",output], check=True)
    a, stamps, identity = audio_info(output)
    require(abs(float(a["duration"])-seconds)<.001, "配乐长度与时间表不符，检查尾点与可用音频")
    if default:
        require(identity==t["audio_hash"] and stamps==audio_info(source)[1],
                "未能无损保留母版的音轨和包时间戳")
    t["audio_hash"] = identity
