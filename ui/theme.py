"""
UI Design System Tokens & Styling (Phase D)
Defines color tokens, typography scales, spacing scale, and ttk style configurations
with WCAG AA contrast compliance and colorblind-safe alternatives.
"""

from dataclasses import dataclass
from typing import Dict, Any
import tkinter as tk
from tkinter import ttk


# -----------------------------------------------------------------------------
# 1. COLOR TOKENS (Institutional Dark Theme - WCAG AA compliant)
# -----------------------------------------------------------------------------
# Standard High-Contrast Dark Palette
COLOR_BG_MAIN = "#0d1117"        # Dark canvas background
COLOR_SURFACE_CARD = "#161b22"   # Container / card surface
COLOR_SURFACE_ELEVATED = "#21262d"# Hover / active card surface
COLOR_SURFACE_SUNKEN = "#090d13"  # Sunken / code background
COLOR_BORDER = "#30363d"         # Distinct divider / border
COLOR_BORDER_FOCUS = "#58a6ff"   # Focus outline

# Typography Colors (Contrast vs #161b22: #f0f6fc = 14.5:1, #c9d1d9 = 10.3:1, #8b949e = 4.8:1)
COLOR_TEXT_PRIMARY = "#f0f6fc"   # Main titles, values, headings (White-tinted)
COLOR_TEXT_SECONDARY = "#c9d1d9" # Standard reading text / descriptions
COLOR_TEXT_MUTED = "#8b949e"     # Subtitles, captions, hints (AA compliant)

# Semantic Status / Action Colors
COLOR_ACCENT_BLUE = "#58a6ff"    # Primary blue
COLOR_ACCENT_GREEN = "#3fb950"   # Success / Bullish / Profit
COLOR_ACCENT_RED = "#f85149"     # Danger / Halt / Bearish / Loss
COLOR_ACCENT_AMBER = "#d29922"   # Warning / Careful / Caution
COLOR_ACCENT_PURPLE = "#bc8cff"  # AI / Smart tools
COLOR_ACCENT_CYAN = "#38bdf8"    # Info / Data highlights

# Colorblind-safe palette (Deuteranopia / Protanopia friendly)
COLOR_CB_BULLISH = "#38bdf8"     # Bright Sky Blue for Buy / Profit
COLOR_CB_BEARISH = "#f59e0b"     # Bright Amber/Orange for Sell / Loss
COLOR_CB_NEUTRAL = "#94a3b8"     # Slate grey

# Beginner Mode Soft Accents
COLOR_BEGINNER_BANNER = "#1b2d20"
COLOR_BEGINNER_CARD = "#1a222d"

# -----------------------------------------------------------------------------
# 2. TYPOGRAPHY SCALE
# -----------------------------------------------------------------------------
FONT_FAMILY = "Segoe UI"
FONT_MONO = "Consolas"

FONT_TITLE_HERO = (FONT_FAMILY, 15, "bold")
FONT_HEADING = (FONT_FAMILY, 12, "bold")
FONT_SUBHEADING = (FONT_FAMILY, 10, "bold")
FONT_BODY = (FONT_FAMILY, 9)
FONT_BODY_BOLD = (FONT_FAMILY, 9, "bold")
FONT_CAPTION = (FONT_FAMILY, 8)
FONT_CAPTION_BOLD = (FONT_FAMILY, 8, "bold")
FONT_CODE = (FONT_MONO, 8)
FONT_CODE_BOLD = (FONT_MONO, 8, "bold")
FONT_NUMBER_HERO = (FONT_FAMILY, 16, "bold")
FONT_NUMBER_CARD = (FONT_FAMILY, 13, "bold")

# -----------------------------------------------------------------------------
# 3. SPACING SCALE
# -----------------------------------------------------------------------------
SPACE_XS = 4
SPACE_SM = 8
SPACE_MD = 12
SPACE_LG = 16
SPACE_XL = 24


@dataclass
class ThemeConfig:
    colorblind_mode: bool = False

    @property
    def color_bullish(self) -> str:
        return COLOR_CB_BULLISH if self.colorblind_mode else COLOR_ACCENT_GREEN

    @property
    def color_bearish(self) -> str:
        return COLOR_CB_BEARISH if self.colorblind_mode else COLOR_ACCENT_RED

    @property
    def bullish_symbol(self) -> str:
        return "▲"

    @property
    def bearish_symbol(self) -> str:
        return "▼"

    @property
    def neutral_symbol(self) -> str:
        return "●"


