"""Check the exported bitstream, visible cuts, titles and per-shot source agreement."""
import numpy as np
from PIL import Image,ImageDraw
from picture import make_frame
from timing import T, require, video_info, audio_info, decoded, delta, digest, save


def check(root, plan, cfg, rows, video):
    pts, edges = plan["pts"], plan["edges"]
    v, actual, keys = video_info(video)
    require((v["width"],v["height"],v["codec_name"],v["pix_fmt"],v["color_space"])==
            (1920,1080,"h264","yuv420p","bt709"),"成片画幅、编码或色彩空间不符")
    require(actual==pts, "帧时间、数量或片尾不符")
    require(set(edges[:-1]).issubset(keys), "镜头首帧未全部编码为关键帧")
    a, stamps, identity = audio_info(video)
    _, reference_stamps, reference_hash = audio_info(root/"配乐.m4a")
    require(reference_hash==identity==plan["audio_hash"] and stamps==reference_stamps,
            "音轨内容或时间戳与工程配乐不符")
    require(abs(float(a["duration"])-pts[-1]/T)<.001, "音画时长偏差达到 1 毫秒")
    mids = {(x+y)//2:i for i,(x,y) in enumerate(zip(edges,edges[1:]))}
    old, hits, count = None, [], 0
    warnings, review = [], []
    original = decoded(root/"定稿底本.mp4") if "_base_timing" in cfg else None
    inherited = {n for i,r in enumerate(rows) if r["画面"]=="@母版"
                 for n in range(edges[i],edges[i+1])}
    max_change = 0.
    cols = min(5,len(rows))
    sheet = Image.new("RGB",(cols*320,((len(rows)+cols-1)//cols)*200),"#101414")
    pen = ImageDraw.Draw(sheet)
    for n,frame in enumerate(decoded(video)):
        count += 1
        ref = next(original) if original is not None else None
        if n in inherited:
            max_change = max(max_change,delta(frame,ref))
        if old is None or delta(frame,old)>12:
            hits.append(n)
        old = frame
        if frame.mean()<5 or frame.mean()>250:
            warnings.append(f"检查过暗或过亮帧 {n}")
        if n not in mids:
            continue
        i = mids[n]
        x,y = edges[i:i+2]
        elapsed = pts[n]-pts[x]
        if n in inherited:
            target = ref
        else:
            draw = make_frame(root,cfg,rows[i],(1920,1080))
            sample = draw(n-x,elapsed/T,elapsed/max(1,pts[y-1]-pts[x]))
            target = np.asarray(sample.resize((320,180),Image.Resampling.BOX))
        mae = delta(frame,target)
        region = delta(frame[30:65],target[30:65])
        if mae>8 or region>9:
            warnings.append(f"{i:02d} 中间帧与工程重绘差异偏大，核对底图和文字")
        review.append(dict(shot=f"{i:02d}",first=x,stop=y,sample=n,ms=pts[x]*1000/T,
                           frame_mae=round(mae,3),title_band_mae=round(region,3)))
        left,top = (i%cols)*320,(i//cols)*200
        sheet.paste(Image.fromarray(frame),(left,top))
        pen.text((left+6,top+182),f"{i:02d}   {pts[x]/T:.4f} s", fill="#eceada")
    require(count==len(pts)-1, "解码帧数不匹配")
    missing = sorted(set(edges[:-1])-set(hits))
    extra = sorted(set(hits)-set(edges[:-1]))
    if missing or extra:
        warnings.append("相邻帧差阈值 12 检出的切换与计划不同，请原速检查所列帧及前后镜")
    if max_change>4:
        warnings.append("未改镜头存在差异较大的画面，须对照定稿底本检查")
    uncredited = [r["编号"] for r in rows if not r["出处"].strip() or not r["许可"].strip()]
    if uncredited:
        warnings.append("待补来源或许可记录的镜号 "+",".join(uncredited))
    if not cfg.get("music_permission") or cfg.get("music_permission")=="待核实":
        warnings.append("配乐授权状态待核实")
    report = dict(file=video.name,sha256=digest(video),frames=count,shots=len(rows),
                  seconds=pts[-1]/T,all_pts_match=True,shot_keyframes_match=True,
                  audio_hash=identity,audio_packets=len(stamps),audio_timestamps_match=True,
                  cut_threshold=12,detected_cuts=len(hits)-1,missing_frames=missing,
                  extra_frames=extra,inherited_frames=len(inherited),max_inherited_mae=max_change,
                  samples=review,review=warnings)
    folder = root/"输出"/(video.stem+"_校验")
    folder.mkdir(parents=True,exist_ok=True)
    sheet.save(folder/"成片抽帧.jpg", quality=94)
    save(folder/"质检.json",report)
    print(f"时间轴、关键帧和原声一致，帧差检出 {len(hits)-1} 个切换，需人工复核 {len(warnings)} 项。{folder}")
    for message in warnings[:6]:
        print(message)
