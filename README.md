# ESP32-S3 墨水屏信息看板

基于 **ESP32-S3 (N16R8)** 的桌面墨水屏看板。仓库现在有两块屏、四个应用：

- **5.83 寸黑白屏（UC8179，648×480）** —— 「校园智能信息仪表盘」，2026-12-07 起的主开发对象，见第二节。
- **4.2 寸黑白红三色屏（SSD1683，400×300）** —— 课表、周视图看板、信息时钟三个旧应用，见第三~六节。

![校园智能信息仪表盘（648×480 黑白，当前主开发）](micropython/board_preview.png)

> 预览图与设备画面**逐像素一致**：版式代码与字库本地/设备共用，`gen_board.py` 出图前先跑 26 组渲染自检（`渲染自检: PASS`）。

> **两块屏驱动不通用**：5.83 寸走 `uc8179.py`（附录 A），4.2 寸走各应用内联的 SSD1683 驱动。接线相同，脚本不能互换。

---

## 一、应用一览

| 应用 | 屏幕 | 设备脚本 | 主要内容 | 刷新节奏 |
|---|---|---|---|---|
| **校园仪表盘** | 5.83" 黑白 648×480 | `board_main.py`（由 `gen_board.py` 生成） | 顶栏（WiFi/日期/周次/星期/农历节气/上屏时间）+ 天气（实况 + 今日 12h 曲线 + 未来 6 天）+ 今日课程表 + 本月日历 + 每日科普/成语/一言 | 10 分钟整屏；天气 30 分钟轮询，内容不变不写屏；跨节/跨天即时刷 |
| 课表（4.2" 默认） | 4.2" 三色 400×300 | `week_class_list.py` | 周看板同款头部 + 全框线课表；红数字节次、今日列反白、午休行、AQI | 启动 / 7·12·17 点 / 跨天，约 5 次·天 |
| 周视图看板 | 4.2" 三色 | `epd_week_board.py` | 七日滚动日历、逐日天气词、双温度折线、农历 | 每 180 分钟，可切深睡电池模式 |
| 信息时钟 | 4.2" 三色 | `epd_info_clock.py` | 大字号时钟、星期、农历·节气、湿度/日出日落/AQI | 每分钟 |

三色屏三个应用共用一个设备入口 `main.py`（改 import 即切换）；5.83 寸仪表盘目前**独立运行**，用 `mpremote run board_main.py` 拉起，尚未接管开机自启（见第十节）。

**整点提示灯**（仅三色屏课表）：整点用板载 RGB（WS2812B / GPIO48）闪蓝 3 下，不刷墨水屏。参数 `HOURLY_BLINK`、`BLINK_COLOR`、`BLINK_TIMES`、`BLINK_ON_MS`、`BLINK_OFF_MS`。

---

## 二、校园智能信息仪表盘（5.83 寸，黑白 648×480）

### 2.1 版面构成

版式按 1600×1200 设计稿等比 **0.405** 映射到 648×480，六张圆角卡片（`CARD_R=18`、1px 描边）：

| 区域 | 几何（`board_layout.py` 常量） | 内容 |
|---|---|---|
| 顶栏 | `TOP_Y/TOP_H = 4/30` | `WiFi+已连接 \| 2026年12月7日 \| 第50周 \| 星期一 \| 农历十月廿九 大雪`，右侧 `更新 15:42` |
| 天气卡（整行） | `R1_Y/R1_H = 40/126` | 左：52px 大温度 + 体感/湿度/风向风力/降水/AQI；中：`CV_X0..CV_X1 = 258..418` 今日 12 小时气温折线；右：未来 6 天 2×3 网格 |
| 今日课程表 | `R2_Y/R2_H = 172/178`，左缘 `ML=12`，右缘 `MID_R=432` | 节次/时间/课程/状态四列，6 行；进行中整行反白 |
| 本月日历 | `RIGHT_X=438` 起，右缘 `RIGHT=636` | 周一起始 7 列 × 6 行，今天为黑色胶囊反白 |
| 底部三卡 | `R3_Y/R3_H = 356/116`，宽度 `R3_W1/R3_W2 = 219/432` | 每日科普（灯泡）/ 每日成语（书本）/ 每日一言（引号） |

