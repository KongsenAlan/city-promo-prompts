"""Static Songti/DIN compositor. Local motion goes below the type."""
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from timing import decoded, read_json, require

STYLE = {"cn_font": "/System/Library/Fonts/Supplemental/Songti.ttc", "cn_index": 6,
         "en_font": "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf",
         "en_index": 0, "cn_size": 72, "cn_step": 82, "cn_y": 248,
         "en_size": 39, "en_tracking": 1.2, "en_baseline": 352}


def font(root, options, lang, k):
    path = root / options[lang+"_font"]
    require(path.is_file(), f"请在项目.json 全局指定可用的 {lang} 字体和字面索引，未找到 {path}")
    return ImageFont.truetype(str(path), round(options[lang+"_size"]*k),
                              index=int(options[lang+"_index"]))


def lettering(root, style, row, size):
    """Return a cropped RGBA overlay, keeping CJK cell centres and Latin baseline fixed."""
    cn = row["中文"].strip()
    en = row["英文"].strip().upper().replace("’", "'")
    require(cn and en, f'{row["编号"]} 请填中英文字幕')
    require(row["字色"] in ("浅","深"), "字色应为浅或深")
    dark = row["字色"]=="深"
    w,h = size
    k = w/1920*3
    mask = Image.new("L", (w*3, round(.46*h*3)))
    draw = ImageDraw.Draw(mask)
    cx = mask.width/2
    cnf, enf = (font(root,style,lang,k) for lang in ("cn","en"))
    widths = [round(style["cn_step"]*k*(.78 if c=="·" else 1)) for c in cn]
    gap = style["en_tracking"]*k
    lens = [enf.getlength(c)+gap for c in en]
    require(max(sum(widths),sum(lens)-gap)<.94*mask.width,
            f'{row["编号"]} 超出字幕安全宽度，请精简文案或统一调整全片版式')
    x,cy = round(cx-sum(widths)/2),round(style["cn_y"]*k)
    for c,cw in zip(cn,widths):
        if c=="·":
            mx,r = x+cw/2,2.6*k
            draw.ellipse((mx-r,cy-r,mx+r,cy+r),fill=255)
        else:
            a,b,c2,d = cnf.getbbox(c)
            draw.text((round(x+(cw-a-c2)/2),round(cy-(b+d)/2)),c,
                      font=cnf,fill=255,stroke_width=round(.26*k))
        x += cw
    x = cx-(sum(lens)-gap)/2
    y = style["en_baseline"]*k
    for c,cw in zip(en,lens):
        if c=="·":
            mx,my,r = x+(cw-gap)/2,y-13.5*k,1.95*k
            draw.ellipse((mx-r,my-r,mx+r,my+r),fill=255)
        else:
            draw.text((round(x),round(y)),c,font=enf,anchor="ls",fill=255)
        x += cw
    bounds = mask.getbbox()
    require(bounds is not None, "字幕没有可见字形，请核对字体与文字")
    a,b,c,d = bounds
    require(b>0 and d<mask.height, "文字被裁切，检查全局坐标")
    mask = mask.resize((w,mask.height//3),Image.Resampling.LANCZOS)
    shadow = mask.filter(ImageFilter.GaussianBlur(max(.5,4*w/1920)))
    box = shadow.getbbox()
    layer = Image.new("RGBA",mask.size,(243,243,243) if dark else (0,0,0))
    layer.putalpha(shadow.point(lambda x: round(x*(.48 if dark else .96))))
    face = Image.new("RGBA",mask.size,(23,22,18) if dark else (255,247,234))
    face.putalpha(mask)
    return Image.alpha_composite(layer,face).crop(box),box[:2]


def guide(im):
    w,h = im.size
    r = ((8/9)**2+.214**2)/.428
    points = [(x,h*(.484+r-math.sqrt(r*r-((2*x/w-1)*8/9)**2))) for x in range(w)]
    draw = ImageDraw.Draw(im)
    draw.line(points, fill="#063a30",width=max(3,w//300))
    for start in range(0,w,max(12,w//36)):
        draw.line(points[start:start+max(7,w//60)],fill="#77ffdc",width=max(1,w//600))


def load_image(path, size, mode="RGB", crop=False):
    with Image.open(path) as f:
        image = ImageOps.exif_transpose(f)
        if mode=="RGBA":
            require("A" in image.getbands() or "transparency" in image.info,
                    f"移动图层需要透明通道 {path}")
        if not crop:
            require(abs(image.width*9-image.height*16)<=16, f"图层应与底图同为 16:9 {path}")
        return ImageOps.fit(image.convert(mode),size,method=Image.Resampling.LANCZOS)


def layers(root,row,size):
    if not row["动效"]:
        return []
    specs = read_json(root/row["动效"])
    require(isinstance(specs,list), "动效文件应为数组")
    result = []
    for item in specs:
        kind = item["type"]
        require(kind in ("move","dim"), "动效支持 move、dim 或自定义逐帧画面")
        start,end = item.get("range",[0,1])
        require(0<=start<end<=1, "动效区间须在 0 与 1 之间")
        if kind=="move":
            data = load_image(root/item["file"],size,"RGBA")
            require(data.getbbox() is not None, "移动图层全透明")
            points = item.get("path", [[0,0],[0,0]])
            require(2<=len(points)<=4 and all(len(pt)==2 for pt in points),
                    "位移路径应有 2 到 4 个坐标对")
        else:
            data = load_image(root/item["file"],size,"L")
            require(0<=item.get("min",.67)<=1, "min 亮度比例需在 0 与 1 之间")
        result.append((item,data,start,end))
    return result


def animate(base, parts, u):
    image = base.copy()
    for item, layer, start, end in parts:
        f = min(1,max(0,(u-start)/(end-start)))
        if item["type"]=="dim":
            strength = (1-item.get("min",.67))*math.sin(math.pi*f)**2
            if strength>1e-6:
                image.paste((0,0,0),(0,0,*image.size),layer.point(lambda a:round(a*strength)))
        else:
            path = item.get("path",[[0,0],[0,0]])
            if item.get("ease",True):
                f = f*f*(3-2*f)
            while len(path)>1:
                path = [[a+(b-a)*f for a,b in zip(p,q)] for p,q in zip(path,path[1:])]
            pos = tuple(round(c*image.width/1920) for c in path[0])
            image.paste(layer,pos,layer)
    return image


def make_frame(root, settings, row, size):
    """Prepare once per shot. A frame directory can hold verified, title-free VFX renders."""
    if row["画面"]=="@母版":
        require(not (row["中文"] or row["英文"] or row["动效"]),
                f'{row["编号"]} 原字幕已入画，编辑时将画面列换成无字底图并填入新字幕')
        info = settings["_base_timing"]
        i = int(row["编号"])
        x,y = info["edges"][i:i+2]
        current, last, stream = -1, None, None
        def original(n, elapsed, u):
            nonlocal current, last, stream
            require(n>=current, "母版采样应按时间递增")
            if stream is None:
                # A still starts directly on the requested frame. Rendering starts at 0.
                stream = decoded(root/"定稿底本.mp4",*size,start=info["pts"][x+n],
                                 count=1 if n else y-x)
                current = n-1
            while current<n:
                sample = next(stream, None)
                require(sample is not None, "定稿底本提前结束")
                last = Image.fromarray(sample)
                current += 1
            return last.copy()
        return original
    path = root/row["画面"]
    require(row["画面"] and path.exists(), f'{row["编号"]} 缺少无字底图或帧目录 {path}')
    seq = path.is_dir()
    base = None if seq else load_image(path,size,crop=True)
    stack = layers(root,row,size)
    title,pos = lettering(root,settings["style"],row,size)

    def draw(frame_no, elapsed, u):
        src = load_image(path/f"{frame_no:04}.png", size) if seq else base
        image = animate(src,stack,u)
        # Insert shot-specific, project-owned physics or perspective code here.
        # elapsed is local time in seconds. u goes from the first to the last visible sample.
        image.paste(title,pos,title)
        return image
    return draw
