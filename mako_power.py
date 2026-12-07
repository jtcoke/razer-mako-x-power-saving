#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Mako X 省电设置
===============

绕过 Razer Synapse 直接读写 Razer Mako X（雷蛇灰鲭鲨 X）的省电配置。

背景
----
Synapse 的 Mako X 模块（productId 1453）在写入省电设置时存在缺陷：

  - Synapse 4.0.896（正式版）：调用不存在的原生接口，报错
    `RzDevice.setSilenceDetectionControl is not a function`，写入中断
  - Synapse 4.0.959（Beta）：报错消失，但收到 ON_SET_POWER_SAVING 后
    不下发任何 HID 指令，静默失败

设备固件本身完全支持这些设置，只是 Synapse 的写入通道坏了。
本工具直接走 HID 协议写入，绕开 Synapse。

协议（逆向自 Synapse 模块 1453/mw/3487.05b665d387fbe8312d75.js）
----------------------------------------------------------------
设备类 rzDevice40，reportLength=64，reportId=7，claimInterface=0
接口：usage_page 0x000C（Col01）——注意不是 0xFF00（Col02 读写均失败）

指令常量（格式 [载荷长度, class, id]）：
  Get Auto Sleep Mode : [1, 7, 136]  载荷 = [profileId]  → [profileId, enabled]
  Set Auto Sleep Mode : [2, 7, 8]    载荷 = [profileId, enabled]
  Get Time To Sleep   : [0, 7, 131]  载荷 = []
  Set Time To Sleep   : [2, 7, 3]    载荷 = [秒数高字节, 秒数低字节]

  注意：Get Auto Sleep Mode 早期误用 [3, 7, 133]，那在模块里是逗号表达式的
  弃用值，实测返回 status=5（指令不支持），会让人误以为"写入无效"。

报文布局（63 字节 + reportId 前缀）：
  buf[0] = 0                     状态位
  buf[1] = transactionId         1..31 自增循环
  buf[2] = 命令载荷长度高字节     仅当 >255 时使用
  buf[3] = 命令载荷长度低字节
  buf[4] = 数据长度高字节
  buf[5] = 数据长度
  buf[6] = class
  buf[7] = id
  buf[8..] = 载荷
  buf[61] = 校验和              buf[2..62] 全部异或
  buf[62] = 0

响应解析（get_feature_report 返回，r[0] 是 reportId）：
  r[1] = status   0=设备错误 1=超时 2=成功 3=参数拒绝 5=指令不支持
  r[2] = transactionId
  r[6] = class
  r[7] = id
  r[8] = dataLen
  r[9..] = data

用法
----
  python mako_power.py status              # 读取当前省电状态
  python mako_power.py off                 # 关闭自动休眠
  python mako_power.py on --minutes 30     # 开启省电，30 分钟无信号休眠
  python mako_power.py set --minutes 60    # 只改时长，不动开关
  python mako_power.py raw                 # 诊断：打印原始响应