细节约定：

- 顶栏每段**逐段量宽**后再画分隔竖线，日期行用 `f18`、其余 `f16`，基线统一 `y+5`，图标下移同步（曾经的对齐偏差就是字号改小后 y 没跟着改）。
- 温度区间用全角 `～`（U+FF5E）；ASCII `~` 在宋体 14px 点阵里只有 2px 且贴字框顶部，上屏像个小斜点。
- 天气图标全部为**线稿**：晴 = 空心圆 + 8 道射线；多云 = 描边云 + 右肩小空心圆；阴/雨/雪 = 描边云 + 雨丝/雪点。云形是 28×13 掩膜常量 `CLOUD`，由 `blit()` 逐像素贴图。
- 课表右上是「周一 12月7日」胶囊徽章；状态由当前分钟对 `times` 区间判定：`已结束 / 进行中 / 未开始`。

### 2.2 数据来源

| 项 | 接口 | 用途 |
|---|---|---|
| 今日实况 + 7 天预报 | `api.open-meteo.com/v1/forecast`（`forecast_days=7`，含 `precipitation_probability_max`） | 温度/体感/湿度/风向风级/天气现象/6 天 `min～max` + 降水概率 |
| 逐时气温 | 同域 `&hourly=temperature_2m&forecast_days=2` | 中段折线取当前时刻起 12 个点 |
| 空气质量 | `air-quality-api.open-meteo.com`（`us_aqi`） | `空气 42 优 / 78 良 / 轻度 / 中度 / 重度` |
| 农历 · 节气 | `wb_lunar.py`（1900–2100），节气为 Meeus 低精度太阳黄经 | 顶栏 `农历十月廿九 大雪` |
| 每日内容 | `daily.json`（科普 10 / 成语 10 / 一言 10） | 底三卡；每次定时整屏 `_ROT += 1`，索引 `(doy + rot) % n` 轮换 |
| 课表 | `class_data.json` | 取「今天」这一列，配 `times` 判状态 |

全部走 **HTTP 免密钥**域名；结果缓存到 `wcache6.json`，取数失败时退回缓存，再失败用 `FALLBACK_WX` 占位，不黑屏。

### 2.3 刷新策略

```python
WX_EVERY = 30 * 60      # 天气轮询；只有当前/现象/6天/降水/AQI 变了才写屏
FULL_EVERY = 10 * 60    # 定时整屏，顺带换一条科普/成语/一言，压制残影
```

主循环每 20 秒醒一次（临近整屏点提前），触发条件：**跨天**（重读课表、农历）、**天气变化**、**课表状态签名变化**（跨节/课间/午休/放学，`signature(d)` 比对）、**满 10 分钟定时整屏**。

波形用 `init_part()`（`0xE5=0x6E` 深刷）：BUSY ≈ 2795ms，端到端 **3246ms**，静态内容对比度更实。快刷 `0x5A`（BUSY 1633ms）留给需要频繁翻页的场合；OTP 全刷在本屏不可用（附录 A.3）。

### 2.4 字库：全宋体点阵 + BF2 包

- 字体首选 `C:/Windows/Fonts/simsun.ttc`，`BASE = {14:(14,1), 16:(16,1), 18:(16,1), 22:(16,1), 52:(16,3)}` —— 18/22 档直接用 16px 点阵原尺寸，52 档是 16px 点阵 ×3（48px）。
- **`THRESH = 70`**，别改回 118：宋体的 CJK 在 14/16px 走内嵌点阵（0/255 两级，阈值无效），但 ASCII 是矢量细笔画，抗锯齿灰度只有 50–110，阈值偏高会把 `2` 的斜笔、`7` 的竖笔整行抹掉。
- 字库打包成 **BF2** 二进制 `board_fonts.bin`（当前 45412B：`f14=412 f16=434 f18=150 f22=92 f52=12` 字形）。格式：`b"BF2"` + 每字号 `[名长1B][名][字形数2B][数据长4B][索引 n×8][点阵]`，索引 8B/条 = **cp 大端 2B + w 1B + h 1B + dy 有符号 1B + 偏移 3B**。
- 索引常驻内存（约 7KB），点阵留在 flash 按需 `seek` 读取；因此**新增字形必须重跑 `gen_board.py`**，否则静默缺字。
- 字符池在 `gen_board.py`：`POOL14/16/18/22/52` 由 `NUM + LATIN + STATE + WEATHER + TITLE + 额外汉字` 拼成。**界面上新增任何文字，都要同步加进对应 POOL**；`TITLE` 里的「好好学习 天天向上 / 今日推荐阅读」等是早期文案预留，不影响当前版面。
- 中日韩字模的 `dy` 决定基线，`padx = max(1, round(bs/18.0))`；`52` 档由 16px 点阵放大 3 倍，笔画偏细属已知取舍。

