#!/usr/bin/env python3
"""Create an independent city film, render one or more shots, or verify a full export."""
import argparse
import csv
import os
import shutil
import subprocess as sp
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
from picture import make_frame, guide, STYLE
from timing import (T, FF, MASTER, extract, read_json, validate, save, recut, require,
                    soundtrack, expression, video_info)

FIELDS = "编号 中文 英文 字色 画面 动效 出处 许可 说明".split()


def init(args):
    dest = args.project.resolve()
    require(not dest.exists(), f"目录已存在，另选新目录 {dest}")
    require(not args.cuts or args.music, "指定 --cuts 时请一同提供 --music")
    require(not (args.edit_master and args.music), "改母版沿用原声，重配音乐请单建工程")
    require(args.city.strip(), "请输入城市名")
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        root = Path(tmp)/"project"
        for name in ("脚本","画面","动效","预览","输出"):
            (root/name).mkdir(parents=True)
        if args.cuts:
            t = recut(args.cuts)
        else:
            t = validate(read_json(MASTER.with_name("时间轴.json")))
            if args.music:
                # Preserve every video timestamp while replacing the entire soundtrack.
                t = {key:t[key] for key in ("ticks_per_second","edges","pts")}
            else:
                require(MASTER.is_file(), "缺少参考原片，请完整下载仓库或用 --music 指定配乐")
        soundtrack(args.music.resolve() if args.music else MASTER,root/"配乐.m4a",t)
        if args.edit_master:
            shutil.copyfile(MASTER, root/"定稿底本.mp4")
        save(root/"时间轴.json", t)
        save(root/"项目.json", {"city":args.city,"style":STYLE,
                              "music_source":args.music.name if args.music else MASTER.name,
                              "music_permission":"待核实"})
        with (root/"镜头.csv").open("w",encoding="utf-8-sig",newline="") as f:
            w = csv.writer(f)
            w.writerow(FIELDS+["入点秒","出点秒","起始帧","帧数"])
            for i in range(len(t["edges"])-1):
                x,y = t["edges"][i:i+2]
                timing = [f'{t["pts"][x]/T:.6f}',f'{t["pts"][y]/T:.6f}',x,y-x]
                if args.edit_master:
                    row = [f"{i:02d}","","","浅","@母版","","重庆的弧度.mp4","沿用原记录，待核","含原字幕"]
                else:
                    row = [f"{i:02d}","","","浅",f"画面/{i:02d}.png","","","",""]
                w.writerow(row+timing)
        for fn in ("film.py","timing.py","picture.py","quality.py"):
            shutil.copyfile(Path(__file__).with_name(fn),root/"脚本"/fn)
        license_path = Path(__file__).resolve().parents[1]/"LICENSE"
        if license_path.is_file():
            shutil.copyfile(license_path,root/"LICENSE")
        root.rename(dest)
    print(f'{dest}　{len(t["edges"])-1} 镜，{len(t["pts"])-1} 帧，{t["pts"][-1]/T:.6f} 秒')


def project(root):
    t = validate(read_json(root/"时间轴.json"))
    cfg = read_json(root/"项目.json")
    with (root/"镜头.csv").open(encoding="utf-8-sig",newline="") as f:
        records = csv.DictReader(f)
        require(set(FIELDS).issubset(records.fieldnames or []),"镜头表缺列")
        rows = list(records)
    require([r["编号"] for r in rows]==[f"{i:02d}" for i in range(len(t["edges"])-1)],
            "镜头表的编号、数量或顺序与时间轴不符")
    if any(r["画面"]=="@母版" for r in rows):
        from timing import digest
        require(digest(root/"定稿底本.mp4")==t.get("source_sha256"), "定稿底本与原时间轴不符")
        cfg["_base_timing"] = t
    return t,cfg,rows


def selection(tokens, count):
    numbers = set()
    for s in tokens:
        a,sep,b = s.partition("-")
        lo,hi = int(a),int(b) if sep else int(a)
        require(0<=lo<=hi<count, f"无效的镜号 {s}")
        numbers.update(range(lo,hi+1))
    return sorted(numbers)


def spans(numbers, context, count):
    result = []
    for i in numbers:
        a,b = max(i-context,0),min(i+context+1,count)
        if result and a < result[-1][1]:
            result[-1][1] = max(b,result[-1][1])
        else:
            result.append([a,b])
    return result


def fresh(path):
    candidate,j = path,1
    while candidate.exists():
        j += 1
        candidate = path.with_name(f"{path.stem}-v{j:02d}{path.suffix}")
    return candidate


def windows(t, first, stop, speed):
    """Local PTS for the selected range. Slow mode resamples each source interval."""
    pts,edges = t["pts"],t["edges"]
    x,y = edges[first],edges[stop]
    times = [(pts[n]-pts[x])*speed+(pts[n+1]-pts[n])*j
             for n in range(x,y) for j in range(speed)]
    times.append((pts[y]-pts[x])*speed)
    keys = [(n-x)*speed for n in edges[first:stop]]
    return times,keys,pts[x]


def frames(root, cfg, rows, t, a, b, size, speed):
    p,e = t["pts"],t["edges"]
    for i in range(a,b):
        draw = make_frame(root,cfg,rows[i],size)
        x,y = e[i:i+2]
        for n in range(x,y):
            for j in range(speed):
                elapsed = p[n]-p[x]+(p[n+1]-p[n])*j/speed
                u = min(1, elapsed/max(1,p[y-1]-p[x]))
                yield draw(n-x,elapsed/T,u)


