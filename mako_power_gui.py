#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Mako X 节能设置（图形界面）
===========================

Razer Mako X（灰鲭鲨 X）节能待机时间切换工具。

绕过 Razer Synapse，直接通过 HID 协议写入设备固件，设置持久化。

档位：
  15 / 30 / 45 / 60 分钟 —— 与官方 Synapse 一致，写入时同时开启节能开关
  关闭节能              —— 真正关闭固件的自动休眠开关

界面语言：自动识别系统语言（中/英），也可手动切换。
协议层复用 mako_power.py 中的 MakoX 类。
"""

import os
import sys
import subprocess
import time
import locale

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import Qt, QThread, Signal, QObject, QLocale
from PySide6.QtGui import QPixmap, QIcon
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QButtonGroup, QMessageBox, QFrame, QSizePolicy,
)

from mako_power import MakoX

# ---------------------------------------------------------------- 资源路径

def _res(name):
    """定位资源文件，兼容 PyInstaller 打包后的 _MEIPASS 目录。"""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    for p in (os.path.join(base, "assets", name), os.path.join(base, name)):
        if os.path.exists(p):
            return p
    return None


# ---------------------------------------------------------------- 档位定义

# 关闭档的占位键。它不会作为时长写入设备——点这个档位只关节能开关，
# 待机时长保持原值。用 65535 只是借一个不会被真实时长用到的值，
# 作为 buttons 字典的 key 和"关闭档"判定标识。
DISABLED_KEY = 65535

# (秒数, 是否开启节能开关)
OPTIONS = [
    (15 * 60, True),
    (30 * 60, True),
    (45 * 60, True),
    (60 * 60, True),
    (DISABLED_KEY, False),
]

# ---------------------------------------------------------------- 双语字典

T = {
    "zh": {
        "title": "Mako X 节能设置",
        "subtitle": "直接写入设备固件，设置持久化，重启不丢。",
        "synapse_running": "Razer Synapse 正在运行",
        "synapse_ok": "Synapse 已退出",
        "btn_kill": "退出 Synapse 并连接",
        "current": "当前状态",
        "switch_on": "节能开关：已开启",
        "switch_off": "节能开关：已关闭",
        "duration": "待机时长：{v}",
        "reading": "读取中…",
        "need_synapse": "需先退出 Synapse",
        "read_fail": "读取失败",
        "choose": "选择待机时长",
        "opt_15": "15 分钟",
        "opt_30": "30 分钟",
        "opt_45": "45 分钟",
        "opt_60": "60 分钟",
        "opt_off": "关闭节能",
        "note": "",
        "writing": "正在写入 {label} …",
        "written_ok": "已写入并回读确认：{label}",
        "written_on": "节能已开启：{label}",
        "written_off": "节能已关闭",
        "mismatch": "回读不一致：期望 {exp}，实际 {got}",
        "write_fail": "写入失败：status={st}",
        "channel_busy": "设备通道被占用，可能被 Synapse 抢占了。",
        "kill_offer": "是否退出 Synapse 后再试？",
        "kill_confirm": "退出 Synapse",
        "kill_cancel": "取消",
        "dlg_kill_title": "退出 Synapse",
        "dlg_kill_text": "将结束所有 RazerAppEngine 进程。\n\n"
                         "期间键鼠灯效、配置文件切换会暂时失效，\n"
                         "Mako X 的设备设置不受影响。\n\n确定继续吗？",
        "dlg_kill_fail": "退出失败",
        "dlg_op_fail": "操作失败",
        "action_read": "读取状态",
        "action_write": "设置节能",
        "fail_msg": "{action}失败：\n\n{err}",
        "lang_btn": "EN",
        "lang_tip": "切换语言 / Switch language",
        "dur_min": "{m} 分钟",
        "dur_hour": "约 {h} 小时",
        "dur_sec": "{s} 秒",
    },
    "en": {
        "title": "Mako X Power Saving",
        "subtitle": "Writes directly to device firmware. Settings persist.",
        "synapse_running": "Razer Synapse is running",
        "synapse_ok": "Synapse closed",
        "btn_kill": "Quit",
        "current": "Current state",
        "switch_on": "Power saving: ON",
        "switch_off": "Power saving: OFF",
        "duration": "Standby time: {v}",
        "reading": "Reading…",
        "need_synapse": "Quit Synapse first",
        "read_fail": "Read failed",
        "choose": "Select standby time",
        "opt_15": "15 min",
        "opt_30": "30 min",
        "opt_45": "45 min",
        "opt_60": "60 min",
        "opt_off": "OFF",
        "note": "",
        "writing": "Writing {label} …",
        "written_ok": "Written and verified: {label}",
        "written_on": "Power saving ON: {label}",
        "written_off": "Power saving OFF",
        "mismatch": "Read-back mismatch: expected {exp}, got {got}",
        "write_fail": "Write failed: status={st}",
        "channel_busy": "Device channel busy, Synapse may be holding it.",
        "kill_offer": "Quit Synapse and try again?",
        "kill_confirm": "Quit Synapse",
        "kill_cancel": "Cancel",
        "dlg_kill_title": "Quit Synapse",
        "dlg_kill_text": "All RazerAppEngine processes will be terminated.\n\n"
                         "Keyboard/mouse lighting and profile switching "
                         "will be temporarily unavailable.\n"
                         "Mako X device settings are not affected.\n\nContinue?",
        "dlg_kill_fail": "Quit failed",
        "dlg_op_fail": "Operation failed",
        "action_read": "Read state",
        "action_write": "Set power saving",
        "fail_msg": "{action} failed:\n\n{err}",
        "lang_btn": "中文",
        "lang_tip": "Switch language / 切换语言",
        "dur_min": "{m} min",
        "dur_hour": "about {h} h",
        "dur_sec": "{s} s",
    },
}

OPTION_LABEL_KEYS = ["opt_15", "opt_30", "opt_45", "opt_60", "opt_off"]


def detect_lang():
    """识别系统语言：中文系统返回 zh，其余返回 en。

    注意：QDesktopServices/QLocale.system() 在部分环境会返回 en_US
    （受 Qt 翻译文件或环境变量影响），与实际系统区域不一致。
    因此优先读 Windows 的系统 ANSI 代码页（936/950 = 中文），
    这一步最可靠，再退回 locale 与 QLocale。
    """
    # 1) Windows 系统代码页：936=简体中文，950=繁体中文，54936=GB18030
    try:
        import ctypes
        cp = ctypes.windll.kernel32.GetACP()
        if cp in (936, 950, 54936):
            return "zh"
        if cp:
            return "en"
    except Exception:
        pass

    # 2) 区域设置名称，例如 'Chinese (Simplified)_China'
    try:
        code = locale.getlocale()[0] or ""
        low = code.lower()
        if "chinese" in low or low.startswith("zh"):
            return "zh"
    except Exception:
        pass

    # 3) Qt 语言
    try:
        if QLocale.system().name().lower().startswith("zh"):
            return "zh"
    except Exception:
        pass
    return "en"


# ---------------------------------------------------------------- 样式

STYLE = """
QMainWindow, QWidget {
    background-color: #111317;
    color: #e4e6eb;
    font-family: "Segoe UI", "Microsoft YaHei UI", sans-serif;
    font-size: 13px;
}
QLabel { background: transparent; }
QWidget#infobox { background: transparent; }
QLabel#brand  { color: #44d62c; font-size: 20px; font-weight: bold; }
QLabel#hint   { color: #8b919c; font-size: 12px; }
QLabel#value  { color: #44d62c; font-weight: bold; font-size: 14px; }
QLabel#sub    { color: #c9cdd4; font-size: 13px; }
QLabel#warn   { color: #ffb020; font-size: 12px; }
QLabel#ok     { color: #44d62c; font-size: 12px; }
QLabel#seclabel { color: #8b919c; font-size: 12px; font-weight: bold; }

