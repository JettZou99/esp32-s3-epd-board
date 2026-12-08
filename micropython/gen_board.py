# gen_board.py —— 生成「分钟级时钟 + 课表 + 天气」看板
#   输出: board_preview.png (本地预览, 与屏上像素一致) + board_main.py (设备端单文件脚本)
# 用法: python gen_board.py
# 数据: class_data.json(课表, 含 times 节次时间) + secrets.py(SSID/城市/经纬度)
# 改课表或新增汉字后必须重跑本脚本, 否则字库缺字
import os
import json
import sys
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_PY = os.path.join(HERE, "board_main.py")
OUT_BIN = os.path.join(HERE, "board_fonts.bin")
OUT_PNG = os.path.join(HERE, "board_preview.png")
CLASS_JSON = os.path.join(HERE, "class_data.json")

SS = 1                    # 原生字号渲染(带 FreeType hinting), 竖笔会落到像素栅格上


def _pick_font():
    # 宋体: 只有 12/14/16px 带手工点阵; 更大字号没有点阵, 统一回落到 16px 点阵整数倍放大
    for p in ("C:/Windows/Fonts/simsun.ttc", "C:/Windows/Fonts/simhei.ttf",
              "C:/Windows/Fonts/msyh.ttc"):
        if os.path.exists(p):
            return p
    raise SystemExit("no CJK font found")


FONT_INDEX = 0
FONT_PATH = _pick_font()
# 字号 -> (取模字号, 整数放大倍数)。18/22 用 16px 点阵原尺寸, 52 用 16px 点阵 2 倍
BASE = {14: (14, 1), 16: (16, 1), 18: (16, 1), 22: (16, 1), 52: (16, 3)}
THRESH = 70               # 宋体的 CJK 用内嵌点阵(0/255)不受影响; ASCII 是矢量细笔画,
                          # 阈值 118 会抹掉 2/7/5 的 1px 斜笔和 %, 压到 70 才完整


