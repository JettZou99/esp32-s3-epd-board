# wb_lunar.py —— 农历(1900-2100), 取自 epd_info_clock.py(已与 lunardate 全量校验)
from math import sin as _sin

LUNAR_INFO = (
0x4bd8,0x4ae0,0xa570,0x54d5,0xd260,0xd950,0x16554,0x56a0,0x9ad0,0x55d2,
0x4ae0,0xa5b6,0xa4d0,0xd250,0x1d255,0xb540,0xd6a0,0xada2,0x95b0,0x14977,
0x4970,0xa4b0,0xb4b5,0x6a50,0x6d40,0x1ab54,0x2b60,0x9570,0x52f2,0x4970,
0x6566,0xd4a0,0xea50,0x6e95,0x5ad0,0x2b60,0x186e3,0x92e0,0x1c8d7,0xc950,
0xd4a0,0x1d8a6,0xb550,0x56a0,0x1a5b4,0x25d0,0x92d0,0xd2b2,0xa950,0xb557,
0x6ca0,0xb550,0x15355,0x4da0,0xa5d0,0x14573,0x52b0,0xa9a8,0xe950,0x6aa0,
0xaea6,0xab50,0x4b60,0xaae4,0xa570,0x5260,0xf263,0xd950,0x5b57,0x56a0,
0x96d0,0x4dd5,0x4ad0,0xa4d0,0xd4d4,0xd250,0xd558,0xb540,0xb5a0,0x195a6,
0x95b0,0x49b0,0xa974,0xa4b0,0xb27a,0x6a50,0x6d40,0xaf46,0xab60,0x9570,
0x4af5,0x4970,0x64b0,0x74a3,0xea50,0x6b58,0x5ac0,0xab60,0x96d5,0x92e0,
0xc960,0xd954,0xd4a0,0xda50,0x7552,0x56a0,0xabb7,0x25d0,0x92d0,0xcab5,
0xa950,0xb4a0,0xbaa4,0xad50,0x55d9,0x4ba0,0xa5b0,0x15176,0x52b0,0xa930,
0x7954,0x6aa0,0xad50,0x5b52,0x4b60,0xa6e6,0xa4e0,0xd260,0xea65,0xd530,
0x5aa0,0x76a3,0x96d0,0x4afb,0x4ad0,0xa4d0,0x1d0b6,0xd250,0xd520,0xdd45,
0xb5a0,0x56d0,0x55b2,0x49b0,0xa577,0xa4b0,0xaa50,0x1b255,0x6d20,0xada0,
0x14b63,0x9370,0x49f8,0x4970,0x64b0,0x168a6,0xea50,0x6aa0,0x1a6c4,0xaae0,
0x92e0,0xd2e3,0xc960,0xd557,0xd4a0,0xda50,0x5d55,0x56a0,0xa6d0,0x55d4,
0x52d0,0xa9b8,0xa950,0xb4a0,0xb6a6,0xad50,0x55a0,0xaba4,0xa5b0,0x52b0,
0xb273,0x6930,0x7337,0x6aa0,0xad50,0x14b55,0x4b60,0xa570,0x54e4,0xd160,
0xe968,0xd520,0xdaa0,0x16aa6,0x56d0,0x4ae0,0xa9d4,0xa2d0,0xd150,0xf252,
0xd520,
)

LMONTHS = ('正', '二', '三', '四', '五', '六', '七', '八', '九', '十', '冬', '腊')
LNUM = ('一', '二', '三', '四', '五', '六', '七', '八', '九')


def _is_leap(y):
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def days_from_civil(y, m, d):
    n = 0
    for Y in range(1900, y):
        if _is_leap(Y):
            n += 1
    cum = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    doy = cum[m - 1] + d - 1 + (1 if m > 2 and _is_leap(y) else 0)
    return (y - 1900) * 365 + n + doy


def leap_month(y):
    return LUNAR_INFO[y - 1900] & 0xF


def leap_days(y):
    if leap_month(y) != 0:
        return 30 if (LUNAR_INFO[y - 1900] & 0xF0000) else 29
    return 0