QFrame#statusbar {
    background-color: #1a1d23;
    border: 1px solid #2a2e36;
    border-radius: 6px;
}
QFrame#card {
    background-color: #1a1d23;
    border: 1px solid #2a2e36;
    border-radius: 8px;
}
QFrame#hero {
    background-color: #16191e;
    border: 1px solid #262a32;
    border-radius: 8px;
}

QPushButton {
    background-color: #262a32;
    border: 1px solid #363b45;
    border-radius: 6px;
    padding: 7px 14px;
    color: #e4e6eb;
    font-size: 13px;
}
QPushButton:hover { background-color: #30353f; border-color: #4a505c; }
QPushButton:pressed { background-color: #1f232a; }
QPushButton:disabled {
    background-color: #191c21; color: #5c626e; border-color: #242830;
}

QPushButton#danger {
    background-color: #3a2323; border-color: #5c3232; color: #ff8a8a;
}
QPushButton#danger:hover { background-color: #4a2b2b; }
QPushButton#danger:disabled {
    background-color: #191c21; border-color: #242830; color: #5c626e;
}

QPushButton#lang {
    background-color: #1a1d23;
    border: 1px solid #2f343d;
    border-radius: 5px;
    padding: 4px 10px;
    color: #9aa0aa;
    font-size: 12px;
}
QPushButton#lang:hover { color: #44d62c; border-color: #44d62c; }

