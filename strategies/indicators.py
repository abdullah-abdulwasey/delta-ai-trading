import numpy as np
import pandas as pd
from typing import Tuple

def calculate_sma(series: pd.Series, period: int) -> pd.Series:
    """Simple Moving Average."""
    return series.rolling(window=period, min_periods=period).mean()

def calculate_ema(series: pd.Series, period: int) -> pd.Series:
    """Exponential Moving Average."""
    return series.ewm(span=period, adjust=False).mean()

def calculate_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's Relative Strength Index (RSI)."""
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)

    # Wilder's exponential smoothing
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    # Where loss was 0 and gain > 0, RSI = 100; where both 0, RSI = 50
    rsi = rsi.fillna(50.0)
    return rsi

def calculate_macd(
    series: pd.Series,
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """Moving Average Convergence Divergence (MACD, Signal, Histogram)."""
    fast_ema = calculate_ema(series, fast_period)
    slow_ema = calculate_ema(series, slow_period)
    macd_line = fast_ema - slow_ema
    signal_line = calculate_ema(macd_line, signal_period)
    histogram = macd_line - signal_line
    return macd_line, signal_line, histogram

def calculate_bollinger_bands(
    series: pd.Series,
    period: int = 20,
    std_dev: float = 2.0
) -> Tuple[pd.Series, pd.Series, pd.Series, pd.Series]:
    """Bollinger Bands (Middle, Upper, Lower, %B)."""
    middle = calculate_sma(series, period)
    std = series.rolling(window=period, min_periods=period).std(ddof=0)
    upper = middle + (std_dev * std)
    lower = middle - (std_dev * std)
    bandwidth = upper - lower
    pct_b = (series - lower) / bandwidth.replace(0, np.nan)
    return middle, upper, lower, pct_b.fillna(0.5)

def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Average True Range (ATR)."""
    high = df['High']
    low = df['Low']
    close_prev = df['Close'].shift(1)

    tr1 = high - low
    tr2 = (high - close_prev).abs()
    tr3 = (low - close_prev).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    atr = tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    return atr

def calculate_donchian_channels(
    df: pd.DataFrame,
    entry_period: int = 20,
    exit_period: int = 10
) -> Tuple[pd.Series, pd.Series, pd.Series, pd.Series]:
    """
    Donchian Channels (Turtle breakout levels).
    Shifted by 1 bar to strictly prevent future look-ahead.
    """
    high_entry = df['High'].shift(1).rolling(window=entry_period, min_periods=entry_period).max()
    low_entry = df['Low'].shift(1).rolling(window=entry_period, min_periods=entry_period).min()
    high_exit = df['High'].shift(1).rolling(window=exit_period, min_periods=exit_period).max()
    low_exit = df['Low'].shift(1).rolling(window=exit_period, min_periods=exit_period).min()
    return high_entry, low_entry, high_exit, low_exit

def calculate_supertrend(
    df: pd.DataFrame,
    period: int = 10,
    multiplier: float = 3.0
) -> Tuple[pd.Series, pd.Series]:
    """
    Supertrend indicator.
    Returns:
    - supertrend_line: pd.Series
    - trend_direction: pd.Series (1 for bullish/green, -1 for bearish/red)
    """
    hl2 = (df['High'] + df['Low']) / 2.0
    atr = calculate_atr(df, period)

    basic_upper = hl2 + (multiplier * atr)
    basic_lower = hl2 - (multiplier * atr)

    n = len(df)
    final_upper = np.zeros(n)
    final_lower = np.zeros(n)
    trend = np.ones(n, dtype=int)
    supertrend = np.zeros(n)

    close = df['Close'].values
    bu_vals = basic_upper.values
    bl_vals = basic_lower.values

    for i in range(1, n):
        # Final Lower Band
        if bl_vals[i] > final_lower[i-1] or close[i-1] < final_lower[i-1]:
            final_lower[i] = bl_vals[i]
        else:
            final_lower[i] = final_lower[i-1]

        # Final Upper Band
        if bu_vals[i] < final_upper[i-1] or close[i-1] > final_upper[i-1]:
            final_upper[i] = bu_vals[i]
        else:
            final_upper[i] = final_upper[i-1]

        # Trend Direction
        if trend[i-1] == 1:
            if close[i] < final_lower[i]:
                trend[i] = -1
                supertrend[i] = final_upper[i]
            else:
                trend[i] = 1
                supertrend[i] = final_lower[i]
        else:
            if close[i] > final_upper[i]:
                trend[i] = 1
                supertrend[i] = final_lower[i]
            else:
                trend[i] = -1
                supertrend[i] = final_upper[i]

    idx = df.index
    return pd.Series(supertrend, index=idx), pd.Series(trend, index=idx)

def calculate_adx(df: pd.DataFrame, period: int = 14) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """
    Average Directional Index (ADX), +DI, -DI.
    Indicates trend strength (0 to 100), regardless of direction.
    """
    high = df['High']
    low = df['Low']
    close_prev = df['Close'].shift(1)

    up_move = high - high.shift(1)
    down_move = low.shift(1) - low

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    tr1 = high - low
    tr2 = (high - close_prev).abs()
    tr3 = (low - close_prev).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    tr_smoothed = tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    plus_dm_smoothed = pd.Series(plus_dm, index=df.index).ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    minus_dm_smoothed = pd.Series(minus_dm, index=df.index).ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    plus_di = 100.0 * (plus_dm_smoothed / tr_smoothed.replace(0, np.nan))
    minus_di = 100.0 * (minus_dm_smoothed / tr_smoothed.replace(0, np.nan))

    dx = 100.0 * ((plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan))
    adx = dx.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    return adx.fillna(0.0), plus_di.fillna(0.0), minus_di.fillna(0.0)
