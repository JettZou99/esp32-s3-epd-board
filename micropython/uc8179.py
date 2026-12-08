# uc8179.py —— 5.83 inch 648x480 黑白墨水屏驱动(UC8179)
#
# === 本仓库实测结论(2026-12-07, 详见 .workbuddy/memory) ===
# 1. 极性: 0xFF=白 / 0x00=黑, 标准极性, 不需要反转。
# 2. OTP 全刷波形在本屏上不可用: 0x00=0x1F + 0x04 PON + 0x10/0x13 + 0x12
#    无论送什么数据, 画面都停在均匀深灰黑, 像素推不动 —— 不要走这条路径。
# 3. 可用路径是"寄存器波形": 0xE0=0x02 选定寄存器 LUT,
#    再配 E5=0x6E(局刷) 或 E5=0x5A(快刷); 数据写入走 0x91 + 0x90 窗口 + 0x13 + 0x12, 收尾 0x92。
# 4. 实测耗时: 快刷 BUSY 1633ms / 端到端 2.08s; 局刷 BUSY 2805ms / 端到端 3.26s。快刷对比度无衰减。
# 5. 0x90 窗口真实生效(只有窗口区被驱动), 但波形时长与窗口大小无关 ——
#    局刷只省 SPI 传输, 不省波形时间。刷新节奏按"次/分钟"设计, 做不到秒级。
# 6. 状态寄存器读不回来(MISO 走 GPIO6 无回路), 0x70/0x71 恒为 0, 判读只能靠画面。
#
# 接线(与旧 SSD1683 三色屏一致): BUSY=7 RST=8 DC=9 CS=10 MOSI=11 SCK=12 MISO=6
# 帧格式: 1bpp, 81 字节/行, 648x480 = 38880 字节, 位 1 = 白
import machine
import time

WHITE = 0xff
BLACK = 0x00


def frame(color=WHITE):
    # MicroPython 1.19 不支持 bytearray * int, 这里用 bytes 再转
    return bytearray(bytes([color]) * EPD.FRAME)


class EPD:
    W = 648
    H = 480
    RB = W // 8              # 81 字节/行
    FRAME = RB * H           # 38880 字节

    def __init__(self, busy=7, rst=8, dc=9, cs=10,
                 mosi=11, sck=12, miso=6, baudrate=2000000):
        self.busy = machine.Pin(busy, machine.Pin.IN, machine.Pin.PULL_UP)
        self.rst = machine.Pin(rst, machine.Pin.OUT, value=1)
        self.dc = machine.Pin(dc, machine.Pin.OUT, value=1)
        self.cs = machine.Pin(cs, machine.Pin.OUT, value=1)
        self.spi = machine.SoftSPI(baudrate=baudrate, polarity=0, phase=0,
                                   sck=machine.Pin(sck), mosi=machine.Pin(mosi),
                                   miso=machine.Pin(miso))
        self.last_busy_ms = 0

    # ---------- 底层 ----------
    def cmd(self, c, data=None):
        self.dc.value(0)
        self.cs.value(0)
        self.spi.write(bytes([c]))
        if data is not None:
            self.dc.value(1)
            self.spi.write(data)
        self.cs.value(1)
        self.dc.value(1)

    def wait_busy(self, tag="", timeout=40000):
        # UC8179: BUSY 低=忙, 高=空闲
        t0 = time.ticks_ms()
        while self.busy.value() == 0:
            if time.ticks_diff(time.ticks_ms(), t0) > timeout:
                raise RuntimeError("busy timeout: " + tag)
            time.sleep_ms(10)
        self.last_busy_ms = time.ticks_diff(time.ticks_ms(), t0)
        return self.last_busy_ms

    def reset(self):
        self.rst.value(1)
        time.sleep_ms(200)
        self.rst.value(0)
        time.sleep_ms(2)          # 厂商参考值 2ms, 不要拉长
        self.rst.value(1)
        time.sleep_ms(200)

    # ---------- 上电初始化 ----------
    def init_fast(self):
        # 快刷: BUSY 1633ms. 日常首选
        self.reset()
        self.cmd(0x00, b"\x1f")            # PSR: 1bpp
        self.cmd(0x50, b"\x29\x07")        # CDI
        self.cmd(0xe0, b"\x02")            # 选定寄存器波形
        self.cmd(0xe5, b"\x5a")            # 快刷倍率
        self.cmd(0x04)                     # PON
        time.sleep_ms(100)
        return self.wait_busy("power-on")

    def init_part(self):
        # 局刷波形: BUSY 2805ms. 对比度更"重", 静态内容可用
        self.reset()
        self.cmd(0x00, b"\x1f")
        self.cmd(0xe0, b"\x02")
        self.cmd(0xe5, b"\x6e")
        self.cmd(0x04)
        time.sleep_ms(100)
        return self.wait_busy("power-on")

    # ---------- 写入 ----------
    def set_window(self, x0, y0, x1, y1):
        self.cmd(0x91)                     # PARTIAL_IN
        self.cmd(0x90, bytes([(x0 >> 8) & 0xff, x0 & 0xff,
                              (x1 >> 8) & 0xff, x1 & 0xff,
                              (y0 >> 8) & 0xff, y0 & 0xff,
                              (y1 >> 8) & 0xff, y1 & 0xff, 0x01]))

    def show(self, buf):
        # 整屏刷新, 需先 init_fast() / init_part()
        return self.show_window(buf, 0, 0, self.W - 1, self.H - 1)

    def show_window(self, buf, x0, y0, x1, y1, old=None):
        # 局部刷新: buf 只含窗口区数据, 宽需按 8 像素对齐(每行 (x1-x0+1)/8 字节)
        # old: 该窗口"屏上当前画面"的同尺寸数据。连续局刷同一区域时必须提供,
        #      否则 OLD 平面(0x10)仍是更早的画面, 由黑转白的像素不会被驱动(残留)。
        self.set_window(x0, y0, x1, y1)
        self.cmd(0x50, b"\xa9\x07")
        t0 = time.ticks_ms()
        if old is not None:
            self.cmd(0x10, old)            # OLD 平面
        self.cmd(0x13, buf)                # NEW 平面
        self.cmd(0x12)
        time.sleep_ms(100)
        self.wait_busy("refresh")
        self.cmd(0x92)                     # PARTIAL_OUT
        return time.ticks_diff(time.ticks_ms(), t0)

    def clear(self, color=WHITE):
        # 注意: 会临时分配一整帧(38880B)
        return self.show(frame(color))

    # ---------- 休眠 ----------
    def sleep(self):
        self.cmd(0x50, b"\xf7")
        self.cmd(0x02)                     # POFF
        self.wait_busy("power-off")
        self.cmd(0x07, b"\xa5")            # deep sleep