def month_days(y, m):
    return 30 if (LUNAR_INFO[y - 1900] & 0x0FFFF & (1 << (16 - m))) else 29


def year_days(y):
    s = 29 * 12
    i = 0x8000
    while i >= 0x8:
        if LUNAR_INFO[y - 1900] & 0xFFF0 & i:
            s += 1
        i >>= 1
    return s + leap_days(y)


def solar2lunar(y, m, d):
    offset = days_from_civil(y, m, d) - days_from_civil(1900, 1, 31)
    if offset < 0 or y < 1900 or y > 2100:
        return None
    ly = 1900
    while ly < 2100:
        t = year_days(ly)
        if offset < t:
            break
        offset -= t
        ly += 1
    leap = leap_month(ly)
    lm = 1
    leap_used = False
    while lm <= 12:
        if leap != 0 and not leap_used and lm == leap + 1:
            ld = leap_days(ly)
            if offset < ld:
                return ly, leap, offset + 1, leap, True
            offset -= ld
            leap_used = True
        ld = month_days(ly, lm)
        if offset < ld:
            return ly, lm, offset + 1, leap, False
        offset -= ld
        lm += 1
    return ly, 12, 30, leap, False


def lunar_day_str(d):
    if d == 10:
        return "初十"
    if d == 20:
        return "二十"
    if d == 30:
        return "三十"
    p = {1: "十", 2: "廿", 3: "三"}.get(d // 10, "初")
    return p + LNUM[d % 10 - 1]


def lunar_str(y, m, d):
    r = solar2lunar(y, m, d)
    if r is None:
        return ""
    ly, lm, ld, leap, lflag = r
    return "农历" + ("闰" if lflag else "") + LMONTHS[lm - 1] + "月" + lunar_day_str(ld)


# ---------------- 节气(太阳视黄经) ----------------
TERMS = ("小寒", "大寒", "立春", "雨水", "惊蛰", "春分", "清明", "谷雨",
         "立夏", "小满", "芒种", "夏至", "小暑", "大暑", "立秋", "处暑",
         "白露", "秋分", "寒露", "霜降", "立冬", "小雪", "大雪", "冬至")


def _jd0(y, m, d):
    """公历 0 时的儒略日"""
    a = (14 - m) // 12
    yy = y + 4800 - a
    mm = m + 12 * a - 3
    return d + (153 * mm + 2) // 5 + 365 * yy + yy // 4 - yy // 100 + yy // 400 - 32045 - 0.5


def _sun_lon(jd):
    """太阳视黄经(度) —— Meeus 第 25 章低精度式, 误差约 0.01°(≈15 分钟)"""
    t = (jd - 2451545.0) / 36525.0
    l0 = 280.46646 + 36000.76983 * t + 0.0003032 * t * t
    m = 0.0174532925 * (357.52911 + 35999.05029 * t - 0.0001537 * t * t)
    c = ((1.914602 - 0.004817 * t - 0.000014 * t * t) * _sin(m)
         + (0.019993 - 0.000101 * t) * _sin(2 * m) + 0.000289 * _sin(3 * m))
    om = 0.0174532925 * (125.04 - 1934.136 * t)
    return (l0 + c - 0.00569 - 0.00478 * _sin(om)) % 360


def _ymd(days):
    """自 1970-01-01 的天数 -> (y, m, d)"""
    z = days + 719468
    era = (z if z >= 0 else z - 146096) // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + (3 if mp < 10 else -9)
    return (y + 1 if m <= 2 else y), m, d


def jieqi(y, m, d):
    """当天如果是节气则返回名称, 否则返回空串"""
    for k in ((m - 1) * 2, (m - 1) * 2 + 1):
        tgt = (285 + 15 * k) % 360
        jd = _jd0(y, m, 6 if k % 2 == 0 else 21)
        for _ in range(6):                       # 牛顿迭代求太阳黄经过 tgt 的时刻
            jd += ((tgt - _sun_lon(jd) + 180) % 360 - 180) / 0.98564736
        if _ymd(int(jd - 2440587.5 + 0.3333333)) == (y, m, d):   # 换算到东八区日期
            return TERMS[k]
    return ""