### 2.5 内存（无 PSRAM，最容易踩的坑）

N16R8 的 8MB 是 Flash，不是 RAM；本机跑 `GENERIC_S3-20220618-v1.19.1`，**PSRAM 没映射**，可用堆只有一百多 KB。三层对策：

1. **帧缓冲分块**：`new_fb()` 返回 48 块 × 810B（`CH_ROWS=10` 行/块），`push_fb()` 按块写 `0x13`。编译后的大脚本把堆切得很碎，连 4860B 的连续块都申请不到。
2. **字库外置 BF2**：见 2.4，只有索引常驻。
3. **`cell_name()` / `_CLASS=[None]` 缓存**：只构建一次 `d2`，刷新前 `gc.collect()`。

当前整屏后空闲堆 **67104B**；再往版面里塞内容前先看 `[mem] free`。

### 2.6 构建、部署与自检

```bash
# 1) 本地生成（在 micropython\ 目录）
python gen_board.py            # 产出 board_main.py + board_fonts.bin + board_preview.png

# 2) 上传（同尺寸文件 mpremote 判 "Up to date"，先 rm 再 cp）
mpremote connect COM6 fs rm :board_fonts.bin
mpremote connect COM6 fs cp board_fonts.bin :board_fonts.bin
mpremote connect COM6 fs cp board_main.py   :board_main.py
mpremote connect COM6 fs cp class_data.json :class_data.json
mpremote connect COM6 fs cp daily.json      :daily.json
mpremote connect COM6 fs cp secrets.py      :secrets.py

# 3) 运行（前台观察日志）
mpremote connect COM6 run board_main.py
```

`gen_board.py` 跑完会打印 `渲染自检: PASS (26 种组合)`；`board_main.py` 是**生成物，不要手改**，所有改动都落在 `board_layout.py` / `gen_board.py` / `daily.json` / `class_data.json`。

上电日志样例：

```
[boot] board start
[wifi] ok
[wx] ok 晴 4 [4, 4, 3, 2, 1, 1, 0, 0, 1, 0, 0, 0]
[date] 农历十月三十 第50周
[mem] after data 67488
[draw] 首次整屏 rows=6
[epd] 整屏 3246 ms busy 2795 ms
[mem] free 67104
```

### 2.7 想改哪里

| 想改 | 动这里 |
|---|---|
| 卡片位置/大小/圆角 | `board_layout.py` 顶部常量（`TOP_Y/TOP_H`、`R1_Y/R1_H`、`R2_*`、`R3_*`、`CARD_R`） |
| 某个区块的内容/字号 | 对应 `draw_*` 函数；字号只用 `f14/f16/f18/f22/f52` |
| 界面出现新汉字 | 加进 `gen_board.py` 的 `POOL14/POOL16/...`，再重跑生成器 |
| 刷新节奏 / 波形 | `gen_board.py` 的 `WX_EVERY`、`FULL_EVERY`；`full_draw()` 里 `epd.init_part()` 换成 `init_fast()` 即快刷 |
| 名言/科普/成语内容 | `daily.json`，三类各 10 条，按天+轮换取模 |

---

## 三、硬件与接线