QPushButton#opt, QPushButton#optmax {
    background-color: #1c1f26;
    border: 1px solid #2f343d;
    border-radius: 7px;
    padding: 12px 4px;
    font-size: 13px;
    color: #c9cdd4;
}
QPushButton#opt:hover {
    background-color: #252932; border-color: #44d62c; color: #ffffff;
}
QPushButton#opt:checked {
    background-color: #44d62c; border: 1px solid #44d62c;
    color: #0b0d10; font-weight: bold;
}
QPushButton#optmax:hover {
    background-color: #252932; border-color: #ffb020; color: #ffffff;
}
QPushButton#optmax:checked {
    background-color: #ffb020; border: 1px solid #ffb020;
    color: #0b0d10; font-weight: bold;
}
QPushButton#opt:disabled, QPushButton#optmax:disabled {
    background-color: #17191e; border-color: #22262d; color: #5c626e;
}
/* 禁用态下仍要能看出当前档位，否则雷云运行时界面像"没选中任何项" */
QPushButton#opt:disabled:checked {
    background-color: #2f5c24; border-color: #44d62c; color: #b8f0a8;
}
QPushButton#optmax:disabled:checked {
    background-color: #5c4520; border-color: #ffb020; color: #ffd98a;
}
"""


# ---------------------------------------------------------------- 工作线程

class Worker(QObject):
    finished = Signal(str, object)
    failed = Signal(str, str)

    def __init__(self, action, fn):
        super().__init__()
        self.action = action
        self.fn = fn

    def run(self):
        try:
            self.finished.emit(self.action, self.fn())
        except Exception as e:
            self.failed.emit(self.action, str(e))


# ---------------------------------------------------------------- 设备操作

# CREATE_NO_WINDOW：窗口模式的 exe 调控制台程序（tasklist/taskkill）时，
# 不加这个标志会短暂弹出黑色 cmd 窗口。0x08000000 是 Win32 常量。
_CREATE_NO_WINDOW = 0x08000000


def _run_hidden(cmd, timeout=10):
    """在后台静默执行命令，不弹控制台窗口。

    subprocess 的通用参数：
      - CREATE_NO_WINDOW  禁止为子进程创建控制台
      - STARTF_USESHOWWINDOW + SW_HIDE  双保险，确保窗口不可见
    """
    si = None
    if hasattr(subprocess, "STARTUPINFO"):
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0        # SW_HIDE
    return subprocess.run(
        cmd,
        capture_output=True,
        timeout=timeout,
        creationflags=_CREATE_NO_WINDOW,
        startupinfo=si,
    )


def synapse_running():
    """检测 RazerAppEngine 进程是否在运行。"""
    try:
        out = _run_hidden(
            ["tasklist", "/FI", "IMAGENAME eq RazerAppEngine.exe"], timeout=10)
        # tasklist 在中文系统输出 GBK，做字节匹配避免编码问题
        return b"RazerAppEngine.exe" in out.stdout
    except Exception:
        return False


def kill_synapse():
    """结束所有 RazerAppEngine 进程。"""
    try:
        _run_hidden(
            ["taskkill", "/F", "/IM", "RazerAppEngine.exe"], timeout=20)
    except Exception as e:
        return str(e)
    for _ in range(30):
        if not synapse_running():
            return None
        time.sleep(0.3)
    return "Synapse processes did not exit"


def read_state():
    with MakoX() as m:
        auto = m.get_auto_sleep()
        tts = m.get_time_to_sleep()
    return {"auto": auto, "tts": tts}


def write_state(seconds, enable):
    """写入节能设置。

    15/30/45/60 档：开开关 + 写对应时长，Synapse 读回 enabled=1 可正常同步。
    关闭档：只关开关，待机时长保持不变——开关关闭后时长字段不生效，
    保留原值，重新切回任一档位时时长仍是用户选的。
    """
    with MakoX() as m:
        if enable:
            r_sw = m.set_auto_sleep(True)
            time.sleep(0.15)
            r_tt = m.set_time_to_sleep(seconds)
        else:
            r_sw = m.set_auto_sleep(False)
            r_tt = {"ok": True, "raw": {}}
        time.sleep(0.3)
        back_auto = m.get_auto_sleep()
        back_tts = m.get_time_to_sleep()

    return {
        "ok": r_sw["ok"] and r_tt["ok"],
        "sw_status": r_sw["raw"].get("status"),
        "tt_status": r_tt["raw"].get("status"),
        "enabled": back_auto.get("enabled"),
        "seconds": back_tts.get("seconds"),
    }


# ---------------------------------------------------------------- 主窗口

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.lang = detect_lang()
        self._threads = []
        self._state = None          # {"enabled":.., "seconds":..}
        self._synapse_on = False    # 最近一次探测到的雷云状态
        self._msg = None            # (key, kwargs)，渲染时翻译

        icon_path = _res("app.ico")
        if icon_path:
            self.setWindowIcon(QIcon(icon_path))

        self._build()
        self._apply_lang()
        self._set_enabled(False)
        self._fit_window()
        self.refresh()

    def _fit_window(self):
        """按内容实际尺寸决定窗口大小，宽度取中英文两者的较大值。

        只改 self.lang 变量测 hint 是无效的——标签文本没真正换语言，
        量出来仍是当前语言。必须实际调用 _apply_lang() 让文本切换后再测。
        """
        keep = self.lang

        self.lang = "en"
        self._apply_lang()
        self.centralWidget().adjustSize()
        hint_en = self.centralWidget().minimumSizeHint()

        self.lang = "zh"
        self._apply_lang()
        self.centralWidget().adjustSize()
        hint_zh = self.centralWidget().minimumSizeHint()

        # 恢复到原语言
        self.lang = keep
        self._apply_lang()

        # 宽度取两种语言的最大需求，保证切语言不会截断
        w = max(hint_en.width(), hint_zh.width()) + 24
        h = max(hint_en.height(), hint_zh.height()) + 16
        self.setMinimumSize(w - 16, h - 12)
        self.resize(w, h)

    # -- 构建界面 --------------------------------------------------------

    def _build(self):
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # 顶部：logo + 标题 + 语言按钮
        top = QHBoxLayout()
        top.setSpacing(12)
        self.lbl_logo = QLabel()
        lp = _res("logo.png")
        if lp:
            self.lbl_logo.setPixmap(
                QPixmap(lp).scaled(30, 30, Qt.KeepAspectRatio,
                                   Qt.SmoothTransformation))
        self.lbl_logo.setFixedSize(30, 30)
        top.addWidget(self.lbl_logo)

        tbox = QVBoxLayout()
        tbox.setSpacing(0)
        self.lbl_title = QLabel()
        self.lbl_title.setObjectName("brand")
        tbox.addWidget(self.lbl_title)
        self.lbl_subtitle = QLabel()
        self.lbl_subtitle.setObjectName("hint")
        tbox.addWidget(self.lbl_subtitle)
        top.addLayout(tbox)
        top.addStretch(1)

        self.btn_lang = QPushButton()
        self.btn_lang.setObjectName("lang")
        self.btn_lang.setCursor(Qt.PointingHandCursor)
        self.btn_lang.clicked.connect(self.toggle_lang)
        top.addWidget(self.btn_lang)
        layout.addLayout(top)

        # Synapse 状态栏
        frame = QFrame()
        frame.setObjectName("statusbar")
        h = QHBoxLayout(frame)
        h.setContentsMargins(10, 6, 10, 6)
        self.lbl_synapse = QLabel()
        h.addWidget(self.lbl_synapse)
        h.addStretch(1)
        self.btn_kill = QPushButton()
        self.btn_kill.setObjectName("danger")
        self.btn_kill.setCursor(Qt.PointingHandCursor)
        self.btn_kill.clicked.connect(self.on_kill_synapse)
        h.addWidget(self.btn_kill)
        layout.addWidget(frame)

        # 主视觉：产品图 + 当前状态
        hero = QFrame()
        hero.setObjectName("hero")
        hv = QHBoxLayout(hero)
        hv.setContentsMargins(12, 10, 12, 10)
        hv.setSpacing(12)
        # 让子项在卡片内垂直居中，而不是默认的拉伸填满
        hv.setAlignment(Qt.AlignVCenter)

        self.lbl_product = QLabel()
        pp = _res("product.png")
        if pp:
            self.lbl_product.setPixmap(
                QPixmap(pp).scaled(150, 75, Qt.KeepAspectRatio,
                                   Qt.SmoothTransformation))
        self.lbl_product.setFixedSize(150, 75)
        self.lbl_product.setAlignment(Qt.AlignCenter)
        hv.addWidget(self.lbl_product)

        # 产品图与文字之间留弹性空隙，把文字推到卡片右侧，
        # 避免文字贴着图片、右侧却空一大片
        hv.addStretch(1)

        # 用容器 widget 包住文字块，上下各加 stretch 强制垂直居中
        info_box = QWidget()
        info_box.setObjectName("infobox")
        info = QVBoxLayout(info_box)
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(6)
        info.addStretch(1)
        self.lbl_cur_head = QLabel()
        self.lbl_cur_head.setObjectName("seclabel")
        info.addWidget(self.lbl_cur_head)
        self.lbl_switch = QLabel()
        self.lbl_switch.setObjectName("value")
        info.addWidget(self.lbl_switch)
        self.lbl_duration = QLabel()
        self.lbl_duration.setObjectName("sub")
        info.addWidget(self.lbl_duration)
        self.lbl_msg = QLabel("")
        self.lbl_msg.setObjectName("hint")
        self.lbl_msg.setWordWrap(False)
        info.addWidget(self.lbl_msg)
        info.addStretch(1)
        # 内部保持左对齐（多行文字左边缘整齐），整体靠 stretch 推到右侧
        # 给文字区一个最小宽度，否则英文（比中文长）会被卡片右边缘切掉
        info_box.setMinimumWidth(150)
        hv.addWidget(info_box)
        # 卡片高度锁定，避免关闭态少了"待机时长"一行后高度跳动
        hero.setMinimumHeight(110)
        layout.addWidget(hero)

        # 档位按钮
        self.lbl_choose = QLabel()
        self.lbl_choose.setObjectName("seclabel")
        layout.addWidget(self.lbl_choose)

        grid = QHBoxLayout()
        grid.setSpacing(8)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons = {}
        for (secs, enable), key in zip(OPTIONS, OPTION_LABEL_KEYS):
            b = QPushButton()
            b.setObjectName("opt" if enable else "optmax")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.clicked.connect(lambda _c, s=secs, e=enable: self.on_select(s, e))
            self.group.addButton(b)
            self.buttons[secs] = b
            grid.addWidget(b)
        layout.addLayout(grid)
        # 不再 addStretch：窗口按内容自适应，stretch 只会制造底部空白

    # -- 语言 ------------------------------------------------------------

    def tr(self, key, **kw):
        text = T[self.lang].get(key, key)
        return text.format(**kw) if kw else text

    def _set_btn_text(self, btn, text):
        """设置按钮文字，禁用 & 助记符解析。

        Qt 会把 "&" 后的字符当作快捷键标记吃掉（"Quit Synapse & Connect"
        会显示成 "Quit Synapse _Connect"）。这里统一转义成 &&。
        """
        btn.setText(text.replace("&", "&&"))

    def toggle_lang(self):
        self.lang = "en" if self.lang == "zh" else "zh"
        self._apply_lang()

    def _apply_lang(self):
        """切换界面语言。只改文本，不做任何设备/进程探测，保证即时响应。"""
        self.setWindowTitle(self.tr("title"))
        self.lbl_title.setText(self.tr("title"))
        self.lbl_subtitle.setText(self.tr("subtitle"))
        self._set_btn_text(self.btn_lang, self.tr("lang_btn"))
        self.btn_lang.setToolTip(self.tr("lang_tip"))
        self._set_btn_text(self.btn_kill, self.tr("btn_kill"))
        self.lbl_cur_head.setText(self.tr("current"))
        self.lbl_choose.setText(self.tr("choose"))
        for (secs, _e), key in zip(OPTIONS, OPTION_LABEL_KEYS):
            self._set_btn_text(self.buttons[secs], self.tr(key))

        # 状态栏文本跟随语言，但不重新探测进程（避免 tasklist 阻塞 UI）
        self._refresh_synapse_text(self._synapse_on)

        # 当前状态与消息都用新语言重绘
        if self._state is not None:
            self._render_state()
        else:
            self.lbl_switch.setText(self.tr("reading"))
            self.lbl_duration.setText("")
        # 消息区按状态码重新渲染，避免残留旧语言
        self._render_msg()

    # -- 状态控制 --------------------------------------------------------

    def _set_enabled(self, ok):
        for b in self.buttons.values():
            b.setEnabled(ok)

    def _begin_busy(self):
        """进入忙碌态：禁用按钮即可，不碰光标。

        历史上这里用过 setOverrideCursor / setCursor 两种方式，都有问题：
          - setOverrideCursor 是栈式的，add/restore 一旦不配对，整个系统
            光标会永久转圈（需要重启资源管理器才能恢复）。
          - setCursor(unsetCursor) 只是改属性，Qt 要等下一次 WM_SETCURSOR
            （鼠标移动）才真正重绘。用户点完按钮手不动，画面就一直是转圈，
            只有把鼠标移开或移到别的控件上才恢复正常。
        设备读写本身只有几十毫秒，按钮变灰已经足够表达"处理中"，
        因此干脆完全不碰光标，从根上消除这个现象。
        """
        self._busy = getattr(self, "_busy", 0) + 1
        if self._busy == 1:
            for b in self.buttons.values():
                b.setEnabled(False)

    def _end_busy(self):
        """退出忙碌态，计数归零才恢复。

        是否真正启用按钮还取决于雷云状态：雷云在运行时按钮应保持禁用。
        """
        self._busy = max(0, getattr(self, "_busy", 0) - 1)
        if self._busy == 0:
            ok = not getattr(self, "_synapse_on", False)
            for b in self.buttons.values():
                b.setEnabled(ok)
            # 清理历史遗留：若有不成对的全局 override 光标，这里补平，
            # 避免影响其他程序。
            while QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()

    def _run(self, action, fn, on_done):
        self._begin_busy()
        thread = QThread(self)
        worker = Worker(action, fn)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(
            lambda a, r: self._finish(thread, worker, a, r, on_done))
        worker.failed.connect(lambda a, e: self._fail(thread, worker, a, e))
        thread.start()
        self._threads.append((thread, worker))

    def _cleanup(self, thread, worker):
        thread.quit()
        thread.wait(3000)
        if (thread, worker) in self._threads:
            self._threads.remove((thread, worker))

    def _finish(self, thread, worker, action, result, on_done):
        self._cleanup(thread, worker)
        self._end_busy()
        on_done(result)

    def _fail(self, thread, worker, action, err):
        self._cleanup(thread, worker)
        self._end_busy()
        QMessageBox.critical(
            self, self.tr("dlg_op_fail"),
            self.tr("fail_msg", action=action, err=err))
        self.refresh()

    def _update_synapse_bar(self):
        """探测 Synapse 是否在运行，然后渲染状态栏。

        2026-12-05：恢复「先退出 Synapse 再修改」的逻辑——
        实测 Synapse 运行时会缓存设备状态，工具写入后它的界面不会立即刷新，
        反而造成"改了没生效"的错觉。因此明确要求先退出，改完再打开。

        注意：本方法会跑 tasklist 子进程，不要在语言切换路径里调用。
        """
        self._synapse_on = synapse_running()
        self._refresh_synapse_text(self._synapse_on)
        return self._synapse_on

    def _refresh_synapse_text(self, running):
        """仅按已有的 running 状态刷新文案，不探测进程。"""
        if running:
            self.lbl_synapse.setText(self.tr("synapse_running"))
            self.lbl_synapse.setObjectName("warn")
            self.btn_kill.setEnabled(True)
        else:
            self.lbl_synapse.setText(self.tr("synapse_ok"))
            self.lbl_synapse.setObjectName("ok")
            self.btn_kill.setEnabled(False)
        self.lbl_synapse.style().unpolish(self.lbl_synapse)
        self.lbl_synapse.style().polish(self.lbl_synapse)

    # -- 渲染 ------------------------------------------------------------

    def _fmt_duration(self, secs):
        if secs % 60 == 0:
            return self.tr("dur_min", m=secs // 60)
        return self.tr("dur_sec", s=secs)

    def _render_state(self):
        st = self._state
        if st is None:
            return
        enabled = st.get("enabled")
        secs = st.get("seconds")

        self.lbl_switch.setText(
            self.tr("switch_on") if enabled == 1 else self.tr("switch_off"))
        self.lbl_switch.setObjectName("value" if enabled == 1 else "warn")
        self.lbl_switch.style().unpolish(self.lbl_switch)
        self.lbl_switch.style().polish(self.lbl_switch)

        # 关闭节能时不显示待机时长——时长字段此时不生效，
        # 显示出来反而让人误以为还在按那个时长休眠。
        if enabled == 1 and secs is not None:
            self.lbl_duration.setText(
                self.tr("duration", v=self._fmt_duration(secs)))
        else:
            self.lbl_duration.setText("")

        # 档位高亮：只看开关状态；关闭档 = 开关为 0，
        # 时长档 = 开关为 1 且时长匹配（不强制要求时长是档位值）
        for s, b in self.buttons.items():
            if s == DISABLED_KEY:
                b.setChecked(enabled == 0)
            else:
                b.setChecked(enabled == 1 and s == secs)

    def _set_msg(self, key=None, **kw):
        """记录消息状态码，渲染时再翻译，保证切换语言不留旧文本。"""
        self._msg = (key, kw) if key else None
        self._render_msg()

    def _render_msg(self):
        if not self._msg:
            self.lbl_msg.setText("")
            return
        key, kw = self._msg
        # label_key 是词条 key，渲染时才翻译，切语言自动跟随
        label = self.tr(kw["label_key"]) if kw.get("label_key") else ""
        if key == "mismatch":
            self.lbl_msg.setText(self.tr(
                "mismatch",
                exp=kw.get("exp", ""), got=kw.get("got", "")))
        elif key == "written_on":
            self.lbl_msg.setText(self.tr("written_on", label=label))
        elif key == "writing":
            self.lbl_msg.setText(self.tr("writing", label=label))
        else:
            self.lbl_msg.setText(self.tr(key))

    # -- 动作 ------------------------------------------------------------

    def refresh(self):
        """探测 Synapse 状态并读取设备，全部在后台线程完成。

        原先 _update_synapse_bar() 里的 tasklist 子进程跑在主线程，
        会让界面卡住、光标转圈，现在和 read_state 合并成一个后台任务。
        """
        self._begin_busy()
        thread = QThread(self)
        worker = Worker(self.tr("action_read"), self._probe_and_read)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(
            lambda a, r: self._finish(thread, worker, a, r, self._on_refresh))
        worker.failed.connect(lambda a, e: self._fail(thread, worker, a, e))
        thread.start()
        self._threads.append((thread, worker))

    @staticmethod
    def _probe_and_read():
        """后台任务：先探测雷云进程，未被占用才读设备。"""
        running = synapse_running()
        if running:
            return {"synapse": True, "state": None}
        return {"synapse": False, "state": read_state()}

    def _on_refresh(self, r):
        self._synapse_on = r["synapse"]
        self._refresh_synapse_text(self._synapse_on)

        if r["synapse"]:
            # 雷云在运行：提示先退出，不读设备（它会缓存旧状态）
            self._state = None
            self._msg = None
            self.lbl_switch.setText(self.tr("need_synapse"))
            self.lbl_switch.setObjectName("warn")
            self.lbl_switch.style().unpolish(self.lbl_switch)
            self.lbl_switch.style().polish(self.lbl_switch)
            self.lbl_duration.setText("")
            self.lbl_msg.setText("")
            for b in self.buttons.values():
                b.setChecked(False)
                b.setEnabled(False)
            return

        # 雷云已退出：按钮恢复可用
        for b in self.buttons.values():
            b.setEnabled(True)
        self._on_read(r["state"])

    def _on_read(self, r):
        auto, tts = r["auto"], r["tts"]
        if auto["ok"] and tts["ok"]:
            self._state = {"enabled": auto["enabled"], "seconds": tts["seconds"]}
            self._render_state()
            self._set_msg()
        else:
            self._state = None
            self.lbl_switch.setText(self.tr("read_fail"))
            self.lbl_duration.setText("")

    def _label_key_for(self, secs):
        """返回档位的词条 key，不返回已翻译的文本。

        必须存 key 而不是字符串：切语言时若缓存的是旧语言文本，
        重新渲染会把旧语言塞回新语言界面里（表现为"切换后还是中文"）。
        """
        return OPTION_LABEL_KEYS[[s for s, _ in OPTIONS].index(secs)]

    def on_select(self, secs, enable):
        self._set_msg("writing", label_key=self._label_key_for(secs))
        self._run(self.tr("action_write"),
                  lambda: write_state(secs, enable),
                  lambda r: self._on_written(r, secs, enable))

    def _on_written(self, r, secs, enable):
        got_en = r.get("enabled")
        got_s = r.get("seconds")

        if not r["ok"]:
            if not self._device_present():
                self.lbl_msg.setText(self.tr("read_fail"))
                self._msg = None
                return
            self._prompt_quit_synapse(
                self.tr("channel_busy") + "\n" + self.tr("kill_offer"))
            return

        self._state = {"enabled": got_en, "seconds": got_s}
        self._render_state()

        if enable:
            ok = got_en == 1 and got_s == secs
        else:
            # 关闭档只校验开关；时长保持原值
            ok = got_en == 0

        if ok:
            # 状态卡已经显示"节能开关：已关闭"，这里不再重复；
            # 时长档也不重复（卡片里有待机时长），只在出错时才占用这行。
            self._set_msg()
        else:
            self._set_msg(
                "mismatch",
                exp=f"enabled={1 if enable else 0}/{secs if enable else 'keep'}",
                got=f"enabled={got_en}/{got_s}")

    def _device_present(self):
        """设备 HID 接口是否存在。"""
        try:
            import hid
            return bool(hid.enumerate(0x1532, 0x05AD))
        except Exception:
            return False

    def _prompt_quit_synapse(self, text):
        """写入失败时询问是否退出 Synapse，成功后自动重试一次。"""
        ans = QMessageBox.question(
            self, self.tr("dlg_kill_title"), text,
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
        )
        if ans != QMessageBox.Yes:
            return
        self._quit_synapse_then_refresh()

    def on_kill_synapse(self):
        ans = QMessageBox.question(
            self, self.tr("dlg_kill_title"), self.tr("dlg_kill_text"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
        )
        if ans != QMessageBox.Yes:
            return
        self._quit_synapse_then_refresh()

    def _quit_synapse_then_refresh(self):
        """退出 Synapse 放后台执行——kill_synapse 内部最多等 9 秒。"""
        self._begin_busy()
        thread = QThread(self)
        worker = Worker(self.tr("btn_kill"), kill_synapse)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(
            lambda a, r: self._after_kill(thread, worker, r))
        worker.failed.connect(
            lambda a, e: self._after_kill(thread, worker, e))
        thread.start()
        self._threads.append((thread, worker))

    def _after_kill(self, thread, worker, err):
        self._cleanup(thread, worker)
        self._end_busy()
        if err:
            QMessageBox.warning(self, self.tr("dlg_kill_fail"), str(err))
        self.refresh()

    def closeEvent(self, event):
        for thread, _w in list(self._threads):
            thread.quit()
            thread.wait(2000)
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