"""

import argparse
import sys
import time

try:
    import hid
except ImportError:
    sys.exit("缺少依赖，请先执行:  python -m pip install hidapi")

# ---------------------------------------------------------------- 协议常量

VID = 0x1532
PID = 0x05AD
REPORT_ID = 7
REPORT_LENGTH = 64          # 含 reportId 在内的总长度
DEVICE_TYPE = 0             # transactionId 高位偏移，Mako X 实测为 0

# [载荷长度, class, id]
# 修正记录（2026-12-04）：早期版本用 [3,7,133] 读取自动休眠开关，一直返回
# status=5，误判为"固件不支持 / 写入假成功"。重新反编译正式版模块
# (1453/mw/3487.05b665d387fbe8312d75.js) 后确认：
#   模块里 g=(new Uint8Array([3,7,133]), ..., new Uint8Array([1,7,136]))
#   是逗号表达式，实际取值是最后一项 [1,7,136]，前面的都是弃用值。
#   导出表 bm:()=>g 对应 Get Auto Sleep Mode，Di:()=>h 对应 Set Auto Sleep Mode。
# 实测 id=136 读写完全正常，写 enabled=1/0 后回读一致。
CMD_GET_AUTO_SLEEP = [1, 7, 136]
CMD_SET_AUTO_SLEEP = [2, 7, 8]
CMD_GET_TIME_TO_SLEEP = [0, 7, 131]
CMD_SET_TIME_TO_SLEEP = [2, 7, 3]

# 实测：Mako X 不支持 id=154 相关的 Low Power Mode 写入，
# id=154 是"Get Low Power Mode State"，读回恒为 [1,...] 与省电开关无关。
CMD_GET_LOW_POWER = [0, 7, 154]

PROFILE_ID = 0              # 设备只有单个 profile，实测回读 profileId 恒为 0

# 响应状态码
STATUS_SUCCESS = 2
STATUS_ERROR = 0
STATUS_TIMEOUT = 1
STATUS_REJECTED = 3         # 参数越界 / 设备拒绝
STATUS_UNSUPPORTED = 5      # 设备不支持该指令

# ---------------------------------------------------------------- 底层通信

class MakoX:
    def __init__(self, verbose=False):
        self.verbose = verbose
        self.dev = None
        self.transaction_id = 0

    def open(self):
        """打开 Mako X 的 HID 接口。

        实测要点：设备有两个 HID 接口——
          Col01 (usage_page 0x000C)  : 可读写，Razer 协议实际走这个
          Col02 (usage_page 0xFF00)  : 只能 open，读写均返回 -1
        因此这里选用 Col01。
        """
        devs = hid.enumerate(VID, PID)
        if not devs:
            raise RuntimeError(
                "未找到 Mako X。\n"
                "请确认音箱已通过 USB 连接到电脑。"
            )
        # 优先 usage_page 0x000C（实测可通信），其次 0xFF00。
        # Col02 能 open 但读写全返回 -1，若只剩它就不该继续，
        # 否则用户只会看到一堆无意义的 status=None。
        devs.sort(key=lambda d: 0 if d.get("usage_page") == 0x000C else 1)
        chosen = devs[0]
        if chosen.get("usage_page") != 0x000C:
            raise RuntimeError(
                "Mako X 的通信接口（usage_page 0x000C）不可用，只找到了 0xFF00。\n"
                "请拔插 USB 线后重试；若仍失败，可能是固件或驱动异常。"
            )
        self.dev = hid.device()
        self.dev.open_path(chosen["path"])
        self.usage_page = chosen.get("usage_page")
        if self.verbose:
            print(f"[open] usage_page={hex(self.usage_page or 0)} "
                  f"{chosen['path'].decode(errors='replace')}")
        return self

    def close(self):
        if self.dev:
            self.dev.close()
            self.dev = None

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()

    # -- 报文构造 --------------------------------------------------------

    def _next_transaction_id(self):
        """transactionId = (deviceType << 5) | 自增序号，序号 1..31 循环。"""
        if self.transaction_id >= 31:
            self.transaction_id = 0
        self.transaction_id += 1
        return self.transaction_id | (DEVICE_TYPE << 5)

    @staticmethod
    def _checksum(buf):
        """buf[2..62] 全部异或（报文体 63 字节，越界部分自然跳过）。"""
        acc = 0
        for i in range(2, 88):
            if i < len(buf):
                acc ^= buf[i]
        return acc

    def build_packet(self, cmd, payload):
        """按 _createDataSend 的布局构造 64 字节报文（含 reportId）。"""
        body_len = REPORT_LENGTH - 1          # 63
        buf = bytearray(body_len)

        buf[0] = 0
        buf[1] = self._next_transaction_id()

        cmd_len = cmd[0]
        data_len = len(payload)

        # 命令载荷长度（仅 >255 时写入高字节）
        if cmd_len > 255:
            buf[2] = (cmd_len >> 8) & 0xFF
            buf[3] = cmd_len & 0xFF
        else:
            buf[2] = 0
            buf[3] = 0

        # 数据长度
        if data_len > 255:
            buf[4] = (data_len >> 8) & 0xFF
            buf[5] = data_len & 0xFF
        else:
            buf[4] = 0
            buf[5] = data_len

        buf[6] = cmd[1]                        # class
        buf[7] = cmd[2]                        # id

        for i, b in enumerate(payload):
            buf[8 + i] = b

        buf[body_len - 2] = self._checksum(buf)
        buf[body_len - 1] = 0

        return bytes([REPORT_ID]) + bytes(buf)

    # -- 收发 ------------------------------------------------------------

    def send(self, cmd, payload, retries=3):
        """发送指令并读取响应，返回解析后的 dict。

        实测：写入必须用 send_feature_report（返回 64 表示成功）；
        write() 返回 -1。读取用 get_feature_report(7, 64)。
        """
        last = None
        for attempt in range(retries):
            pkt = self.build_packet(cmd, payload)
            if self.verbose:
                print(f"[out] attempt={attempt + 1} {pkt.hex(' ')}")

            try:
                written = self.dev.send_feature_report(pkt)
            except (OSError, ValueError) as e:
                written = -1
                if self.verbose:
                    print(f"[out] send_feature_report 异常: {e}")

            if written != REPORT_LENGTH:
                # 写入失败：设备可能被 Synapse 独占
                last = {"status": None, "error": f"write failed ({written})",
                        "raw": None}
                if self.verbose:
                    print(f"[out] 写入失败，返回 {written}")
                time.sleep(0.15)
                continue

            time.sleep(0.12)

            # 读取响应：匹配事务号
            resp = None
            for _ in range(6):
                try:
                    r = self.dev.get_feature_report(REPORT_ID, REPORT_LENGTH)
                except (OSError, ValueError):
                    r = None
                if r and len(r) >= 9:
                    if r[2] == pkt[2]:        # 事务号在 r[2]（r[0]=reportId）
                        resp = list(r)
                        break
                time.sleep(0.05)

            if self.verbose and resp:
                print(f"[in ] {bytes(resp).hex(' ')}")

            if resp:
                last = self._parse(resp)
                if last["status"] == STATUS_SUCCESS:
                    return last
            else:
                last = {"status": None, "error": "no response", "raw": None}

            time.sleep(0.1)

        return last or {"status": None, "error": "no response", "raw": None}

    @staticmethod
    def _parse(resp):
        """解析响应报文。

        实测响应布局（get_feature_report 返回，r[0] 是 reportId）：
          r[0] = 7        reportId
          r[1] = status   2=成功 0=设备错误 1=超时
          r[2] = transactionId
          r[3..5]         保留
          r[6] = class
          r[7] = id
          r[8] = dataLen
          r[9..] = data
          r[62] = 校验和
        """
        if len(resp) < 10:
            return {"status": None, "error": "short response", "raw": resp}

        # 若首字节是 reportId，则状态位在 r[1]
        if resp[0] == REPORT_ID:
            status = resp[1]
            tid = resp[2]
            cls = resp[6]
            cid = resp[7]
            data_len = resp[8]
            data = list(resp[9:9 + data_len])
        else:
            status = resp[0]
            tid = resp[1]
            cls = resp[6]
            cid = resp[7]
            data_len = resp[5]
            data = list(resp[8:8 + data_len])

        # 设备对不支持的指令会回 status=5 且把 dataLen 填成指令 id 本身。
        # 注意：只有 status != SUCCESS 时才丢弃数据，否则会误删有效响应
        # （例如 id=136 的 dataLen 恰好也等于 136）。
        if status != STATUS_SUCCESS and data_len == cid and cid != 0:
            data_len = 0
            data = []

        return {
            "status": status,
            "transaction_id": tid,
            "class": cls,
            "id": cid,
            "data": data,
            "data_len": data_len,
            "resend": status == STATUS_TIMEOUT,
            "raw": list(resp),
        }

    # -- 高层操作 --------------------------------------------------------

    def get_auto_sleep(self, profile_id=PROFILE_ID):
        """读取省电开关状态（Get Auto Sleep Mode, id 136）。

        返回 data = [profileId, enabled]
        实测：Mako X 只有单个 profile，无论传 0 还是 1，回读 profileId 恒为 0。
        """
        r = self.send(CMD_GET_AUTO_SLEEP, [profile_id])
        if r["status"] == STATUS_SUCCESS and len(r["data"]) >= 2:
            return {"ok": True, "profile_id": r["data"][0],
                    "enabled": r["data"][1], "raw": r}
        return {"ok": False, "raw": r}

    def set_auto_sleep(self, enabled, profile_id=PROFILE_ID):
        """写入省电开关（Set Auto Sleep Mode, id 8）。

        载荷 = [profileId, enabled]。实测写入完全有效，回读一致。
        """
        r = self.send(CMD_SET_AUTO_SLEEP, [profile_id, 1 if enabled else 0])
        return {"ok": r["status"] == STATUS_SUCCESS, "raw": r}

    def get_time_to_sleep(self):
        r = self.send(CMD_GET_TIME_TO_SLEEP, [])
        if r["status"] == STATUS_SUCCESS and len(r["data"]) >= 2:
            secs = (r["data"][0] << 8) | r["data"][1]
            return {"ok": True, "seconds": secs, "raw": r}
        return {"ok": False, "raw": r}

    def set_time_to_sleep(self, seconds):
        payload = [(seconds >> 8) & 0xFF, seconds & 0xFF]
        r = self.send(CMD_SET_TIME_TO_SLEEP, payload)
        return {"ok": r["status"] == STATUS_SUCCESS, "raw": r}

# ---------------------------------------------------------------- 命令行

def fmt_minutes(seconds):
    return f"{seconds // 60} 分钟" if seconds >= 60 else f"{seconds} 秒"


def cmd_status(m, args):
    auto = m.get_auto_sleep()
    tts = m.get_time_to_sleep()

    print("当前省电状态")
    print("-" * 46)

    if auto["ok"]:
        state = "已开启" if auto["enabled"] == 1 else "已关闭"
        print(f"  自动休眠开关  : {state}")
    else:
        print(f"  自动休眠开关  : 读取失败  status={auto['raw'].get('status')}")

    if tts["ok"]:
        secs = tts["seconds"]
        print(f"  休眠等待时长  : {secs} 秒 = {fmt_minutes(secs)}")
        if secs >= 3600:
            print(f"                  约 {secs / 3600:.1f} 小时")
    else:
        print(f"  休眠等待时长  : 读取失败  {tts['raw'].get('error', '')}")

    if auto["ok"] and tts["ok"]:
        secs = tts["seconds"]
        if auto["enabled"] == 0:
            print("\n  => 自动休眠已关闭，不会休眠（时长字段不生效）")
        elif secs >= 65535:
            print("\n  => 开关开启且时长为上限，约 18.2 小时无信号才休眠")
        elif secs >= 3600:
            print(f"\n  => 约 {secs / 3600:.1f} 小时无信号后休眠")
        else:
            print(f"\n  => 无信号 {fmt_minutes(secs)}后会自动休眠")


def cmd_raw(m, args):
    print("诊断模式：打印原始响应")
    print("-" * 46)
    for name, cmd, payload in [
        ("Get Auto Sleep Mode", CMD_GET_AUTO_SLEEP, [PROFILE_ID]),
        ("Get Time To Sleep", CMD_GET_TIME_TO_SLEEP, []),
        ("Get Low Power Mode State", CMD_GET_LOW_POWER, []),
    ]:
        print(f"\n[{name}]  cmd={cmd} payload={payload}")
        r = m.send(cmd, payload)
        print(f"  status={r['status']} data_len={r.get('data_len')} "
              f"data={r.get('data')}")
        if r.get("raw"):
            print(f"  raw={bytes(r['raw']).hex(' ')}")


def cmd_off(m, args):
    """关闭省电 = 只关自动休眠开关，不改待机时长。

    实测（2026-12-04 修正）：Set Auto Sleep Mode (id 8) 写入完全有效，
    早期"假成功"的判断源于读取指令用错（应为 id=136 而非 id=133）。
    开关关闭后时长字段不再生效，因此保持原值不动，
    重新开启时时长仍在。
    """
    print("正在关闭自动休眠（待机时长保持不变）...")

    r = m.set_auto_sleep(False)
    if not r["ok"]:
        print(f"  开关写入失败：status={r['raw'].get('status')} "
              f"error={r['raw'].get('error')}")
        return

    time.sleep(0.3)
    auto = m.get_auto_sleep()
    tts = m.get_time_to_sleep()
    if auto["ok"] and auto["enabled"] == 0:
        print("  成功：自动休眠已关闭")
        if tts["ok"]:
            print(f"  待机时长保持 {tts['seconds']} 秒（重新开启后生效）")
    else:
        got = auto.get("enabled")
        print(f"  写入已发送但回读不一致：期望 0，实际 {got}")


def cmd_on(m, args):
    minutes = args.minutes
    if not (1 <= minutes <= 1092):
        print("时长范围 1-1092 分钟（65535 秒上限）")
        return

    seconds = min(minutes * 60, 65535)
    print(f"正在开启自动休眠，{minutes} 分钟无信号后休眠...")

    r1 = m.set_auto_sleep(True)
    if not r1["ok"]:
        print(f"  开关写入失败：status={r1['raw'].get('status')}")
        return

    r2 = m.set_time_to_sleep(seconds)
    if not r2["ok"]:
        print(f"  时长写入失败：status={r2['raw'].get('status')}")
        return

    time.sleep(0.3)
    auto = m.get_auto_sleep()
    tts = m.get_time_to_sleep()
    if auto["ok"] and tts["ok"] and auto["enabled"] == 1 \
            and tts["seconds"] == seconds:
        print(f"  成功：自动休眠已开启，{fmt_minutes(tts['seconds'])}后休眠")
    else:
        print(f"  写入已发送，回读：enabled={auto.get('enabled')} "
              f"seconds={tts.get('seconds')}")


def cmd_set(m, args):
    minutes = args.minutes
    if not (1 <= minutes <= 1092):
        print("时长范围 1-1092 分钟（65535 秒上限）")
        return

    seconds = min(minutes * 60, 65535)
    print(f"正在修改休眠时长为 {minutes} 分钟...")
    r = m.set_time_to_sleep(seconds)
    if not r["ok"]:
        print(f"  写入失败：status={r['raw'].get('status')}")
        return

    time.sleep(0.3)
    tts = m.get_time_to_sleep()
    if tts["ok"]:
        print(f"  成功：休眠时长 = {tts['seconds']} 秒 "
              f"= {fmt_minutes(tts['seconds'])}")
    else:
        print("  写入已发送，回读失败")


def main():
    p = argparse.ArgumentParser(
        description="Mako X 省电设置（绕过 Synapse 直接写 HID）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""示例:
  python mako_power.py status              读取当前状态
  python mako_power.py off                 关闭省电，永不休眠
  python mako_power.py on --minutes 30     开启省电，30 分钟后休眠
  python mako_power.py set --minutes 60    只把时长改成 60 分钟
  python mako_power.py raw                 诊断，打印原始响应
""",
    )
    p.add_argument("-v", "--verbose", action="store_true", help="打印收发报文")
    sub = p.add_subparsers(dest="command")

    sub.add_parser("status", help="读取当前省电状态")
    sub.add_parser("raw", help="诊断模式，打印原始响应")

    p_off = sub.add_parser("off", help="关闭省电（永不休眠）")
    p_off.set_defaults(func=cmd_off)

    p_on = sub.add_parser("on", help="开启省电并设置时长")
    p_on.add_argument("--minutes", type=int, default=15, help="休眠分钟数，默认 15")
    p_on.set_defaults(func=cmd_on)

    p_set = sub.add_parser("set", help="只修改休眠时长")
    p_set.add_argument("--minutes", type=int, required=True, help="休眠分钟数")
    p_set.set_defaults(func=cmd_set)

    args = p.parse_args()

    if not args.command:
        p.print_help()
        return

    try:
        with MakoX(verbose=args.verbose) as m:
            if args.command == "status":
                cmd_status(m, args)
            elif args.command == "raw":
                cmd_raw(m, args)
            else:
                args.func(m, args)
    except RuntimeError as e:
        print(f"错误：{e}")
        sys.exit(1)
    except OSError as e:
        print(f"设备访问失败：{e}")
        print("\n可能原因：Synapse 正在占用该设备。")
        print("请先完全退出 Synapse（右下角托盘图标 -> 退出），再重试。")
        sys.exit(1)


if __name__ == "__main__":
    main()