| 部件 | 型号 / 规格 |
|---|---|
| 主控 | ESP32-S3 N16R8（8MB Flash；本机固件未启用 PSRAM） |
| 屏 A（当前） | 5.83 inch 黑白，648×480，UC8179，FPC 标签 `HE0583A51` |
| 屏 B | 4.2 inch e-Paper (B)，400×300，黑白红三色，SSD1683 |
| 固件 | MicroPython v1.19.1 `GENERIC_S3-20220618`（另有 v1.27~v1.29 SPIRAM_OCT 试验固件，屏未跑通） |
| 通信 | SoftSPI 2MHz，polarity=0 / phase=0；USB 串口 CH343（本机 **COM6**） |

| 驱动板引脚 | ESP32-S3 GPIO |
|---|---|
| BUSY | 7 |
| RST | 8 |
| DC | 9 |
| CS | 10 |
| MOSI | 11 |
| SCK | 12 |
| MISO | 6 |

两块屏接线完全一致。原理图见 [`docs/ESP32-S3-SCH.pdf`](docs/ESP32-S3-SCH.pdf)，驱动参考见 [`docs/ref/GxEPD2_EPD.h`](docs/ref/GxEPD2_EPD.h)。

---

## 四、快速开始（三色屏三应用）

以下命令在仓库 `micropython/` 目录执行；本机串口为 **COM6**（早期文档写的 COM3 已过时），Linux / macOS 换成 `/dev/ttyUSB0` 等。

1. **准备工具**：
   ```bash
   pip install pillow pyserial mpremote esptool
   ```
   本地生成还需要中文字体：Windows 用 `msyh.ttc` / `simhei.ttf` / `simsun.ttc`（三色屏生成器挑 sans，仪表盘固定挑宋体）。

2. **刷 MicroPython 固件**（已烧录可跳过）：
   ```bash
   esptool.py --port COM6 erase_flash
   esptool.py --port COM6 write_flash 0x0 GENERIC_S3-20220618-v1.19.1.bin
   ```

3. **配置私有参数**：复制 `secrets.example.py` → `secrets.py`，`secrets.py` 已被 `.gitignore` 排除。
   ```python
   SSID = "YourWiFiSSID"
   PWD = "YourWiFiPassword"
   CITY = "青岛"
   LAT = "36.07"
   LON = "120.38"
   TZ = 8 * 3600
   ```

4. **上传并启动**（默认课表）：
   ```bash
   mpremote connect COM6 fs cp secrets.py :secrets.py
   mpremote connect COM6 fs cp main.py :main.py
   mpremote connect COM6 fs cp week_class_list.py :week_class_list.py
   mpremote connect COM6 fs cp class_data.json :class_data.json
   mpremote connect COM6 reset
   ```
   流程：连 WiFi → NTP（`cn.pool.ntp.org` 优先）→ 取天气/AQI → 刷屏，首次约 15 秒。

5. **看启动日志**：
   ```bash
   python tools/boot_capture.py COM6 38
   ```
   也可 `Ctrl-C` 进 REPL、`Ctrl-D` 软复位。

6. **切换三色屏应用**：改 `main.py` 的 `import`，重传 `main.py` + 对应设备脚本后复位。5.83 寸仪表盘不走这条路径，按 2.6 单独跑。

**电池模式（仅周看板）**：`gen_week_board.py` 里 `OFFGRID=True`，刷完深睡定时唤醒。

---

## 五、课表数据外置：`class_data.json`

课表内容不在代码里，而是 `class_data.json`（本地 `micropython/class_data.json` ↔ 设备根目录同名文件）。**5.83 寸仪表盘与三色屏课表共用这一份数据**。

| 字段 | 说明 |
|---|---|
| `rows` | 6 节 × 5 列（周一~周五）；字符串＝单行，`["上半","下半"]`＝折行 |
| `weekdays` | 表头星期名，列数随它变（三色屏 5 列 70px、7 列 50px 自适应） |
| `periods` | 节次列标签，缺省 `1..N` |
| `times` | 每节的 `[开始, 结束]`，仪表盘据此刻「进行中」 |
| `break` / `break_after` / `break_label` | 午休行内容、插入位置（默认第 4 节后）、节次标签（默认 `-`） |

改课表两步：编辑 JSON → 传上设备，下次刷屏自动重读，**不用重传主程序**。

