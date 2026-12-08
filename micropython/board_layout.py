# board_layout.py —— 648x480 「黑白校园仪表盘」版式(设备端与本地预览共用同一份)
# 版式(仿 1600x1200 设计稿按 0.405 等比映射):
#   顶栏  wifi + 已连接 | 日历图标 + 年/月/日/周几 | 农历 | 学士帽 + 口号
#   第一行 左: 天气实况(大图标+大温度+体感湿度风) + 右侧未来三天竖栏
#         右: 今日推荐阅读
#   第二行 左: 今日课程表(节次/时间/课程/状态, 6 行, 进行中整行反白)
#         右: 本月日历(7x6, 今天反白)
#   第三行 每日科普 / 每日成语 / 每日一言
# 无时钟、无分钟级刷新: 只在跨节 / 跨天 / 天气变化时整屏写一次
# 画布: 1bpp, 每字节最高位=最左像素, 位 1 = 白, 位 0 = 黑(与 UC8179 帧格式一致, 不需要反转)
W, H = 648, 480
RB = W >> 3
FRAME = RB * H

from math import sin, cos, sqrt

ML = 12
RIGHT = W - ML                 # 636
MID_R = 432                    # 左列右缘
RIGHT_X = 438                  # 右列左缘

TOP_Y, TOP_H = 4, 30
R1_Y, R1_H = 40, 126           # 天气整行卡(实况 + 今日曲线 + 三天)
CV_X0, CV_X1 = 258, 418        # 中段: 今日气温曲线的左右缘
R2_Y, R2_H = 172, 178          # 课程表 / 日历
R3_Y, R3_H = 356, 116          # 底部三卡
R3_W1, R3_W2 = 219, 432        # 底卡: 前两张合计对齐课表右缘, 第三张对齐日历
CARD_R = 18                    # 卡片圆角半径

_MASK_L = tuple(0xFF >> n for n in range(8))
_MASK_R = tuple((0xFF << (7 - n)) & 0xFF for n in range(8))

CH_ROWS = 10                   # 帧缓冲分块行数: 10*81=810B/块。编译大脚本后堆被切得很碎,
                               # 连 4860B 的连续块都申请不到(见实机日志), 故按 ~1KB 分 48 块
NCH = (H + CH_ROWS - 1) // CH_ROWS


def new_fb():
    return [bytearray(RB * CH_ROWS) for _ in range(NCH)]


