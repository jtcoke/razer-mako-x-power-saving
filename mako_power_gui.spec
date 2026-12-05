# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller 打包配置 —— Mako X 节能设置

单文件模式，双击即可运行，无需 Python 环境。
"""

block_cipher = None

a = Analysis(
    ['mako_power_gui.py'],
    pathex=[],
    binaries=[],
    datas=[
        # 界面素材：Razer logo、产品图、应用图标
        ('assets/logo.png', 'assets'),
        ('assets/product.png', 'assets'),
        ('assets/app.ico', 'assets'),
    ],
    hiddenimports=['hid', 'mako_power'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 未使用的 PySide6 子模块
        'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtQuickWidgets',
        'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets',
        'PySide6.QtNetwork', 'PySide6.Qt3DCore', 'PySide6.Qt3DRender',
        'PySide6.QtCharts', 'PySide6.QtDataVisualization',
        'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets',
        'PySide6.QtPositioning', 'PySide6.QtQmlModels',
        'PySide6.QtSql', 'PySide6.QtTest', 'PySide6.QtXml',
        'PySide6.QtBluetooth', 'PySide6.QtNfc', 'PySide6.QtSensors',
        'PySide6.QtSerialPort', 'PySide6.QtWebChannel',
        'PySide6.QtWebSockets', 'PySide6.QtPdf', 'PySide6.QtPdfWidgets',
        'PySide6.QtDesigner', 'PySide6.QtHelp', 'PySide6.QtOpenGL',
        'PySide6.QtOpenGLWidgets', 'PySide6.QtSpatialAudio',
        'PySide6.QtTextToSpeech', 'PySide6.QtRemoteObjects',
        'PySide6.QtScxml', 'PySide6.QtStateMachine',
        'PySide6.QtUiTools', 'PySide6.QtSvgWidgets',
        # 无关的标准库
        'tkinter', 'unittest', 'pydoc', 'doctest',
        'numpy', 'PIL', 'matplotlib', 'pandas',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='MakoXPowerSaving',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/app.ico',
    version='version_info.txt',
)