> ⚠️ 字库是生成时固化的位图。课表出现**全新汉字**时：本地改 JSON → 重跑 `gen_week_class.py`（三色屏）或 `gen_board.py`（仪表盘）→ 重传脚本。只调换已有课程名则不需要。

三级兜底：**外置 JSON → 生成时注入脚本的 JSON 快照 → 全 `-` 占位课表**，文件缺失或 JSON 损坏都不会黑屏。

---

## 六、三色屏的刷新与屏幕特性

| 应用 | 关键配置 | 策略 |
|---|---|---|
| 课表 | `REFRESH_HOURS=(7,12,17)`、`CHECK_MIN=60`、`TEMP_DELTA=3` | 启动必刷 + 固定时刻 + 跨天；温差 ≥3°C 或现象变化补刷，约 5 次/天 |
| 周看板 | `REFRESH_MIN=180`、`OFFGRID=False` | 定时全刷 + 跨天强制刷 |
| 信息时钟 | `CLOCK_STEP_MIN=1`、`WEATHER_MIN=30`、`NTP_MIN=180` | 分钟级全刷 |

- **规律闪烁是物理特性**：全刷指令 `0x22=0xF7` 黑白红交替闪约 15 秒，不是故障。
- **三色屏不支持局部刷新**：小窗口写数据后用 `0x22=0xFF`，BUSY 与全刷相同（OTP 只烧了三色全刷波形）。5.83 寸黑白屏支持窗口刷新，见附录 A。证据见 [`micropython/experiments/`](micropython/experiments/)。
- 刷后 `0x07/0x03` 深睡；取数失败有退避。缓存 `wcache2.json` 由课表与周看板共用，周看板覆盖后 `aqi` 字段会丢（课表断网自动隐藏 AQI）。

---

## 七、开发流水线（预览先行）

```
版式源  board_layout.py / wb_layout.py / wb_class_layout.py + *.json
   ↓  生成器读字体(Pillow)或 HZK16 + 公共农历 wb_lunar.py + 字符池
构建器  gen_board.py / gen_week_board.py / gen_week_class.py / gen_info_clock.py
   ↓  产出：设备脚本 + 字库包 + 预览 PNG
验证    gen_board 内置渲染自检 / tests/ 桩跑与逐像素比对
   ↓
部署    mpremote fs cp → 设备 → run / reset
```

| 构建命令 | 产出 |
|---|---|
| `python gen_board.py` | `board_main.py` + `board_fonts.bin` + `board_preview.png`（宋体点阵，BF2 打包） |
| `python gen_week_class.py` | `week_class_list.py` + `week_class_preview.png`（按 JSON 动态构建字库） |
| `python gen_week_board.py` | `epd_week_board.py` + `week_board_preview.png` |
| `python gen_info_clock.py` | `epd_info_clock.py` + `info_clock_preview.png` |

> **目录约束**：生成器都以 `HERE = os.path.dirname(__file__)` 定位 `HZK16`、`wb_lunar.py`、版式源和数据文件，这些必须留在 `micropython/` 同一层；`tests/`、`tools/`、`experiments/` 可移动。

### 两套字库方案（都是踩坑结论）

- **三色屏应用**：≤17px 的汉字一律用 `HZK16` 点阵（矢量字体缩到 13–15px 时「度/新」顶点、「湿」的点笔会丢），数字与 `°`/`%` 用 4 倍超采样 + LANCZOS，阈值 `THRESH=170`。
- **5.83 寸仪表盘**：全宋体点阵。CJK 直接用宋体内嵌点阵，ASCII 走矢量 + 阈值 **70**；字号映射见 2.4，字模打包成 BF2 按需 seek。两套格式不要混用（三色屏是 `bytes([宽,高,dy])` 头，信息时钟是 `bytes([宽,高])` 头）。

---

## 八、测试与工具

全部在 `micropython/` 目录执行，只需 CPython + Pillow（串口工具另需 pyserial）：