# ================= 画布 =================
class Canvas:
    def __init__(self, fb=None):
        self.fb = fb if fb is not None else new_fb()
        self.missing = []            # 缺字记录(本地自检用; 设备端不影响绘制)

    # ---- 基本图元 ----
    def fill(self, x0, y0, x1, y1, color=0):
        """矩形填充; color=0 黑 / 1 白; 边界像素精确, 不影响相邻列"""
        fb = self.fb
        if x0 < 0:
            x0 = 0
        if x1 >= W:
            x1 = W - 1
        if x0 > x1:
            return
        b0, b1 = x0 >> 3, x1 >> 3
        s0, s1 = x0 & 7, x1 & 7
        for y in range(max(0, y0), min(H - 1, y1) + 1):
            c = y // CH_ROWS
            buf = fb[c]
            base = (y - c * CH_ROWS) * RB
            if b0 == b1:
                m = _MASK_L[s0] & _MASK_R[s1]
                if color:
                    buf[base + b0] |= m
                else:
                    buf[base + b0] &= 0xFF ^ m
                continue
            m = _MASK_L[s0]
            if color:
                buf[base + b0] |= m
                buf[base + b1] |= _MASK_R[s1]
            else:
                buf[base + b0] &= 0xFF ^ m
                buf[base + b1] &= 0xFF ^ _MASK_R[s1]
            for b in range(b0 + 1, b1):
                buf[base + b] = 0xFF if color else 0x00

    def hline(self, x0, x1, y, t=2, color=0):
        self.fill(x0, y, x1, y + t - 1, color)

    def vline(self, x, y0, y1, t=1, color=0):
        self.fill(x, y0, x + t - 1, y1, color)

    def box(self, x0, y0, x1, y1, t=1, color=0):
        self.fill(x0, y0, x1, y0 + t - 1, color)
        self.fill(x0, y1 - t + 1, x1, y1, color)
        self.fill(x0, y0, x0 + t - 1, y1, color)
        self.fill(x1 - t + 1, y0, x1, y1, color)

    def dot(self, x, y, r=1, color=0):
        if r <= 1:
            if 0 <= x < W and 0 <= y < H:
                c = y // CH_ROWS
                buf = self.fb[c]
                i = (y - c * CH_ROWS) * RB + (x >> 3)
                if color:
                    buf[i] |= 0x80 >> (x & 7)
                else:
                    buf[i] &= 0xFF ^ (0x80 >> (x & 7))
            return
        self.fill(x - r, y - r, x + r, y + r, color)

    def disc(self, cx, cy, r, color=0):
        """实心圆"""
        for dy in range(-r, r + 1):
            dx = int(sqrt(r * r - dy * dy))
            self.hline(cx - dx, cx + dx, cy + dy, 1, color)

    def line(self, x0, y0, x1, y1, t=1, color=0):
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        r = (t - 1) >> 1
        while True:
            self.dot(x0, y0, r, color)
            if x0 == x1 and y0 == y1:
                break
            e2 = err << 1
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy

    def circle(self, cx, cy, r, t=1, color=0, a0=0.0, a1=360.0):
        """圆圈(0°=12点方向, 顺时针)"""
        n = int(abs(a1 - a0) * max(r, 6) / 40) + 8
        step = (a1 - a0) / n
        r0 = (t - 1) >> 1
        for i in range(n + 1):
            a = (a0 + step * i) * 0.0174532925
            self.dot(cx + int(round(r * sin(a))), cy - int(round(r * cos(a))), r0, color)

    def rrect(self, x0, y0, x1, y1, t=1, color=0, r=6):
        """圆角矩形边框; 四角按行/按列双采样, 1bpp 下不断线; t>=2 叠一层内缩轮廓加粗"""
        r = min(r, (x1 - x0) // 2, (y1 - y0) // 2)
        if r < 2:
            self.box(x0, y0, x1, y1, t, color)
            return
        self._rr1(x0, y0, x1, y1, color, r)
        if t >= 2:
            self._rr1(x0 + 1, y0 + 1, x1 - 1, y1 - 1, color, r - 1)

    def _rr1(self, x0, y0, x1, y1, color, r):
        """单线圆角矩形(1px)"""
        self.hline(x0 + r, x1 - r, y0, 1, color)
        self.hline(x0 + r, x1 - r, y1, 1, color)
        self.vline(x0, y0 + r, y1 - r, 1, color)
        self.vline(x1, y0 + r, y1 - r, 1, color)
        for cx, cy, sx, sy in ((x0 + r, y0 + r, -1, -1), (x1 - r, y0 + r, 1, -1),
                               (x0 + r, y1 - r, -1, 1), (x1 - r, y1 - r, 1, 1)):
            for i in range(r + 1):
                a = r - i
                b = int(sqrt(r * r - a * a) + 0.5)
                self.dot(cx + sx * b, cy + sy * a, 0, color)   # 按行采样
                self.dot(cx + sx * a, cy + sy * b, 0, color)   # 按列采样, 补对角缺口

    def pill(self, x0, y0, x1, y1, color=0, r=8):
        """两端半圆的实心胶囊(用于反白高亮)"""
        r = min(r, (y1 - y0) // 2, (x1 - x0) // 2)
        cy = (y0 + y1) // 2
        self.fill(x0 + r, y0, x1 - r, y1, color)
        self.disc(x0 + r, cy, r, color)
        self.disc(x1 - r, cy, r, color)

    # ---- 字形 ----
    def glyph(self, font, ch, x, y, white=False):
        """画一个字, 返回前进宽度; 0 = 缺字"""
        idx, n, fp = font
        o = _find(idx, n, ch)
        if o < 0:
            return 0
        w = idx[o + 2]
        h = idx[o + 3]
        dy = idx[o + 4]
        if dy > 127:
            dy -= 256
        off = (idx[o + 5] << 16) | (idx[o + 6] << 8) | idx[o + 7]
        bw = (w + 7) >> 3
        fp.seek(off)
        data = fp.read(bw * h)
        fb = self.fb
        y += dy
        for r in range(h):
            yy = y + r
            if yy < 0 or yy >= H:
                continue
            c = yy // CH_ROWS
            bf = fb[c]
            base = (yy - c * CH_ROWS) * RB
            src = r * bw
            for j in range(bw):
                v = data[src + j]
                if not v:
                    continue
                bit = x + (j << 3)
                if bit < 0:
                    continue
                bi = bit >> 3
                if bi >= RB:
                    break
                sh = bit & 7
                if sh:
                    v1 = v >> sh
                    v2 = (v << (8 - sh)) & 0xFF
                    if v1:
                        if white:
                            bf[base + bi] |= v1
                        else:
                            bf[base + bi] &= 0xFF ^ v1
                    if v2 and bi + 1 < RB:
                        if white:
                            bf[base + bi + 1] |= v2
                        else:
                            bf[base + bi + 1] &= 0xFF ^ v2
                else:
                    if white:
                        bf[base + bi] |= v
                    else:
                        bf[base + bi] &= 0xFF ^ v
        return w

    def text(self, font, s, x, y, white=False):
        """左对齐绘制; 返回结束 x"""
        for ch in s:
            w = self.glyph(font, ch, x, y, white)
            if w:
                x += w
            else:
                if ch not in self.missing:
                    self.missing.append(ch)
                x += 8
        return x

    def text_r(self, font, s, xr, y, white=False):
        """右对齐(以 xr 为右边界)"""
        return self.text(font, s, xr - tw(font, s), y, white)


# ================= 字库(索引常驻, 点阵留在 flash) =================
# 5 个字号共 900 多字形, 若把点阵全读进 RAM, 字典+对象的额外开销会把堆吃光(实测 93KB)。
# 这里只把"码点→宽高/偏移"的索引留在 RAM(约 7KB), 点阵等画字时按需 seek 读盘。
def load_fonts(path="board_fonts.bin"):
    fp = open(path, "rb")
    if fp.read(3) != b"BF2":
        raise ValueError("font file")
    out = {}
    while True:
        nl = fp.read(1)
        if not nl or nl[0] == 0:
            break
        name = fp.read(nl[0]).decode()
        c = fp.read(2)
        n = c[0] | (c[1] << 8)
        d = fp.read(4)
        dlen = d[0] | (d[1] << 8) | (d[2] << 16) | (d[3] << 24)
        out[name] = (fp.read(n * 8), n, fp)
        fp.seek(dlen, 1)
    return out


def _find(idx, n, ch):
    """码点二分; 返回索引记录下标(8B/条), 找不到 -1"""
    cp = ord(ch)
    lo = 0
    hi = n - 1
    while lo <= hi:
        mid = (lo + hi) >> 1
        o = mid << 3
        v = (idx[o] << 8) | idx[o + 1]
        if v == cp:
            return o
        if v < cp:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1


def fw(font, ch):
    """单字前进宽度; 缺字按 8px"""
    idx, n, _fp = font
    o = _find(idx, n, ch)
    return idx[o + 2] if o >= 0 else 8


def tw(font, s):
    w = 0
    for ch in s:
        w += fw(font, ch)
    return w


def tc(cv, font, s, cx, y, white=False):
    cv.text(font, s, int(cx - tw(font, s) / 2), y, white)


PUNCT = "，。！？：、；"


def wrap(font, s, maxw):
    """按像素宽度折行: 两行能放下就居中二分(优先断在标点后), 否则贪心多行"""
    n = len(s)
    if n < 4 or tw(font, s) <= maxw:
        return [s]
    total = tw(font, s)
    lo = n // 3
    hi = min(n - 2, (2 * n) // 3)
    cands = [k for k in range(lo, hi + 1) if s[k - 1] in PUNCT]
    if cands:
        k = min(cands, key=lambda v: abs(v - n / 2))
        if tw(font, s[:k]) <= maxw and tw(font, s[k:]) <= maxw:
            return [s[:k], s[k:]]
    half = total / 2
    k = min(range(2, n - 1), key=lambda v: abs(tw(font, s[:v]) - half))
    if tw(font, s[:k]) <= maxw and tw(font, s[k:]) <= maxw:
        return [s[:k], s[k:]]
    out = []
    i = 0
    while i < n:
        w = 0
        j = i
        while j < n:
            cw = tw(font, s[j:j + 1])
            if w + cw > maxw:
                break
            w += cw
            j += 1
        if j == i:
            j = i + 1
        out.append(s[i:j])
        i = j
    return out


# ================= 图标(全部线稿, 与设计稿同一套) =================
def icon_wifi(cv, x, y, s=1):
    cx, cy = x + 8 * s, y + 13 * s
    for r in (10 * s, 6 * s, 3 * s):
        cv.circle(cx, cy - s, r, max(1, s), 0, -55, 55)
    cv.disc(cx, cy - s, max(1, s))


def icon_cal(cv, x, y, s=1):
    w = 15 * s
    cv.rrect(x, y, x + w, y + w, max(1, s), 0, 2 * s)
    cv.hline(x + 1, x + w - 1, y + 4 * s, max(1, s))
    cv.vline(x + 4 * s, y - s, y + 2 * s, max(1, s))
    cv.vline(x + w - 4 * s, y - s, y + 2 * s, max(1, s))


def icon_cap(cv, x, y, s=1):
    """学士帽: 菱形帽顶 + 帽身 + 流苏"""
    w = 17 * s
    t = max(1, s)
    cx = x + w // 2
    cv.line(x, y + 5 * s, cx, y, t)
    cv.line(cx, y, x + w, y + 5 * s, t)
    cv.line(x + w, y + 5 * s, cx, y + 10 * s, t)
    cv.line(cx, y + 10 * s, x, y + 5 * s, t)
    cv.line(x + 4 * s, y + 10 * s, x + 4 * s, y + 14 * s, t)
    cv.line(x + w - 4 * s, y + 10 * s, x + w - 4 * s, y + 14 * s, t)
    cv.line(x + 4 * s, y + 14 * s, x + w - 4 * s, y + 14 * s, t)
    cv.line(x + w, y + 6 * s, x + w, y + 13 * s, t)


def icon_sun_cloud(cv, x, y, s=1):
    """太阳 + 云(描边版, 用于天气卡大图标): 圆环 + 光线 + 三个半圆拼的云"""
    t = max(1, s)
    cx, cy = x + 8 * s, y + 8 * s
    cv.circle(cx, cy, 4 * s, t, 0)
    for i in range(8):
        a = i * 45 * 0.0174532925
        cv.line(cx + int(round(6 * s * sin(a))), cy - int(round(6 * s * cos(a))),
                cx + int(round(8 * s * sin(a))), cy - int(round(8 * s * cos(a))), t)
    base = y + 22 * s
    cv.circle(x + 7 * s, base, 5 * s, t, 0, 270, 450)
    cv.circle(x + 16 * s, base, 8 * s, t, 0, 270, 450)
    cv.circle(x + 25 * s, base, 5 * s, t, 0, 270, 450)
    cv.hline(x + 2 * s, x + 30 * s, base, t)


def _cloud(cv, x, y, w, s=1):
    cv.disc(x + 7 * s, y + 8 * s, 5 * s)
    cv.disc(x + 13 * s, y + 5 * s, 7 * s)
    cv.disc(x + 19 * s, y + 8 * s, 5 * s)
    cv.fill(x + 2 * s, y + 8 * s, x + w * s - 1, y + 12 * s, 0)


# 描边云(28x13): 三弯轮廓 + 平底, 1px 线宽
CLOUD = (
    ".........#..................",
    "......###.###...............",
    ".....#.......#..............",
    ".....#.......#..............",
    ".....#.......#..............",
    "....#.........#.............",
    ".....#.........########.....",
    "...##..................##...",
    "...#....................#...",
    "..#......................#..",
    "...#....................#...",
    "...##..................##...",
    ".....##################.....",
)


def blit(cv, rows, x, y):
    """把字符点阵(1:1)贴到画布, '#' 处画黑点"""
    for j in range(len(rows)):
        row = rows[j]
        for i in range(len(row)):
            if row[i] == "#":
                cv.fill(x + i, y + j, x + i, y + j, 0)


def icon_rain(cv, cond, x, y):
    """描边云下方的雨丝/雪点(y = 云顶)"""
    rain = ("雨" in cond) or ("雹" in cond)
    snow = "雪" in cond
    if rain:
        for i in (7, 13, 19):
            cv.line(x + i, y + 15, x + i - 1, y + 19, 1)
    elif snow:
        for i in (7, 13, 19):
            cv.dot(x + i, y + 16, 1)


def draw_icon(cv, cond, x, y, s=1):
    """28x21 线稿天气图标: 晴=空心太阳; 多云=描边云+小太阳; 阴/雨/雪=描边云"""
    if cond == "晴":
        cv.circle(x + 14, y + 9, 5, 1, 0, 0, 360)
        for i in range(8):
            a = i * 45 * 0.0174532925
            cv.line(x + 14 + int(round(7 * sin(a))), y + 9 - int(round(7 * cos(a))),
                    x + 14 + int(round(10 * sin(a))), y + 9 - int(round(10 * cos(a))), 1)
    elif cond == "多云":
        blit(cv, CLOUD, x, y + 3)
        cv.circle(x + 21, y + 4, 2, 1, 0, 0, 360)
    else:
        blit(cv, CLOUD, x, y + 3)
        icon_rain(cv, cond, x, y + 3)


def icon_book(cv, x, y, s=1):
    """翻开的书"""
    w, h = 26 * s, 18 * s
    cv.rrect(x, y, x + w, y + h, max(1, s), 0, 2 * s)
    cv.vline(x + w // 2, y + 1, y + h - 1, max(1, s))
    for i in (5, 9, 13):
        cv.hline(x + 3 * s, x + w // 2 - 3 * s, y + i * s, max(1, s))
        cv.hline(x + w // 2 + 3 * s, x + w - 3 * s, y + i * s, max(1, s))


def icon_bulb(cv, x, y, s=1):
    """科普: 灯泡"""
    cv.circle(x + 8 * s, y + 6 * s, 5 * s, max(1, s), 0, 0, 360)
    cv.hline(x + 5 * s, x + 11 * s, y + 12 * s, max(1, s))
    cv.hline(x + 6 * s, x + 10 * s, y + 14 * s, max(1, s))
    for a in (-45, 0, 45):
        r = 8 * s
        cv.line(x + 8 * s + int(round(r * sin(a * 0.0174533))),
                y + 6 * s - int(round(r * cos(a * 0.0174533))),
                x + 8 * s + int(round((r + 2 * s) * sin(a * 0.0174533))),
                y + 6 * s - int(round((r + 2 * s) * cos(a * 0.0174533))), max(1, s))


def icon_book2(cv, x, y, s=1):
    """成语: 合起的书(带书脊)"""
    w, h = 14 * s, 16 * s
    cv.rrect(x, y, x + w, y + h, max(1, s), 0, 2 * s)
    cv.vline(x + 3 * s, y + 1, y + h - 1, max(1, s))
    cv.hline(x + 6 * s, x + w - 3 * s, y + 5 * s, max(1, s))
    cv.hline(x + 6 * s, x + w - 3 * s, y + 10 * s, max(1, s))


def icon_quote(cv, x, y, s=1):
    """引言: 两个实心引号"""
    for k in (0, 6 * s):
        cv.disc(x + 3 * s + k, y + 4 * s, 2 * s)
        cv.line(x + 2 * s + k, y + 5 * s, x + 1 * s + k, y + 8 * s, max(1, s))


def icon_plane(cv, x, y, s=1):
    """纸飞机 + 虚线尾迹"""
    cv.line(x + 18 * s, y, x, y + 8 * s, max(1, s))
    cv.line(x, y + 8 * s, x + 18 * s, y + 18 * s, max(1, s))
    cv.line(x + 18 * s, y, x + 8 * s, y + 12 * s, max(1, s))
    cv.line(x + 18 * s, y + 18 * s, x + 8 * s, y + 12 * s, max(1, s))
    cv.line(x + 8 * s, y + 12 * s, x + 4 * s, y + 20 * s, max(1, s))
    for i in range(3):
        cv.dot(x - 4 * s - i * 4 * s, y + 16 * s + i * 3 * s, max(1, s - 1))


# ================= 各区块 =================
def draw_topbar(cv, F, d):
    """wifi+已连接 | 日历+日期 | 第N周 | 星期 | 农历(含节气) —— 逐段量宽, 避免互相压字"""
    f14, f16, f18 = F["f14"], F["f16"], F["f18"]
    y = TOP_Y

    icon_wifi(cv, ML, y + 4)
    x = cv.text(f14, "已连接", ML + 22, y + 6) + 6
    cv.vline(x, y + 4, y + 24, 1)
    x += 8

    icon_cal(cv, x, y + 6)
    x = cv.text(f18, "%d年%d月%d日" % (d["date"][0], d["date"][1], d["date"][2]),
                x + 20, y + 5) + 6
    cv.vline(x, y + 4, y + 24, 1)
    x += 8

    x = cv.text(f16, "第%d周" % d["wkno"], x, y + 5) + 6
    cv.vline(x, y + 4, y + 24, 1)
    x += 8

    x = cv.text(f16, "星期" + d["wk"], x, y + 5) + 6
    cv.vline(x, y + 4, y + 24, 1)
    x += 8

    cv.text(f16, d["lunar"], x, y + 5)

    cv.text_r(f16, "更新 " + d["hm"], RIGHT - 10, y + 5)     # 右侧留白放上屏时间

    cv.hline(ML, RIGHT, TOP_Y + TOP_H, 2)


_AQI_LV = ((50, "优"), (100, "良"), (150, "轻度"), (200, "中度"), (300, "重度"))


def _aqi_txt(a):
    if a is None:
        return "空气 --"
    for lim, name in _AQI_LV:
        if a <= lim:
            return "空气 %d %s" % (a, name)
    return "空气 %d 重度" % a


def draw_weather(cv, F, d):
    """整行卡: 左实况 + 中今日12小时气温曲线 + 右未来三天"""
    wx = d["wx"]
    f14, f16, f18, f52 = F["f14"], F["f16"], F["f18"], F["f52"]

    icon_sun_cloud(cv, ML + 14, R1_Y + 8, 2)                     # 太阳+云, 约 52px
    cv.text(f18, wx["cond"], ML + 14, R1_Y + 64)
    cv.text(f52, "%d°C" % wx["cur"], ML + 72, R1_Y)
    cv.text(f16, "体感 %d°  湿度 %d%%" % (wx["feel"], wx["hum"]), ML + 72, R1_Y + 54)
    cv.text(f16, "%s风 %d 级  降水 %d%%" % (wx["wind"], wx["wlv"], wx.get("pop") or 0),
            ML + 72, R1_Y + 78)
    cv.text(f14, _aqi_txt(wx.get("aqi")), ML + 72, R1_Y + 102)

    cv.vline(CV_X0 - 6, R1_Y + 12, R1_Y + R1_H - 12, 1)

    # ---- 中段: 今日气温曲线 ----
    cv.text(f14, "今日气温", CV_X0, R1_Y + 6)
    hr = wx.get("hourly") or []
    draw_curve(cv, f14, hr, d.get("hour", 0),
               CV_X0 + 34, CV_X1 - 6, R1_Y + 26, R1_Y + 92)

    cv.vline(CV_X1 + 6, R1_Y + 12, R1_Y + R1_H - 12, 1)

    # ---- 右段: 未来六天(2 行 x 3 列) ----
    fc = wx.get("fc") or []
    x0 = CV_X1 + 12
    cw = (RIGHT - 6 - x0) // 3
    rh = (R1_H - 4) // 2
    for i in range(6):
        r, c = i // 3, i % 3
        bx = x0 + cw * c
        cx = bx + cw // 2
        cy = R1_Y + 1 + r * rh
        if i < len(fc):
            cond, tmax, tmin, pop = fc[i]
        else:
            cond, tmax, tmin, pop = "阴", 0, 0, 0
        draw_icon(cv, cond, bx + 2, cy + 1)
        cv.text(f14, d["names6"][i], bx + 32, cy + 3)
        tc(cv, f14, "%d～%d°" % (tmin, tmax), cx, cy + 22)
        tc(cv, f14, "雨 %d%%" % (pop or 0), cx, cy + 39)
        if c:
            cv.vline(bx - 4, R1_Y + 8, R1_Y + R1_H - 8, 1)
    cv.hline(x0 + 4, RIGHT - 8, R1_Y + 1 + (R1_H - 4) // 2, 1)


def draw_curve(cv, font, arr, hour0, xa, xb, y0, y1):
    """12 小时气温折线: 每点一个小方点, 首点加重, 上下标极值, 底部每 3 小时一个刻度"""
    n = len(arr)
    ax = y1 + 4
    cv.hline(xa, xb, ax, 1)                       # 底轴
    if n < 2:
        return
    lo, hi = min(arr), max(arr)
    if hi == lo:
        hi = lo + 1
    span = y1 - y0
    step = (xb - xa) / (n - 1)
    px = []
    py = []
    for i in range(n):
        px.append(int(xa + step * i + 0.5))
        py.append(y1 - int((arr[i] - lo) * span / (hi - lo)))
    for i in range(n - 1):                        # 折线
        cv.line(px[i], py[i], px[i + 1], py[i + 1], 1)
    for i in range(n):                            # 数据点: 2x2, 单像素太虚
        cv.fill(px[i], py[i], px[i] + 1, py[i] + 1, 0)
    cv.disc(px[0], py[0], 2)                      # 当前时刻

    cv.text_r(font, "%d°" % hi, xa - 6, y0 - 4)   # 上界
    cv.text_r(font, "%d°" % lo, xa - 6, y1 - 10)  # 下界
    for i in (0, 3, 6, 9):                        # 时刻刻度
        if i < n:
            tc(cv, font, "%02d" % ((hour0 + i) % 24), px[i], ax + 4)


def draw_timetable(cv, F, d):
    """左卡: 今日课程表(节次/时间/课程/状态), 进行中整行反白"""
    f14, f16, f18 = F["f14"], F["f16"], F["f18"]
    icon_cap(cv, ML + 16, R2_Y + 6)
    cv.text(f18, "今日课程表", ML + 42, R2_Y + 6)

    badge = "%s %d月%d日" % ("周" + d["wk"], d["date"][1], d["date"][2])
    bw = tw(f14, badge) + 22
    cv.rrect(MID_R - bw - 10, R2_Y + 6, MID_R - 10, R2_Y + 28, 1, 0, 10)
    tc(cv, f14, badge, MID_R - 10 - bw // 2, R2_Y + 11)

    c1, c2, c3 = ML + 82, ML + 190, MID_R - 124     # 列分隔线(时间列 108px 才放得下 08:50-09:30)
    hy = R2_Y + 34
    cv.hline(ML + 8, MID_R - 8, hy, 1)
    for x, s in ((ML + 16, "节次"), (c1 + 12, "时间"), (c2 + 12, "课程"), (c3 + 12, "状态")):
        cv.text(f16, s, x, hy + 3)
    cv.hline(ML + 8, MID_R - 8, hy + 22, 1)

    rows = d.get("rows") or []
    ry = hy + 23
    for i, row in enumerate(rows[:6]):
        p, tm, name, st = row[0], row[1], row[2], row[3]
        on = (st == "进行中")
        if on:
            cv.fill(ML + 8, ry, MID_R - 8, ry + 19, 0)
        cv.text(f16, p, ML + 16, ry + 2, on)
        cv.text(f14, tm, c1 + 10, ry + 3, on)
        sz = f16
        if tw(sz, name) > c3 - c2 - 14:
            sz = f14
        cv.text(sz, name, c2 + 10, ry + 2, on)
        cv.text(f14, st, c3 + 14, ry + 3, on)
        if i < len(rows) - 1 and i < 5:     # 最后一行不再画线, 交给卡片边框
            cv.hline(ML + 8, MID_R - 8, ry + 20, 1)
        ry += 20

    for x in (c1, c2, c3):
        cv.vline(x, hy, ry - 5, 1)


def draw_calendar(cv, F, d):
    """右卡: 本月日历(周一开头), 今天反白"""
    f14, f16, f18 = F["f14"], F["f16"], F["f18"]
    cal = d["cal"]
    icon_cal(cv, RIGHT_X + 14, R2_Y + 6)
    cv.text(f18, "本月日历", RIGHT_X + 38, R2_Y + 6)
    cv.text_r(f16, "%d月" % cal["m"], RIGHT - 12, R2_Y + 8)

    x0 = RIGHT_X + 6
    cw = (RIGHT - x0) // 7
    wy = R2_Y + 38
    for i, s in enumerate(("一", "二", "三", "四", "五", "六", "日")):
        tc(cv, f14, s, x0 + cw * i + cw // 2, wy)
    cv.hline(RIGHT_X + 6, RIGHT - 6, wy + 18, 1)

    row = 0
    col = cal["first"]
    y = wy + 24
    for dd in range(1, cal["days"] + 1):
        cx = x0 + cw * col + cw // 2
        if dd == cal["today"]:
            cv.pill(cx - 10, y - 2, cx + 10, y + 16, 0, 9)
        tc(cv, f16, "%d" % dd, cx, y, dd == cal["today"])
        col += 1
        if col > 6:
            col = 0
            row += 1
            y += 20


def draw_daily(cv, F, d):
    """底部三卡: 每日科普 / 每日成语 / 每日一言"""
    f14, f16, f18, f22 = F["f14"], F["f16"], F["f18"], F["f22"]

    # 1 每日科普
    x = ML
    icon_bulb(cv, x + 15, R3_Y + 11)
    cv.text(f18, "每日科普", x + 38, R3_Y + 8)
    cv.hline(x + 10, R3_W1 - 10, R3_Y + 32, 1)
    s = d.get("sci") or ""
    yy = R3_Y + 38
    for line in wrap(f16, s, 184):
        cv.text(f16, line, x + 10, yy)
        yy += 20

    # 2 每日成语
    x = R3_W1 + 6
    icon_book2(cv, x + 15, R3_Y + 8)
    cv.text(f18, "每日成语", x + 38, R3_Y + 8)
    cv.hline(x + 10, R3_W2 - 10, R3_Y + 32, 1)
    w, m = d.get("idi") or ("", "")
    cv.text(f22, w, x + 10, R3_Y + 34)
    yy = R3_Y + 64
    for line in wrap(f16, m, 184):
        cv.text(f16, line, x + 10, yy)
        yy += 20

    # 3 每日一言
    x = R3_W2 + 6
    icon_quote(cv, x + 15, R3_Y + 11)
    cv.text(f18, "每日一言", x + 38, R3_Y + 8)
    cv.hline(x + 10, RIGHT - 10, R3_Y + 32, 1)
    q = d.get("quote") or ""
    yy = R3_Y + 38
    for line in wrap(f16, q, 174):
        cv.text(f16, line, x + 10, yy)
        yy += 20
    cv.text_r(f14, "——加油，少年！", RIGHT - 16, R3_Y + R3_H - 26)


def render(cv, F, d):
    cv.fill(0, 0, W - 1, H - 1, 1)
    draw_topbar(cv, F, d)
    # 三行卡片框(圆角)
    cv.rrect(ML, R1_Y, RIGHT, R1_Y + R1_H, 1, 0, CARD_R)
    cv.rrect(ML, R2_Y, MID_R, R2_Y + R2_H, 1, 0, CARD_R)
    cv.rrect(RIGHT_X, R2_Y, RIGHT, R2_Y + R2_H, 1, 0, CARD_R)
    cv.rrect(ML, R3_Y, R3_W1, R3_Y + R3_H, 1, 0, CARD_R)
    cv.rrect(R3_W1 + 6, R3_Y, R3_W2, R3_Y + R3_H, 1, 0, CARD_R)
    cv.rrect(R3_W2 + 6, R3_Y, RIGHT, R3_Y + R3_H, 1, 0, CARD_R)

    draw_weather(cv, F, d)
    draw_timetable(cv, F, d)
    draw_calendar(cv, F, d)
    draw_daily(cv, F, d)
    return cv