def encode(root, cfg, rows, t, a, b, size, speed, final):
    pts, keys, start = windows(t,a,b,speed)
    name = (f"{a:02d}" if b==a+1 else f"{a:02d}-{b-1:02d}") + ("_原速" if speed==1 else "_四倍慢放")
    dest = fresh(root/"输出"/"成片.mp4" if final else root/"预览"/(name+".mp4"))
    vf = ("settb=1/60000,setpts='"+expression(pts)+"',"
          "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p")
    cmd = FF + ["-n","-f","rawvideo","-pix_fmt","rgb24","-video_size",f"{size[0]}x{size[1]}",
                "-framerate","60","-i","pipe:0"]
    if speed==1:
        cmd += ["-i", root/"配乐.m4a","-map","0:v:0","-map","1:a:0"]
        if final:
            cmd += ["-c:a","copy"]
        else:
            cmd += ["-af",f"atrim=start={start/T:.9f}:duration={pts[-1]/T:.9f},asetpts=PTS-STARTPTS",
                    "-c:a","aac","-b:a","192k"]
    else:
        cmd += ["-an"]
    force = "expr:"+"+".join(f"eq(n,{k})" for k in keys)
    cmd += ["-vf",vf,"-fps_mode","passthrough","-enc_time_base:v","1:60000",
            "-video_track_timescale","60000","-movie_timescale","240000",
            "-c:v","libx264","-preset","fast" if final else "veryfast",
            "-crf","15" if final else "17","-bf","0","-g","240","-force_key_frames",force,
            "-colorspace","bt709","-color_primaries","bt709","-color_trc","bt709",
            "-map_metadata","-1","-metadata","title="+cfg["city"],"-movflags","+faststart"]
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        out = Path(tmp)/"candidate.mp4"
        with sp.Popen(cmd+[out],stdin=sp.PIPE) as proc:
            try:
                for image in frames(root,cfg,rows,t,a,b,size,speed):
                    proc.stdin.write(image.tobytes())
            finally:
                proc.stdin.close()
            require(proc.wait()==0, "FFmpeg 编码失败")
        v,actual,k = video_info(out)
        require(pts[:-1]==actual[:-1] and set(keys).issubset(k),"导出帧时刻或关键帧不符")
        require(pts[-1]==actual[-1],"导出片尾时间不符")
        os.link(out,dest)
    print(dest,flush=True)
    return dest


def run(args):
    if args.command=="init":
        return init(args)
    if args.command=="timeline":
        plan = extract()
        if args.out:
            require(not args.out.exists(), "时间轴输出路径已存在")
            save(args.out,plan)
        else:
            require(plan==read_json(MASTER.with_name("时间轴.json")),"母版与随附时间表不一致")
        print(f'{len(plan["edges"])-1} shots / {len(plan["pts"])-1} frames / {plan["pts"][-1]} ticks')
        return
    from quality import check
    root = args.project.resolve()
    t,cfg,rows = project(root)
    if args.command=="check":
        return check(root,t,cfg,rows,args.video.resolve())
    final = args.command=="render"
    w = args.width if not final else 1920
    require(w>=320 and w%32==0,"宽度需为不小于 320 的 32 倍数")
    size = (w,w*9//16)
    if final:
        dest = encode(root,cfg,rows,t,0,len(rows),size,1,True)
        return check(root,t,cfg,rows,dest)
    selected = selection(args.shots,len(rows))
    if args.command=="still":
        for i in selected:
            a,b = t["edges"][i:i+2]
            p = t["pts"]
            n = (a+b)//2
            image = make_frame(root,cfg,rows[i],size)(n-a,(p[n]-p[a])/T,
                    (p[n]-p[a])/max(1,p[b-1]-p[a]))
            if args.guide:
                guide(image)
            out = fresh(root/"预览"/(f"{i:02d}"+("_参考弧" if args.guide else "_静帧")+".png"))
            image.save(out)
            print(out)
    else:
        require(args.context>=0, "前后镜头数应为非负数")
        for a,b in spans(selected,args.context,len(rows)):
            encode(root,cfg,rows,t,a,b,size,args.slow,False)


def cli():
    main = argparse.ArgumentParser(description="文旅快剪 · 《重庆的弧度》")
    commands = main.add_subparsers(dest="command",required=True)
    cmd = commands.add_parser("timeline",help="从定稿重新测量并核对时间轴")
    cmd.add_argument("--out",type=Path,help="另存新 JSON")
    for verb, helptext in [("init","创建独立工程"),("still","带字静帧"),("preview","选镜预览"),
                           ("render","另存 1080p 全片并校验"),("check","复核导出文件")]:
        cmd = commands.add_parser(verb, help=helptext)
        cmd.add_argument("project",type=Path)
        if verb=="init":
            cmd.add_argument("--city",required=True)
            cmd.add_argument("--edit-master",action="store_true",help="保留重庆母版未点名的镜头")
            cmd.add_argument("--music",type=Path,help="自备配乐，省略 --cuts 时保留全部 51 镜的时间戳")
            cmd.add_argument("--cuts",type=Path,help="新曲对应的切点秒数 JSON 数组，含 0 和片尾")
        elif verb=="check":
            cmd.add_argument("video",type=Path)
        elif verb in ("still","preview"):
            cmd.add_argument("shots",nargs="+",help="镜号或连续范围，例如 04 06 17-19")
            cmd.add_argument("--width",type=int,default=1920 if verb=="still" else 960)
            if verb=="still":
                cmd.add_argument("--guide",action="store_true")
            else:
                cmd.add_argument("--context",type=int,default=0)
                cmd.add_argument("--slow",type=int,choices=(1,4),default=1)
    run(main.parse_args())


if __name__=="__main__":
    try:
        cli()
    except (ValueError, OSError, sp.CalledProcessError, KeyError, IndexError) as e:
        sys.exit(f"文旅快剪未完成　{e}")