def render_glyph(ch, size):
    """取目标字号的点阵 -> (w, h, dy, 位图); 位图位 1 = 墨迹, 每行 (w+7)//8 字节
    大于 16px 的档位不用矢量字(细横笔会断), 改为 16px 点阵整数倍放大"""
    bs, k = BASE.get(size, (size, 1))
    pad = bs
    tmp = Image.new("L", (bs * 3, bs * 3), 0)
    ImageDraw.Draw(tmp).text((pad, pad), ch,
                             font=ImageFont.truetype(FONT_PATH, bs, index=FONT_INDEX), fill=255)
    bbox = tmp.getbbox()
    if bbox is None:
        sw = max(2, bs // 4) * k
        return bytes((sw, 1, 0)) + b"\x00" * ((sw + 7) >> 3)
    x0, y0, x1, y1 = bbox
    padx = max(1, round(bs / 18.0))
    g = tmp.crop(bbox).point(lambda v: 255 if v > THRESH else 0)
    gw, gh = g.size
    gp = g.load()
    w0 = gw + padx * 2
    rowbits = []
    for yy in range(gh):
        row = [0] * w0
        for xx in range(gw):
            if gp[xx, yy]:
                row[padx + xx] = 1
        rowbits.append(row)
    w = w0 * k
    h = gh * k
    bw = (w + 7) >> 3
    rows = bytearray(bw * h)
    for yy in range(gh):
        src = rowbits[yy]
        for rep in range(k):
            base = (yy * k + rep) * bw
            for xx in range(w0):
                if src[xx]:
                    for kk in range(k):
                        xx2 = xx * k + kk
                        rows[base + (xx2 >> 3)] |= 0x80 >> (xx2 & 7)
    y_off = (y0 - pad) * k
    return bytes((w, h, y_off & 0xFF)) + bytes(rows)


def monospace(font, chars):
    """把给定字符补成同一宽度(墨迹居中), 时钟数字跳变时不会左右抖动"""
    ws = [font[c][0] for c in chars if c in font]
    if not ws:
        return font
    W0 = max(ws)
    bw0 = (W0 + 7) >> 3
    out = dict(font)
    for c in chars:
        g = font.get(c)
        if not g:
            continue
        w, h, dy, data = g[0], g[1], g[2], g[3:]
        bw = (w + 7) >> 3
        dx = (W0 - w) >> 1
        rows = bytearray(bw0 * h)
        for r in range(h):
            for x in range(w):
                if data[r * bw + (x >> 3)] & (0x80 >> (x & 7)):
                    xx = x + dx
                    rows[r * bw0 + (xx >> 3)] |= 0x80 >> (xx & 7)
        out[c] = bytes((W0, h, dy)) + bytes(rows)
    return out


def build(chars, size):
    return {ch: render_glyph(ch, size) for ch in "".join(dict.fromkeys(chars))}


def repr_dict(font):
    lines = ["{"]
    for ch, g in font.items():
        body = "".join("\\x%02x" % b for b in g)
        key = ch.replace("\\", "\\\\").replace("'", "\\'")
        lines.append("'%s': b'%s'," % (key, body))
    lines.append("}")
    return "\n".join(lines)


def pack_fonts(F, order):
    """字库打包: BF2 + 每字号 [名长1B, 名, 字形数2B, 数据长4B, 索引(n*8), 点阵]
    索引按码点升序: 码点(2B) w h dy 绝对偏移(3B) —— 设备端只驻留索引, 点阵留在 flash 上按需读"""
    b = bytearray(b"BF2")
    for k in order:
        name = k.encode()
        d = F[k]
        items = sorted(d.items(), key=lambda kv: ord(kv[0]))
        n = len(items)
        body = bytearray()
        idx = bytearray()
        base = len(b) + 1 + len(name) + 2 + 4 + n * 8
        for ch, g in items:
            cp = ord(ch)
            off = base + len(body)
            idx += bytes((cp >> 8, cp & 0xFF, g[0], g[1], g[2] & 0xFF,
                          (off >> 16) & 0xFF, (off >> 8) & 0xFF, off & 0xFF))
            body += g[3:]
        b.append(len(name))
        b += name
        b.append(n & 0xFF)
        b.append(n >> 8)
        dl = len(body)
        b += bytes((dl & 0xFF, (dl >> 8) & 0xFF, (dl >> 16) & 0xFF, (dl >> 24) & 0xFF))
        b += idx
        b += body
    return bytes(b)


def fb_to_png(fb, path, scale=1):
    raw = b"".join(fb) if isinstance(fb, list) else bytes(fb)
    img = Image.frombytes("1", (648, 480), raw)
    if scale > 1:
        img = img.resize((648 * scale, 480 * scale), Image.NEAREST)
    img.convert("L").save(path)


# ---------- 字符池 ----------
NUM = "0123456789"
LATIN = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_"
WEATHER = "晴多云阴雾毛毛雨小中大阵暴雪雷冻米阵雹"
DIRS = "北东南西北"
STATE = "已结束进行中未开始"
TITLE = ("已连接好好学习 天天向上星期今日推荐阅读本月日历每日科普成语一言表第"
         "节次时间课程状态体感湿度风级大众年月日周农历加油少年"
         "《》——，。！？：、（）")
POOL14 = NUM + ":- ~°%～" + TITLE + LATIN + STATE + WEATHER + "早中晚第气温降水空优良轻中度一二三四五六日"
POOL16 = NUM + ":- ~°%～" + TITLE + LATIN + STATE + WEATHER + DIRS + "降水空气优良轻中度一二三四五六日"
POOL18 = NUM + ":- ~°%" + TITLE + STATE + WEATHER + DIRS
POOL22 = NUM + "《》，。！？° " + WEATHER
POOL52 = NUM + "°C"
LUNAR = "农历正月二三四五六七八九十冬腊廿初前后卅"
JIEQI_CH = "".join(("小寒", "大寒", "立春", "雨水", "惊蛰", "春分", "清明", "谷雨",
                   "立夏", "小满", "芒种", "夏至", "小暑", "大暑", "立秋", "处暑",
                   "白露", "秋分", "寒露", "霜降", "立冬", "小雪", "大雪", "冬至"))


def main():
    sys.path.insert(0, HERE)
    import board_layout as L
    import wb_lunar

    with open(CLASS_JSON, encoding="utf-8-sig") as fp:
        raw = json.load(fp)

    # ---- 课表字符 ----
    cchars = {}
    for row in raw.get("rows", []):
        for cell in row:
            for t in (cell if isinstance(cell, (list, tuple)) else [cell]):
                if isinstance(t, str):
                    for ch in t:
                        cchars[ch] = 1
    for w in raw.get("weekdays", []):
        cchars["周" + w] = 1
    for p in raw.get("periods", []):
        for ch in str(p):
            cchars[ch] = 1
    for t in (raw.get("break") or []):
        if isinstance(t, str):
            for ch in t:
                cchars[ch] = 1
    for ch in str(raw.get("break_label", "")):
        cchars[ch] = 1
    cc = "".join(cchars)
    print("课表字符 %d 个" % len(cc))

    # ---- 每日内容(科普/成语/一言) ----
    with open(os.path.join(HERE, "daily.json"), encoding="utf-8-sig") as fp:
        DAILY = json.load(fp)
    sci = "".join(DAILY["sci"])
    idi_w = "".join(w for w, _ in DAILY["idi"])
    idi_m = "".join(m for _, m in DAILY["idi"])
    quo = "".join(DAILY["quote"])
    book_t = "".join(t for t, _ in DAILY["book"])
    book_q = "".join(q for _, q in DAILY["book"])
    print("每日内容: 科普 %d 言 / 成语 %d 条 / 一言 %d 句 / 书目 %d 本"
          % (len(DAILY["sci"]), len(DAILY["idi"]), len(DAILY["quote"]), len(DAILY["book"])))

    pools = {
        "f14": POOL14 + cc + sci + idi_m + LUNAR + quo + book_q,
        "f16": POOL16 + cc + sci + idi_m + quo + book_q + book_t + LUNAR + JIEQI_CH,
        "f18": POOL18 + cc + LUNAR,
        "f22": POOL22 + idi_w + book_t,
        "f52": POOL52,
    }
    sizes = {"f14": 14, "f16": 16, "f18": 18, "f22": 22, "f52": 52}
    G = {}
    for k, pool in pools.items():
        G[k] = build(pool, sizes[k])
    order = ("f14", "f16", "f18", "f22", "f52")
    blob = pack_fonts(G, order)
    with open(OUT_BIN, "wb") as fp:
        fp.write(blob)
    print("字库: " + " ".join("%s=%d" % (k, len(G[k])) for k in order))
    print("fonts:", OUT_BIN, len(blob), "bytes")

    F = L.load_fonts(OUT_BIN)          # 与设备端同一套索引/读盘逻辑, 预览即所见

    # ---- 本地预览 ----
    sample = {
        "ssid": "ZKXY_D214", "date": (2026, 12, 7, 0), "wk": "一", "hour": 15, "wkno": 50,
        "hm": "15:42",
        "lunar": wb_lunar.lunar_str(2026, 12, 7) + " " + wb_lunar.jieqi(2026, 12, 7),
        "names6": ["周二", "周三", "周四", "周五", "周六", "周日"],
        "wx": {"cur": 18, "cond": "多云", "tmax": 20, "tmin": 13,
               "hum": 62, "wind": "东", "wlv": 2, "feel": 17, "pop": 0, "aqi": 42,
               "sunrise": "07:02", "sunset": "16:47",
               "hourly": [18, 17, 16, 15, 14, 13, 12, 12, 11, 12, 13, 15],
               "fc": [["晴", 20, 13, 0], ["阴", 19, 12, 0], ["小雨", 17, 11, 60],
                      ["多云", 16, 9, 10], ["晴", 18, 8, 0], ["阴", 15, 7, 20]]},
        "rows": [["第1节", "08:00-08:40", "语文", "已结束"],
                 ["第2节", "08:50-09:30", "数学", "进行中"],
                 ["第3节", "09:50-10:30", "语文", "未开始"],
                 ["第4节", "10:40-11:20", "体育与健康", "未开始"],
                 ["第5节", "13:30-14:10", "道德与法治", "未开始"],
                 ["第6节", "14:20-15:00", "语文", "未开始"]],
        "cal": {"y": 2026, "m": 12, "today": 7, "first": 1, "days": 31},
        "book": DAILY["book"][0],
        "sci": DAILY["sci"][0],
        "idi": DAILY["idi"][0],
        "quote": DAILY["quote"][0],
    }

    # ---- 自检: 把全部内容条目都真画一遍, 画布记录任何缺字就报错 ----
    def variants(base):
        out = []
        for i in range(len(DAILY["sci"])):
            d = dict(base)
            d["sci"] = DAILY["sci"][i]
            d["idi"] = DAILY["idi"][i]
            d["quote"] = DAILY["quote"][i]
            d["book"] = DAILY["book"][i % len(DAILY["book"])]
            out.append(d)
        for i in range(len(DAILY["book"])):
            d = dict(base)
            d["book"] = DAILY["book"][i]
            out.append(d)
        for c in ("晴", "多云", "阴", "小雨", "小雪"):
            d = dict(base)
            d["wx"] = dict(base["wx"],
                           cond=c, fc=[[c, 20, 13, 0], ["阴", 19, 12, 0], ["小雨", 17, 11, 60]])
            out.append(d)
        for wd in ("一", "六", "日"):
            d = dict(base)
            d["wk"] = wd
            d["names6"] = ["周" + wd] * 6
            out.append(d)
        d = dict(base)
        d["cal"] = {"y": 2026, "m": 2, "today": 28, "first": 6, "days": 28}
        out.append(d)
        out.append(base)
        return out

    bad = {}
    cv = None
    for d in variants(sample):
        c2 = L.Canvas()
        L.render(c2, F, d)
        for ch in c2.missing:
            bad.setdefault(ch, 1)
        cv = c2
    if bad:
        raise SystemExit("渲染缺字: %r" % sorted(bad))
    print("渲染自检: PASS (%d 种组合)" % len(variants(sample)))
    fb_to_png(cv.fb, OUT_PNG, 1)
    print("preview:", OUT_PNG)

    # ---- 生成设备脚本 ----
    layout_src = open(os.path.join(HERE, "board_layout.py"), encoding="utf-8").read()
    layout_src = "\n".join(l for l in layout_src.split("\n") if not l.startswith("# board_layout.py"))
    lunar_src = open(os.path.join(HERE, "wb_lunar.py"), encoding="utf-8").read()
    lunar_src = "\n".join(l for l in lunar_src.split("\n") if not l.startswith("# wb_lunar.py"))

    order = ("f14", "f16", "f18", "f22", "f52")
    emit = (DEV_TAIL
            .replace("__LAYOUT__", layout_src)
            .replace("__LUNAR__", lunar_src)
            .replace("__DAILY_SNAPSHOT__", repr(DAILY))
            .replace("__CLASS_SNAPSHOT__", repr(raw)))
    with open(OUT_PY, "w", encoding="utf-8") as fp:
        fp.write(emit)
    print("device script:", OUT_PY, os.path.getsize(OUT_PY), "bytes")


# ============================================================
# 设备端模板
# ============================================================
DEV_TAIL = r"""# board_main.py (auto-generated by gen_board.py) —— 不要手改
# 5.83寸 648x480 黑白墨水屏看板(UC8179): 当前课程卡 + 今日/明日课表 + 天气 + 12h 温度折线
# 刷新策略: 无时钟, 不做分钟级刷新。只在"跨节/课间/午休/放学/跨天/天气变化"时整屏刷一次(约 2s)
# 硬件: ESP32-S3 + UC8179; BUSY=7 RST=8 DC=9 CS=10 MOSI=11 SCK=12 MISO=6
import machine, time, network, socket, gc, ujson, os

try:
    import secrets
    SSID, PWD = secrets.SSID, secrets.PWD
    CITY, LAT, LON, TZ = secrets.CITY, secrets.LAT, secrets.LON, secrets.TZ
except Exception as e:
    print("[secrets] 缺失:", e)
    raise

from uc8179 import EPD

WX_EVERY = 30 * 60        # 天气轮询间隔(秒); 内容没变就不写屏
FULL_EVERY = 10 * 60      # 整屏刷新周期(秒): 定时重写整帧, 压制墨水屏残影
CACHE = "wcache6.json"
FONTS = "board_fonts.bin"

__LAYOUT__

__LUNAR__


# ================= 帧缓冲 / 字库 =================
# 帧缓冲分 48 块(每块 10 行 810B, 见 new_fb): 编译 47KB 脚本后堆里最大的连续块只有几 KB,
# 整帧 38880B 或 4860B 分块都会 MemoryError。分块只是搬运粒度, 屏面数据字节序不变。
# 字库只驻留索引(见布局模块 load_fonts), 点阵按需读 flash —— 全读进 RAM 要 93KB, 撑不住。
FB = new_fb()
gc.collect()
print("[mem] after fb", gc.mem_free())

F = load_fonts(FONTS)
gc.collect()
print("[mem] after fonts", gc.mem_free())
print("[fonts]", " ".join("%s=%d" % (k, v[1]) for k, v in F.items()))
gc.collect()
print("[mem] settled", gc.mem_free())

# ================= 时间工具 =================
WK = ("一", "二", "三", "四", "五", "六", "日")


def now_lt():
    return time.localtime(time.time() + TZ)


def hhmm_of(lt):
    return "%02d:%02d" % (lt[3], lt[4])


def m_of(s):
    # '09:50' -> 590
    try:
        return int(s[0:2]) * 60 + int(s[3:5])
    except Exception:
        return -1


# ================= 课表 =================
DEFAULT_CLASS = __CLASS_SNAPSHOT__


_CLASS = [None]                              # 课表缓存: 每次刷屏重新解析 JSON 会把堆打碎


def load_class():
    if _CLASS[0] is not None:
        return _CLASS[0]
    try:
        with open("class_data.json", "rb") as fp:
            _CLASS[0] = ujson.loads(fp.read().decode("utf-8").lstrip("\ufeff"))
    except Exception as e:
        print("[class] 用内嵌快照:", e)
        _CLASS[0] = DEFAULT_CLASS
    return _CLASS[0]


def cell_name(cell):
    # 单元格: 字符串=单行; 两个字符串=原来要折成两行, 现在课程列只放单行 -> 直接拼起来
    if isinstance(cell, (list, tuple)):
        return "".join(str(x) for x in cell)
    return str(cell)


def today_cells(raw, wd):
    # 返回 [(节次, 开始, 结束, 单元格)]; 周末返回 []
    wds = raw.get("weekdays") or ["一", "二", "三", "四", "五"]
    rows = raw.get("rows") or []
    per = raw.get("periods") or [str(i + 1) for i in range(len(rows))]
    times = raw.get("times") or []
    if wd >= len(wds):
        return []
    out = []
    for i, row in enumerate(rows):
        cell = row[wd] if wd < len(row) else "-"
        t = times[i] if i < len(times) and times[i] else ("", "")
        st = t[0]
        en = t[1] if len(t) > 1 and t[1] else (("%02d:%02d" % divmod(m_of(st) + 40, 60)) if m_of(st) >= 0 else "")
        out.append((str(per[i]) if i < len(per) else str(i + 1), st, en, cell))
    return out


def period_state(cells, minutes):
    # -> (当前节索引或 None, 状态字, 大卡片要展示的节, 下一节文字)
    # state: 休息 / 未开始 / 上课中 / 课间 / 午休 / 已结束
    # 判定必须先看"结束时间": 只看下一节开始会把课间和午休都算成本节在上
    n = len(cells)
    if not n:
        return None, "休息", None, ""
    if minutes < m_of(cells[0][1]):
        return None, "未开始", cells[0], _next_txt(cells, 1)
    for i in range(n):
        p, st, en, _ = cells[i]
        s, e = m_of(st), m_of(en)
        if s < 0:
            continue
        if minutes < s:
            pe = m_of(cells[i - 1][2])
            state = "午休" if (pe >= 0 and s - pe >= 40) else "课间"
            return None, state, cells[i], _next_txt(cells, i + 1)
        if minutes < e:
            return i, "上课中", cells[i], _next_txt(cells, i + 1)
    return None, "已结束", None, ""


def _next_txt(cells, j):
    if j < len(cells):
        p, st, en, cell = cells[j]
        return "下节 %s %s" % (st, cell_name(cell))
    return "今日最后一节"


# ================= 天气 =================
API = ("http://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
       "&daily=temperature_2m_max,temperature_2m_min,sunrise,sunset,weather_code,"
       "precipitation_probability_max"
       "&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,"
       "wind_speed_10m,wind_direction_10m"
       "&timezone=Asia%%2FShanghai&forecast_days=7") % (LAT, LON)
AQI_API = ("http://air-quality-api.open-meteo.com/v1/air-quality?latitude=%s&longitude=%s"
           "&current=us_aqi&timezone=Asia%%2FShanghai") % (LAT, LON)
# 单开一个轻量请求取逐时气温(48 点), 避免主 forecast 的 JSON 变大后解析爆堆
HOURLY_API = ("http://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
              "&hourly=temperature_2m&forecast_days=2&timezone=Asia%%2FShanghai") % (LAT, LON)

WMO = {0: "晴", 1: "晴", 2: "多云", 3: "阴", 45: "雾", 48: "雾",
       51: "小雨", 53: "小雨", 55: "小雨", 56: "冻雨", 57: "冻雨",
       61: "小雨", 63: "中雨", 65: "大雨", 66: "冻雨", 67: "冻雨",
       71: "小雪", 73: "中雪", 75: "大雪", 77: "米雪", 80: "阵雨",
       81: "阵雨", 82: "暴雨", 85: "阵雪", 86: "阵雪",
       95: "雷阵雨", 96: "雷阵雨", 99: "雷阵雨"}
DIR8 = ("北", "东北", "东", "东南", "南", "西南", "西", "西北")
BFT = (1, 6, 12, 20, 29, 39, 50, 62, 75, 89, 103, 118)


def http_get(url, timeout=12):
    try:
        parts = url.split("/", 3)
        host = parts[2]
        path = "/" + parts[3] if len(parts) > 3 else "/"
        ai = socket.getaddrinfo(host, 80)[0][-1]
        s = socket.socket()
        s.settimeout(timeout)
        s.connect(ai)
        s.send(("GET %s HTTP/1.0\r\nHost: %s\r\nUser-Agent: esp32-epd\r\n"
                "Connection: close\r\n\r\n" % (path, host)).encode())
        buf = bytearray()
        while True:
            d = s.recv(1024)
            if not d:
                break
            buf += d
            if len(buf) > 65536:
                break
        s.close()
        i = bytes(buf).find(b"\r\n\r\n")
        if i < 0:
            return None
        return bytes(buf[i + 4:]).decode("utf-8", "ignore")
    except Exception as e:
        print("[http]", e)
        return None


def beaufort(kmh):
    for i, t in enumerate(BFT):
        if kmh < t:
            return i
    return 12


def fetch_hourly(hour):
    # 取"当前小时起 12 个点"的整点气温, 用于温度折线
    body = http_get(HOURLY_API)
    if not body:
        return None
    gc.collect()
    try:
        j = ujson.loads(body)
        arr = j["hourly"]["temperature_2m"]
        del j
        n = len(arr)
        if not n:
            return None
        out = []
        for i in range(12):
            k = hour + i
            if k >= n:
                k = n - 1
            out.append(int(round(float(arr[k]))))
        del arr
        gc.collect()
        return out
    except Exception as e:
        print("[hourly]", e)
        return None


def fetch_wx(hour):
    body = http_get(API)
    if not body:
        return None
    try:
        j = ujson.loads(body)
        cur, dy = j["current"], j["daily"]
        conds = dy["weather_code"]
        mx, mn = dy["temperature_2m_max"], dy["temperature_2m_min"]
        pops = dy["precipitation_probability_max"]
        fc = []                                       # 未来三天: [天气, 最高, 最低, 降水%]
        for k in (1, 2, 3, 4, 5, 6):
            fc.append([WMO.get(int(conds[k]), "阴"),
                       int(round(float(mx[k]))), int(round(float(mn[k]))),
                       int(float(pops[k] or 0))])
        out = {
            "cur": int(round(float(cur["temperature_2m"]))),
            "cond": WMO.get(int(cur["weather_code"]), "阴"),
            "feel": int(round(float(cur["apparent_temperature"]))),
            "hum": int(float(cur["relative_humidity_2m"])),
            "wind": DIR8[int((float(cur["wind_direction_10m"]) + 22.5) // 45) % 8],
            "wlv": beaufort(float(cur["wind_speed_10m"])),
            "pop": int(float(pops[0] or 0)),
            "tmax": int(round(float(mx[0]))),
            "tmin": int(round(float(mn[0]))),
            "sunrise": dy["sunrise"][0][-5:],
            "sunset": dy["sunset"][0][-5:],
            "fc": fc,
        }
        del j
    except Exception as e:
        print("[parse]", e)
        return None
    gc.collect()
    ab = http_get(AQI_API)
    if ab:
        try:
            out["aqi"] = int(ujson.loads(ab)["current"]["us_aqi"])
        except Exception as e:
            print("[aqi]", e)
    gc.collect()
    h = fetch_hourly(hour)
    if h:
        out["hourly"] = h
    return out


def save_cache(d):
    try:
        with open(CACHE, "w") as fp:
            fp.write(ujson.dumps(d))
    except Exception as e:
        print("[cache]", e)


def load_cache():
    try:
        with open(CACHE) as fp:
            return ujson.loads(fp.read())
    except Exception:
        return None


# ================= 周数 / 节气 =================
DAYS_M = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
TERM_N = ("小寒", "大寒", "立春", "雨水", "惊蛰", "春分", "清明", "谷雨",
          "立夏", "小满", "芒种", "夏至", "小暑", "大暑", "立秋", "处暑",
          "白露", "秋分", "寒露", "霜降", "立冬", "小雪", "大雪", "冬至")
TERM_C = (5.4055, 20.12, 3.87, 18.73, 5.63, 20.646, 4.81, 20.1, 5.52, 21.04,
          5.678, 21.37, 7.108, 22.83, 7.5, 23.13, 7.646, 23.042, 8.318, 23.438,
          7.438, 22.36, 7.18, 21.94)


def doy_of(y, mo, dd):
    d = DAYS_M[mo - 1] + dd
    if mo > 2 and (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)):
        d += 1
    return d


def week_no(y, mo, dd, wd):
    # ISO 周数: wd 0=周一; 年首年尾跨年情况简化处理(只用于显示, 不影响逻辑)
    w = (doy_of(y, mo, dd) - wd + 9) // 7
    if w < 1:
        w = 53
    elif w > 53:
        w = 1
    return w


def term_of(y, mo, dd):
    # 寿星通用公式(21 世纪): D = int(Y*0.2422 + C) - int((Y-1)/4), Y=年份后两位
    yy = y % 100
    k = (mo - 1) * 2
    d0 = int(yy * 0.2422 + TERM_C[k]) - int((yy - 1) / 4)
    if dd < d0:                       # 本月第一节气还没到 -> 上个月的中气
        return TERM_N[(k - 1) % 24]
    d1 = int(yy * 0.2422 + TERM_C[k + 1]) - int((yy - 1) / 4)
    if dd >= d1:
        return TERM_N[k + 1]
    return TERM_N[k]


# ================= 日历 / 每日内容 =================
DIM = (0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
DAILY = __DAILY_SNAPSHOT__


def dim_of(y, mo):
    if mo == 2 and (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)):
        return 29
    return DIM[mo]


def cal_of(y, mo, dd, wd):
    # 1 号是周几(0=周一): 由今天的星期回推
    first = (wd - (dd - 1)) % 7
    return {"y": y, "m": mo, "today": dd, "first": first, "days": dim_of(y, mo)}


_ROT = [0]                                   # 每日内容轮换偏移(每次定时整屏 +1)


def daily_of(y, mo, dd):
    doy = doy_of(y, mo, dd) + _ROT[0]
    n = len(DAILY["sci"])
    w, m = DAILY["idi"][doy % len(DAILY["idi"])]
    return {"sci": DAILY["sci"][doy % n],
            "idi": (w, m),
            "quote": DAILY["quote"][doy % len(DAILY["quote"])],
            "book": DAILY["book"][doy % len(DAILY["book"])]}


def row_status(cells, minutes):
    # 逐行状态: 已结束 / 进行中 / 未开始
    out = []
    for p, st, en, name in cells:
        s, e = m_of(st), m_of(en)
        if s < 0:
            out.append((p, "", cell_name(name), "未开始"))
        elif minutes >= e:
            out.append((p, "%s-%s" % (st, en), cell_name(name), "已结束"))
        elif s <= minutes < e:
            out.append((p, "%s-%s" % (st, en), cell_name(name), "进行中"))
        else:
            out.append((p, "%s-%s" % (st, en), cell_name(name), "未开始"))
    return out


# ================= 组数据 =================
def build_data(wx, lt=None):
    lt = lt or now_lt()
    y, mo, dd, wd = lt[0], lt[1], lt[2], lt[6]
    raw = load_class()
    cells = today_cells(raw, wd)
    minutes = lt[3] * 60 + lt[4]
    rows = row_status(cells, minutes)
    if not rows:                                  # 周末: 表格里写一行"今天没有课"
        rows = [("—", "", "今天没有课", "—")]
    jq = jieqi(y, mo, dd)
    d = {"ssid": SSID, "date": (y, mo, dd, wd), "wk": WK[wd], "hour": lt[3],
         "hm": "%02d:%02d" % (lt[3], lt[4]),
         "names6": ["周" + WK[(wd + i) % 7] for i in (1, 2, 3, 4, 5, 6)],
         "lunar": lunar_str(y, mo, dd) + (" " + jq if jq else ""),
         "wkno": week_no(y, mo, dd, wd), "wx": wx, "rows": rows,
         "cal": cal_of(y, mo, dd, wd)}
    d.update(daily_of(y, mo, dd))
    return d


def signature(d):
    # 内容指纹: 只有这些变了才写屏(日期/节次状态/天气/每日内容)
    st = "".join(r[3] for r in d["rows"])
    wx = d["wx"]
    return "%d.%d|%s|%s|%s|%s" % (d["date"][2], d["date"][1], st, wx.get("cur"),
                                  wx.get("cond"), d.get("sci", "")[:4])


# ================= 刷屏 =================
epd = EPD()


def push_fb(fb):
    # 整屏刷新, 帧缓冲按块连续送入 NEW 平面(0x13 之后一直按数据写, 中途不抬 CS)
    epd.set_window(0, 0, epd.W - 1, epd.H - 1)
    epd.cmd(0x50, b"\xa9\x07")
    t0 = time.ticks_ms()
    epd.dc.value(0)
    epd.cs.value(0)
    epd.spi.write(b"\x13")
    epd.dc.value(1)
    for b in fb:
        epd.spi.write(b)
    epd.cs.value(1)
    epd.dc.value(1)
    epd.cmd(0x12)
    time.sleep_ms(100)
    epd.wait_busy("refresh")
    epd.cmd(0x92)
    return time.ticks_diff(time.ticks_ms(), t0)


def full_draw(d):
    gc.collect()
    cv = Canvas(FB)
    render(cv, F, d)
    epd.init_part()          # 0xE5=0x6E 深刷: 驱动更足, 黑更黑/底更白(比快刷多约 1.2s)
    ms = push_fb(cv.fb)
    print("[epd] 整屏 %d ms busy %d ms" % (ms, epd.last_busy_ms))
    return cv


# ================= 网络 =================
def wifi_up():
    w = network.WLAN(network.STA_IF)
    if w.isconnected():
        return True
    w.active(True)
    time.sleep(0.4)                      # 驱动起来需要一点时间, 立刻 connect 容易失败
    for attempt in range(3):
        try:
            w.connect(SSID, PWD)
        except Exception as e:
            print("[wifi] connect", e)
        t = time.ticks_ms()
        while not w.isconnected():
            if time.ticks_diff(time.ticks_ms(), t) > 15000:
                break
            time.sleep_ms(300)
        if w.isconnected():
            print("[wifi] up", attempt + 1, w.ifconfig()[0])
            return True
        print("[wifi] retry", attempt + 1, w.status())
        try:
            w.disconnect()
        except Exception:
            pass
        time.sleep(1)
    return False


def ntp_sync():
    import ntptime
    for host in ("cn.pool.ntp.org", "ntp.aliyun.com", "pool.ntp.org"):
        try:
            ntptime.host = host
            ntptime.settime()
            print("[ntp] ok", host)
            return True
        except Exception as e:
            print("[ntp] fail", host, e)
    return False


# ================= 主循环 =================
FALLBACK_WX = {"cur": 0, "cond": "阴", "feel": 0, "hum": 0, "wind": "北", "wlv": 0,
               "pop": 0, "aqi": None, "tmax": 0, "tmin": 0, "sunrise": "--:--", "sunset": "--:--",
               "fc": [["阴", 0, 0, 0], ["阴", 0, 0, 0], ["阴", 0, 0, 0]], "hourly": None}


def main():
    print("[boot] board start")
    gc.collect()
    have_net = wifi_up()
    print("[wifi]", "ok" if have_net else "FAILED")
    if have_net:
        ntp_sync()
    wx = None
    if have_net:
        lt0 = now_lt()
        wx = fetch_wx(lt0[3])
    if wx:
        save_cache(wx)
        print("[wx] ok", wx["cond"], wx["cur"], wx.get("hourly"))
    else:
        wx = load_cache() or FALLBACK_WX
        print("[wx] 缓存/兜底")

    d = build_data(wx)
    gc.collect()
    print("[date] %s 第%d周" % (d["lunar"], d["wkno"]))
    print("[mem] after data", gc.mem_free())
    print("[draw] 首次整屏 rows=%d" % len(d["rows"]))
    cv = full_draw(d)
    gc.collect()
    print("[mem] free", gc.mem_free())

    sig = signature(d)
    last_day = d["date"][2]
    t_wx = time.time()
    t_full = time.time()

    while True:
        rem = FULL_EVERY - (time.time() - t_full)
        if rem > 20:
            rem = 20
        elif rem < 1:
            rem = 1
        time.sleep(rem)                      # 平时 20s 轮询; 临近整屏点则提前醒来
        lt = now_lt()
        need = False

        if lt[2] != last_day:                # 跨天: 日期/课表/农历全换
            last_day = lt[2]
            _CLASS[0] = None                 # 课表缓存失效, 重新读盘
            need = True

        if time.time() - t_wx > WX_EVERY:    # 天气: 只在与屏幕上的不一样时才写
            t_wx = time.time()
            gc.collect()                     # 解析 JSON 需要连续堆, 先回收
            if wifi_up():
                w2 = fetch_wx(lt[3])
                if w2 and (w2["cur"] != wx["cur"] or w2["cond"] != wx["cond"]
                           or w2.get("fc") != wx.get("fc") or w2.get("aqi") != wx.get("aqi")
                           or w2.get("hourly") != wx.get("hourly")):
                    wx = w2
                    save_cache(wx)
                    need = True

        d2 = None
        if not need:
            d2 = build_data(wx, lt)
            if signature(d2) != sig:         # 跨节/课间/午休/放学: 卡片和反白变了
                need = True
            elif time.time() - t_full >= FULL_EVERY:
                _ROT[0] += 1                 # 每日科普/成语/一言 随每次定时整屏换一条
                d2 = None                    # 内容要换, 让下面重建
                need = True
                print("[draw] 定时整屏 rot=%d" % _ROT[0])

        if need:
            gc.collect()
            d = d2 if d2 else build_data(wx, lt)
            cv = full_draw(d)
            sig = signature(d)
            t_full = time.time()
            print("[draw] 刷新 %s" % ",".join(r[3] for r in d["rows"]))


main()
"""

if __name__ == "__main__":
    main()