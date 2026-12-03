# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path

block_cipher = None

datas = [
    ('data_access/data', 'data_access/data'),
    ('.env', '.') if Path('.env').exists() else ('.env.example', '.'),
    ('.env.example', '.'),
    ('prompt_template.txt', '.'),
    ('README_PORTABLE.md', '.'),
]

hidden_imports = [
    'strategies',
    'strategies.base',
    'strategies.registry',
    'strategies.sma_crossover',
    'strategies.ema_crossover',
    'strategies.rsi_mean_reversion',
    'strategies.macd_strategy',
    'strategies.bollinger_breakout',
    'strategies.donchian_turtle',
    'strategies.supertrend_strategy',
    'strategies.composite_strategy',
    'strategies.filters',
    'strategies.settings_manager',
    'execution.markets',
    'execution.order_manager',
    'execution.alpaca_adapter',
    'execution.binance_adapter',
    'execution.zerodha_adapter',
    'risk.risk_manager',
    'risk.position_sizer',
    'risk.exit_manager',
    'ui',
    'ui.theme',
    'ui.copy',
    'ui.presets',
    'ui.settings',
    'ui.widgets',
    'ui.onboarding',
    'ui.live_platform_view',
    'ui.market_tab',
    'utils.paths',
    'utils.load_env',
    'services.coingecko_service',
    'services.live_market_service',
    'services.ai_crypto_service',
    'services.trading_service',
    'backtest.backtest_engine',
    'backtest.ai_crypto_backtest',
    'matplotlib.backends.backend_tkagg',
    'yfinance',
    'multitasking',
    'sqlite3',
    'pandas',
    'numpy',
    'unittest',
]

a = Analysis(
    ['gui.py'],
    pathex=['.'],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['pytest', 'IPython'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='UniversalAlgoTrader',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='UniversalAlgoTrader',
)
