# Razer Mako X 省电设置 / Power Saving

绕过 Razer Synapse 直接读写 **Razer Mako X（雷蛇灰鲭鲨 X）** 的省电配置。
Write power-saving settings to the **Razer Mako X** directly, bypassing Razer Synapse.

解决 Synapse 无法保存节能待机时间的问题——不是操作问题，是 Synapse 该设备模块的 bug。
Fixes Synapse's inability to save the auto-sleep timeout — a bug in its Mako X module, not user error.

**中文** | [English](#english)

![界面截图 / Screenshot](docs/screenshot-zh.png)

---

# 中文

## 问题

Razer Synapse 的 Mako X 模块（productId `1453`）在写入省电设置时存在缺陷：

| Synapse 版本 | 现象 |
|---|---|
| 4.0.896（正式版） | 报错 `RzDevice.setSilenceDetectionControl is not a function`，写入中断 |
| 4.0.959（Beta） | 报错消失，但收到 `ON_SET_POWER_SAVING` 后不下发任何 HID 指令，静默失败 |

结果就是：界面上改了待机时间，指令发出去就失败了，设备始终保持原值。
Mako X 的模块版本是 `1.0.0`，Razer 服务器更新清单返回 `null`，升级 Synapse 主程序也不会修好它。

**设备固件本身完全支持这些设置**，坏的只是 Synapse 的写入通道。本项目直接走 HID 协议写入。

## 功能

- **四个时长档**：15 / 30 / 45 / 60 分钟（与官方一致），外加关闭节能
- **关闭节能**只关闭固件的自动休眠开关，**不改待机时长**——切回任一档位时原时长还在
- 设置写入设备固件，**断电重启不丢**
- 中文 / 英文双语，自动识别系统语言，可手动切换
- 检测 Synapse 占用，可一键退出

## 快速开始

### 直接用（推荐）

从 [Releases](../../releases) 下载 `MakoXPowerSaving.exe` 双击运行，单文件，不需要装 Python 或任何依赖。

界面上的档位按钮一点即写入，所有操作都有回读确认。

### 命令行

```bash
python -m pip install hidapi

python mako_power.py status              # 读取当前状态
python mako_power.py on --minutes 30     # 开启省电，30 分钟无信号后休眠
python mako_power.py off                 # 关闭自动休眠（时长保持不变）
python mako_power.py set --minutes 60    # 只改时长，不动开关
python mako_power.py -v raw              # 诊断：打印原始 HID 报文
```

## 使用前提

**修改前请先退出 Razer Synapse。**

Synapse 运行时会缓存设备状态，工具写入后它的界面不会立即刷新，看起来像「改了没生效」。
GUI 顶部有「退出 Synapse 并连接」按钮，一键处理。

退出后改完可以直接重新打开 Synapse，它不会覆盖已经写入的值（实测确认）。

## 实现原理

从 Synapse 缓存里逆向出 Mako X 模块的 HID 协议，直接跟设备对话。

### 协议要点

设备：VID `0x1532` / PID `0x05AD`，reportId `7`，reportLength `64`

**关键**：必须用 `usage_page 0x000C` 接口（Col01）。另一个 `0xFF00`（Col02）能 open 但读写均返回 `-1`。

指令表（格式 `[载荷长度, class, id]`）：

| 指令 | 常量 | 载荷 | 返回 |
|---|---|---|---|
| Get Auto Sleep Mode | `[1, 7, 136]` | `[profileId]` | `[profileId, enabled]` |
| Set Auto Sleep Mode | `[2, 7, 8]` | `[profileId, enabled]` | — |
| Get Time To Sleep | `[0, 7, 131]` | `[]` | `[秒数高, 秒数低]` |
| Set Time To Sleep | `[2, 7, 3]` | `[秒数高, 秒数低]` | — |

### 一个踩过的坑

读开关最初用的是 `[3, 7, 133]`，一直返回 `status=5`（指令不支持），于是误判成「固件写入假成功」，只能用「把时长拉到 65535 秒」来规避。

重新反编译模块后发现问题在模块里这段代码：

```js
g = (new Uint8Array([3,7,133]), new Uint8Array([3,7,134]), ...,
     new Uint8Array([1,7,136]))
```

这是逗号表达式，**实际取值是最后一项 `[1,7,136]`**，前面全是弃用值。导出表 `bm:()=>g` 对应 `Get Auto Sleep Mode`。

改用 `id=136` 后开关读写完全正常，才确认「关闭节能」可以真正关掉开关，不需要靠改时长规避。

### 报文格式

64 字节（reportId 前缀 + 63 字节体）：

```
buf[0]   = 0                状态位
buf[1]   = transactionId    1..31 自增循环
buf[2..3] = 命令载荷长度     （>255 时才用高字节）
buf[4..5] = 数据长度
buf[6]   = class
buf[7]   = id
buf[8..] = 载荷
buf[61]  = 校验和           buf[2..62] 异或
buf[62]  = 0
```

响应（`get_feature_report(7, 64)`）：

```
r[1]  = status    0=设备错误 1=超时 2=成功 3=参数拒绝 5=指令不支持
r[2]  = transactionId
r[6]  = class
r[7]  = id
r[8]  = dataLen
r[9..] = data
```

读写方式：写入必须用 `send_feature_report`（返回 64 表示成功），`write()` 返回 `-1`。

更完整的协议说明见 [`mako_power.py`](mako_power.py) 顶部注释。

## 实测记录

| 项目 | 结果 |
|---|---|
| 四个时长档写入（900/1800/2700/3600 秒） | 开关开启 + 时长全部回读一致 |
| 关闭档（只关开关，不写时长） | `enabled=0`，时长保持原值 |
| USB 禁用/启用后 | 设置保持，已持久化到固件 |
| Synapse 启动后读回 | `enabled=1`、`timeToSleep=1800` 正确识别，未覆盖 |
| 切语言耗时 | 1–3 ms |
| 打包后启动 | 无控制台窗口（`CREATE_NO_WINDOW`） |

## 已知限制

- 只有 Mako X（PID `05AD`）测试过，同系列其他型号未验证
- 依赖逆向出的私有协议，固件更新后指令行为可能变化
- 每次修改需先退出 Synapse（它会缓存旧状态）
- 仅 Windows（用到 `tasklist` / `taskkill` / Win32）

---

# English

![Screenshot](docs/screenshot-en.png)

## The problem

Razer Synapse's Mako X module (productId `1453`) is broken when writing power-saving settings:

| Synapse version | Symptom |
|---|---|
| 4.0.896 (stable) | Throws `RzDevice.setSilenceDetectionControl is not a function`, write aborts |
| 4.0.959 (beta) | Error is swallowed, but no HID command is sent after `ON_SET_POWER_SAVING` — fails silently |

Either way, the standby timeout you pick in the UI never reaches the device.
The Mako X module is stuck at `1.0.0` and Razer's update manifest returns `null`, so upgrading
Synapse itself does not fix it.

**The firmware fully supports these settings** — only Synapse's write path is broken.
This project talks to the device directly over HID.

## Features

- **Four timeout presets**: 15 / 30 / 45 / 60 min (matching the official app), plus power saving off
- **"Off" only clears the firmware's auto-sleep switch** and leaves the standby timeout untouched,
  so switching back to any preset restores your previous value
- Written to device firmware — **survives unplug and reboot**
- Chinese / English UI, auto-detects system language, manual toggle available
- Detects a running Synapse and offers a one-click quit

## Quick start

### Prebuilt binary (recommended)

Grab `MakoXPowerSaving.exe` from [Releases](../../releases) and run it. Single file, no Python or dependencies needed.

Clicking a preset writes immediately; every write is verified by reading back.

### Command line

```bash
python -m pip install hidapi

python mako_power.py status              # read current state
python mako_power.py on --minutes 30     # enable, sleep after 30 min without audio
python mako_power.py off                 # disable auto sleep, keep the timeout
python mako_power.py set --minutes 60    # change timeout only, leave the switch alone
python mako_power.py -v raw              # diagnose: dump raw HID reports
```

## Before you start

**Windows 10/11 (x64). Quit Razer Synapse before making changes.**

Synapse caches device state, so its UI will not refresh after an external write — it looks like
nothing happened. The GUI's top bar has a **Quit** button that shuts Synapse down and then
connects to the device.

Once you're done, you can reopen Synapse freely; it will not overwrite the values written here
(verified on hardware).

## How it works

The HID protocol was reverse-engineered from the Mako X module cached by Synapse.

### Protocol essentials

Device: VID `0x1532` / PID `0x05AD`, reportId `7`, reportLength `64`

**Important**: you must use the `usage_page 0x000C` interface (Col01). The other one,
`0xFF00` (Col02), opens fine but every read and write returns `-1`.

Commands (format `[payload length, class, id]`):

| Command | Constant | Payload | Returns |
|---|---|---|---|
| Get Auto Sleep Mode | `[1, 7, 136]` | `[profileId]` | `[profileId, enabled]` |
| Set Auto Sleep Mode | `[2, 7, 8]` | `[profileId, enabled]` | — |
| Get Time To Sleep | `[0, 7, 131]` | `[]` | `[secs_hi, secs_lo]` |
| Set Time To Sleep | `[2, 7, 3]` | `[secs_hi, secs_lo]` | — |

### A pitfall worth documenting

The switch was originally read with `[3, 7, 133]`, which always returned `status=5`
(unsupported command). That led to the mistaken conclusion that the firmware accepted writes
but ignored them — and to a workaround that clamped the timeout to 65535 s.

Re-decompiling the module revealed the culprit:

```js
g = (new Uint8Array([3,7,133]), new Uint8Array([3,7,134]), ...,
     new Uint8Array([1,7,136]))
```

That is a comma expression — **the actual value is the last item, `[1,7,136]`**; everything
before it is dead code. The export map has `bm:()=>g` for `Get Auto Sleep Mode`.

With `id=136` the switch reads and writes perfectly, which is what made it possible to
actually turn power saving off, instead of relying on the timeout workaround.

### Packet format

64 bytes (reportId prefix + 63-byte body):

```
buf[0]   = 0                status
buf[1]   = transactionId    1..31, wraps around
buf[2..3] = command length  (buf[2] stays 0 unless > 255)
buf[4..5] = data length
buf[6]   = class
buf[7]   = id
buf[8..] = payload
buf[61]  = checksum         XOR of buf[2..62]
buf[62]  = 0
```

Response (`get_feature_report(7, 64)`):

```
r[1]  = status    0=device error 1=timeout 2=success 3=rejected 5=unsupported
r[2]  = transactionId
r[6]  = class
r[7]  = id
r[8]  = dataLen
r[9..] = data
```

I/O: writes must go through `send_feature_report` (returns 64 on success); `write()` returns `-1`.

A fuller protocol write-up lives in the docstring at the top of [`mako_power.py`](mako_power.py).

## Verified on hardware

| Test | Result |
|---|---|
| All four timeout presets (900/1800/2700/3600 s) | Switch and timeout both read back correctly |
| "Off" preset (switch only, no timeout write) | `enabled=0`, timeout unchanged |
| After USB disable/enable | Settings retained, persisted to firmware |
| Synapse reads back after restart | `enabled=1`, `timeToSleep=1800` recognized, not overwritten |
| Language toggle latency | 1–3 ms |
| Packaged exe cold start | No console window (`CREATE_NO_WINDOW`) |

## Known limitations

- Only tested on Mako X (PID `05AD`); other models in the lineup are unverified
- Relies on a reverse-engineered private protocol — a firmware update may change behavior
- You must quit Synapse before each change (it caches device state)
- Windows only (`tasklist` / `taskkill` / Win32 APIs)

[↑ Back to 中文](#中文)

---

## 项目结构 / Project layout

```
razer-mako-x-power-saving/
├── mako_power.py        # 协议层 + 命令行 / protocol layer + CLI
├── mako_power_gui.py    # 图形界面 / GUI (PySide6)
├── mako_power_gui.spec  # PyInstaller 打包配置 / build config
├── version_info.txt     # exe 版本资源 / exe version resource
├── assets/
│   ├── logo.png         # Razer 三头蛇 logo / Razer logo
│   ├── product.png      # Mako X 产品图 / product image
│   └── app.ico          # 应用图标 / app icon
├── docs/                # 截图 / screenshots
└── requirements.txt
```

## 自己打包 / Build from source

```bash
python -m pip install -r requirements.txt
python -m PyInstaller mako_power_gui.spec --clean --noconfirm
```

产物在 `dist/MakoXPowerSaving.exe` / Output lands in `dist/MakoXPowerSaving.exe`.

## 免责声明 / Disclaimer

非官方工具，与 Razer Inc. 无关。通过私有 HID 协议直接写设备固件，使用风险自负。
Razer、Mako X 及相关标识是 Razer Inc. 的商标。

Unofficial tool, not affiliated with Razer Inc. Writes to device firmware over a private HID
protocol — use at your own risk. Razer, Mako X and related marks are trademarks of Razer Inc.

## License

MIT
