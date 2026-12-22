"""図の共通の設定（日本語のフォント）。matplotlib を import する前に呼ぶ必要はない。"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.font_manager    # noqa: E402
import matplotlib.pyplot as plt    # noqa: E402

from .dump import REPO_ROOT    # noqa: E402

_FONT = REPO_ROOT / "font" / "Gen Interface JP" / "GenInterfaceJP-Regular.ttf"


def setup_japanese_font() -> None:
    """同梱の日本語フォント（Gen Interface JP）があれば、図の既定のフォントにする。"""
    if _FONT.exists():
        matplotlib.font_manager.fontManager.addfont(str(_FONT))
        plt.rcParams["font.family"] = matplotlib.font_manager.FontProperties(fname=str(_FONT)).get_name()