| 命令 | 作用 | 通过标志 |
|---|---|---|
| `python gen_board.py` | 生成 5.83 寸仪表盘，内置 26 组渲染自检 | `渲染自检: PASS (26 种组合)` |
| `python tests/test_week_board_headless.py` | 周看板设备画布 vs 预览逐像素比对 | `mismatch: 0 / 120000` |
| `python tests/test_sim.py` | 信息时钟端到端 + 流式解析 | `SIM OK` |
| `python tests/sim_class.py` | 课表端到端：JSON/几何/缺字/热重载/AQI 配色 | `AQI color: OK` |
| `python tests/test_class_data.py` | 课表数据六组单测 | `ALL PASS` |
| `python tests/test_refresh.py` | 虚拟时钟验证课表刷新策略 | `刷新策略验证: PASS` |
| `python tools/boot_capture.py COM6 38` | 中断主循环 → 软复位 → 抓 38 秒日志 | 见 2.6 日志样例 |

`*_sim.png` 与 `layout_*.png` 由 `.gitignore` 排除；`*_preview.png` 入库作配图。`board_fonts.bin` 通过 `.gitignore` 的 `!micropython/board_fonts.bin` 例外**入库**——克隆即可直接上屏，不必重跑生成器。

---

## 九、目录结构

```
esp32-s3-n16r8/
├── README.md                     # 本文档
├── .gitignore                    # 私有配置 / 归档 / 产物忽略规则
├── docs/
│   ├── ESP32-S3-SCH.pdf          # 开发板原理图
│   └── ref/GxEPD2_EPD.h          # 驱动参考
├── micropython/
│   ├── main.py                   # 三色屏设备入口(默认课表), 异常自恢复
│   ├── secrets.example.py        # 私有配置模板 → 复制为 secrets.py(不入库)
│   ├── class_data.json           # 课表数据(两个屏共用)
│   ├── daily.json                # 仪表盘每日内容: 科普/成语/一言 各 10 条
│   ├── wb_lunar.py               # 公共农历/节气算法(1900-2100)
│   ├── uc8179.py                 # 5.83寸 UC8179 驱动(附录 A)
│   ├── HZK16                     # 16×16 GB2312 点阵(三色屏用)
│   │
│   │   ── 5.83 寸仪表盘(当前主开发) ──
│   ├── board_layout.py           #   版式 + 画布 + 图标 + 字库读取(设备/预览共用)
│   ├── gen_board.py              #   构建器: 字库打包 + 数据层 + 主循环 → 设备脚本
│   ├── board_main.py             #   设备脚本(生成物, 勿手改)
│   ├── board_fonts.bin           #   宋体点阵字库包(BF2, 生成物, 已入库)
│   ├── board_preview.png         #   预览图
│   │
│   │   ── 三色屏应用 A/B/C ──
│   ├── wb_class_layout.py        #   课表版式 + 外置数据加载
│   ├── gen_week_class.py         #   构建器 → week_class_list.py + 预览
│   ├── wb_layout.py              #   周看板版式
│   ├── gen_week_board.py         #   构建器 → epd_week_board.py + 预览
│   ├── gen_info_clock.py         #   构建器 → epd_info_clock.py + 预览
│   ├── preview_alt.py            #   周看板版式方案对比渲染
│   ├── preview_foot5.py          #   周看板底部指标候选渲染
│   ├── tests/                    #   本地无头验证(不接硬件)
│   ├── tools/boot_capture.py     #   串口启动日志捕获
│   └── experiments/              #   硬件实验: 局部刷新 / LUT 波形扫描
└── _local/                       # 本地归档(.gitignore 排除, 见第十一节)
```

### 设备端文件清单（flash 根目录）

| 文件 | 作用 |
|---|---|
| `boot.py` | 空模板 |
| `main.py` | 三色屏入口（导入主程序，异常自恢复） |
| `board_main.py` | 5.83 寸仪表盘主程序（驱动 + 版式 + 数据层 + 主循环） |
| `board_fonts.bin` | 仪表盘字库包（45412B，BF2） |
| `class_data.json` | 课表数据（改内容只覆盖这个） |
| `daily.json` | 每日科普/成语/一言 |
| `week_class_list.py` / `epd_week_board.py` / `epd_info_clock.py` | 三色屏三个应用（可选） |
| `secrets.py` | WiFi / 城市 / 经纬度（私有，不入库） |
| `wcache6.json` | 仪表盘天气缓存（运行时生成） |
| `wcache2.json` / `wcache.json` | 三色屏缓存（运行时生成） |