# Active Theme instance
ACTIVE_THEME = ThemeConfig(colorblind_mode=False)


def configure_app_styles(root: tk.Tk, theme: ThemeConfig = ACTIVE_THEME):
    """
    Configures modern, WCAG AA compliant ttk styles for notebooks, trees,
    comboboxes, scrollbars, and buttons across the entire dark-themed app.
    """
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    # Global base
    style.configure(".",
        background=COLOR_BG_MAIN,
        foreground=COLOR_TEXT_PRIMARY,
        font=FONT_BODY
    )

    # Notebook & Tabs (Fixed: larger padding, distinct active state, bold font)
    style.configure("TNotebook",
        background=COLOR_BG_MAIN,
        borderwidth=0,
        tabmargins=[0, 0, 0, 0]
    )
    style.configure("TNotebook.Tab",
        background=COLOR_SURFACE_CARD,
        foreground=COLOR_TEXT_SECONDARY,
        padding=[18, 9],
        font=FONT_SUBHEADING,
        borderwidth=0
    )
    style.map("TNotebook.Tab",
        background=[("selected", COLOR_SURFACE_ELEVATED), ("active", "#28303d")],
        foreground=[("selected", COLOR_TEXT_PRIMARY), ("active", COLOR_TEXT_PRIMARY)],
        expand=[("selected", [0, 0, 0, 0])]
    )

    # Treeview (Data tables)
    style.configure("Treeview",
        background=COLOR_SURFACE_CARD,
        foreground=COLOR_TEXT_PRIMARY,
        fieldbackground=COLOR_SURFACE_CARD,
        borderwidth=0,
        font=FONT_BODY,
        rowheight=26
    )
    style.configure("Treeview.Heading",
        background=COLOR_SURFACE_ELEVATED,
        foreground=COLOR_TEXT_PRIMARY,
        font=FONT_CAPTION_BOLD,
        relief="flat",
        padding=[6, 4]
    )
    style.map("Treeview",
        background=[("selected", "#26354a")],
        foreground=[("selected", "#ffffff")]
    )
    style.map("Treeview.Heading",
        background=[("active", COLOR_BORDER)]
    )

    # Combobox (Fixed contrast: bright text on dark elevated surface, clear border)
    style.configure("TCombobox",
        fieldbackground=COLOR_SURFACE_ELEVATED,
        background=COLOR_SURFACE_CARD,
        foreground=COLOR_TEXT_PRIMARY,
        arrowcolor=COLOR_TEXT_PRIMARY,
        bordercolor=COLOR_BORDER,
        lightcolor=COLOR_BORDER,
        darkcolor=COLOR_BORDER,
        relief="flat",
        padding=[6, 4]
    )
    style.map("TCombobox",
        fieldbackground=[("readonly", COLOR_SURFACE_ELEVATED), ("focus", COLOR_SURFACE_ELEVATED)],
        foreground=[("readonly", COLOR_TEXT_PRIMARY), ("focus", COLOR_TEXT_PRIMARY)],
        selectbackground=[("readonly", COLOR_SURFACE_ELEVATED)],
        selectforeground=[("readonly", COLOR_TEXT_PRIMARY)]
    )

    # Entry (Search & parameter inputs)
    style.configure("TEntry",
        fieldbackground=COLOR_SURFACE_ELEVATED,
        foreground=COLOR_TEXT_PRIMARY,
        bordercolor=COLOR_BORDER,
        lightcolor=COLOR_BORDER,
        darkcolor=COLOR_BORDER,
        padding=[6, 4]
    )

    # Scrollbars (Subtle modern dark scrollbar)
    style.configure("Vertical.TScrollbar",
        background=COLOR_SURFACE_CARD,
        troughcolor=COLOR_BG_MAIN,
        arrowcolor=COLOR_TEXT_MUTED,
        bordercolor=COLOR_BG_MAIN,
        relief="flat",
        width=10
    )
    style.map("Vertical.TScrollbar",
        background=[("active", COLOR_BORDER), ("pressed", COLOR_ACCENT_BLUE)]
    )
