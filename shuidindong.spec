# -*- mode: python ; coding: utf-8 -*-
# 打包配置：pyinstaller --noconfirm shuidindong.spec
# 产物：dist/水叮咚.exe（单文件、无控制台、带图标与版本信息）
# 注：SPECPATH 由 PyInstaller 注入，指向本 spec 所在目录，因此在任何机器上都能直接用。

import os

_SRC = SPECPATH  # noqa: F821  (PyInstaller 注入的全局变量)

a = Analysis(
    [os.path.join(_SRC, 'shuidindong.py')],
    pathex=[],
    binaries=[],
    datas=[(os.path.join(_SRC, 'icon.ico'), '.')],
    hiddenimports=[
        'tkinter',
        'tkinter.filedialog',
        'tkinter.ttk',
        'tkinter.commondialog',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='水叮咚',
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
    icon=os.path.join(_SRC, 'icon.ico'),
    version=os.path.join(_SRC, 'version_info.txt'),
)