---

## 十、已知限制与后续方向

- **仪表盘没有时钟**：刻意不做分钟级刷新（残影与波形损耗）。顶栏「更新 15:42」是上次上屏时间，不是当前时间。
- 仪表盘的开机自启还没接：`main.py` 仍指向三色屏课表，约 12 秒后会把屏刷成旧画面。要么把 `board_main.py` 设为入口，要么保留手动 `mpremote run`。
- 今日气温曲线在冬季近乎平线（波动 <3°C），可改为全天 24 小时曲线；用户尚未拍板。
- 卡片标题与正文同为 16px 点阵，层级感偏弱；可选「标题 2 倍点阵」或「标题叠 1px 描边」。
- 48px 大温度由 16px 点阵放大 3 倍，笔画偏细。
- 位图字库只覆盖生成时字符池：新增文案/课程名含新汉字，必须重跑生成器，否则缺字（不报错）。
- 三色屏无灰阶、无局部刷新，每次全刷约 15 秒并闪烁；信息时钟每分钟一刷最明显。
- 设备端全部走 HTTP（免密钥）：`api.open-meteo.com`、`air-quality-api.open-meteo.com`、`wttr.in`。
- 可扩展方向：EC11 编码器做待办勾选、BME280 室内外温湿度、天气图标按 WMO 码细分（雷阵雨/冻雨）。

---

## 十一、仓库整理说明

2026-12-08 已清理历史调试产物（`_local/` 下的一次性探测脚本、串口日志、放大截图、弃用字体等，约 15MB）。`_local/` 仍被 `.gitignore` 排除，现在只保留可复用素材：

| 保留 | 内容 |
|---|---|
| `_local/firmware/` | MicroPython 固件 `.bin`（v1.19.1 / v1.27~v1.29）、flash dump，重刷用 |
| `_local/dup/` | `ESP32-S3-SCH.pdf` 副本 |
| `_local/ref/` | `GxEPD2_EPD.h` 驱动参考 |

同日其他整理：

- `.gitignore` 增加 `!micropython/board_fonts.bin`，字库包入库；`*.bin` 仍忽略固件类文件。
- 仪表盘的运行日志改写到系统临时目录（`%TEMP%\esp32_dash_run.log`），不再落在仓库里。
- `_local/logs/`、`_local/debug/`、`_local/uc8179/`（UC8179 点亮期试验脚本）等已删除，对应结论都写进了附录 A 与 2.4/2.5。

---

## 十二、常见问题

| 现象 | 原因与处理 |
|---|---|
| 仪表盘数字缺笔画（`2`、`7` 断行） | 字库阈值偏高，`gen_board.py` 的 `THRESH` 应为 **70**；改完重跑生成器与重传 `board_fonts.bin` |
| 界面出现方块 / 空白，日志无报错 | 新汉字没进 `POOL14/16/...`，加进字符池后重跑 `gen_board.py` |
| 上传了新的 `board_fonts.bin` 但画面没变 | `mpremote` 按大小判 `Up to date`，先 `fs rm :board_fonts.bin` 再 `cp` |
| `MemoryError` | 帧缓冲必须走 `new_fb()` 分块；解析 JSON 前 `gc.collect()`；别在设备端拼大 `bytes` |
| 屏幕发灰、不是纯黑白 | 波形问题：用 `init_part()`（`0xE5=0x6E`）深刷；`0x5A` 快刷对比略淡；OTP 全刷在本屏不可用 |
| 三色屏规律闪 15 秒 | 三色全刷物理特性，非故障；改 `REFRESH_HOURS` / `REFRESH_MIN` / `CLOCK_STEP_MIN` |
| 启动日志 `[class] missing glyphs: ...` | 课表含新汉字，重跑对应生成器并重传脚本 |
| 改了 `class_data.json` 没反应 | 下次刷新才生效（仪表盘跨节即有变化，或等 10 分钟整屏）；也可重跑 `mpremote run` |
| 串口打不开 | 本机是 **COM6**（CH343）；同时只允许一个进程占用，先关掉残留的 `mpremote` |

---

## 附录 A：5.83 寸黑白 UC8179 屏（648×480）

### A.1 硬件

| 项 | 值 |
|---|---|
| 屏幕 | 5.83 inch 黑白，648×480，驱动 IC **UC8179**，支持快刷 / 局刷 |
| FPC 标签 | `HE0583A51` |
| 接线 | BUSY=7 RST=8 DC=9 CS=10 MOSI=11 SCK=12 MISO=6 |
| 驱动板采样电阻 | 保持默认 **R8 = 0.47Ω**；R9 = 3Ω 是给小尺寸屏用的，不建议换 |
| 状态回读 | **不可用**：MISO 走 GPIO6 无有效回路，`0x70`/`0x71` 恒为 0，只能看画面 |

### A.2 用法

```python
import uc8179

epd = uc8179.EPD()          # 引脚用默认值
epd.init_fast()             # 快刷波形（BUSY≈1633ms）
epd.show(buf)               # 整屏；buf 为 38880B，位 1 = 白
epd.show_window(buf, 224, 180, 423, 299)   # 局部刷新
epd.clear(uc8179.WHITE)
epd.sleep()
```

| 接口 | 说明 |
|---|---|
| `EPD(...)` | 引脚/SPI 速率可覆盖，默认即上表接线，`2MHz SoftSPI` |
| `init_fast()` | 快刷 `0xE5=0x5A`，BUSY 约 1633ms |
| `init_part()` | 深刷 `0xE5=0x6E`，BUSY 约 2795ms，对比度更实（仪表盘用它） |
| `show(buf)` | 整屏刷新 |
| `show_window(buf, x0, y0, x1, y1)` | 局部刷新，`x0`/`x1` 需 8 像素对齐 |
| `clear(color)` / `sleep()` | 整屏填充（临时分配一整帧）/ 掉电深睡 |

**帧格式**：1bpp，81 字节/行，648×480 = **38880 字节**，**位 1 = 白、位 0 = 黑**（标准极性，无需反转）。

### A.3 六条硬结论（实测）

1. **OTP 全刷波形不可用**：`0x00=0x1F` + `0x04` + `0x10`/`0x13` + `0x12` 这条最常规路径，无论送什么数据，画面都停在均匀深灰黑。
2. **可用路径是寄存器波形**：`0xE0=0x02` 选寄存器 LUT，配 `E5=0x6E`（深/局刷）或 `E5=0x5A`（快刷），数据走 `0x91` + `0x90` 窗口 + `0x13` + `0x12`，收尾 `0x92`。`uc8179.py` 已封装。
3. **极性是标准的**：`0xFF=白`、`0x00=黑`，早期"反相"是误判。
4. **`0x90` 窗口真实生效**：只驱动窗口区像素，其余原样保留。
5. **波形时长与窗口大小无关**：整屏 2804ms vs 200×120 窗口 2754ms，只差噪声级。局刷只省 SPI 传输。
6. **快刷对比度无明显衰减**，日常内容可用；但大面积实地（反白行）用 `0x6E` 更干净。

### A.4 实测性能

| 波形 | BUSY | 端到端 | 说明 |
|---|---|---|---|
| 快刷 `E5=0x5A` | 1633ms | 2.08s | 翻页/联调用 |
| 深刷 `E5=0x6E` | 2795ms | 3.25s | **仪表盘当前选择**，静态长留 |

端到端与 BUSY 的差值主要是一次 38880B @2MHz 的 SPI 传输（约 0.45s）。

### A.5 设计约束

- 刷新按「次/分钟」设计，做不到秒级动画。
- 局部更新优先 `show_window()`：不驱动非目标区域，残影与亮度漂移风险更低。
- 上电后必须先 `init_fast()` / `init_part()` 再写入；`sleep()` 后同样要重新初始化。
- 一整帧 38880B，内存紧张时不要同时持有两份帧缓冲（本机空闲堆约 67KB，必须分块）。