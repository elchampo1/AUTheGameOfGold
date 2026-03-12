from __future__ import annotations

import json
import shutil
import subprocess
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
CLIENT_PUBLIC = ROOT / "au-client" / "public"
ASSET_SOURCE = CLIENT_PUBLIC / "assets" / "source"
ASSET_GENERATED = CLIENT_PUBLIC / "assets" / "generated"
CONFIG_DIR = CLIENT_PUBLIC / "config"

BOARD_FILES = {
    "gold_rush": ROOT / "board_game_gold_rush.png",
    "golden_trade": ROOT / "board_game_the_golden_trade.png",
}

RAW_FILES = {
    "ore_back": ROOT / "ore_back.png",
    "upgrade_back": ROOT / "upgrade_back.png",
    "gold_bar": ROOT / "gold_bar.png",
    "logo": ROOT / "au_the_game_of_gold_logo.png",
    "ore_deck_zip": ROOT / "ore_deck.zip",
    "upgrade_deck_zip": ROOT / "upgrade_deck.zip",
    "commerce_deck_zip": ROOT / "commerce_deck.zip",
    "commerce_back_zip": ROOT / "commerce_back.zip",
    "futures_zip": ROOT / "futures.zip",
}

ORE_CARD_ORDER = [
    "Diamond",
    "Nugget",
    "High Purity Ore",
    "Normal Purity Ore",
    "Low Purity Ore",
]

UPGRADE_CARD_ORDER = [
    "Industrialist",
    "Merchant",
    "Financier",
]

COMMERCE_CARD_ORDER = [
    "CROWN HOLDINGS: 2 Gold -> $800",
    "BULLION DEALER: 2 Gold -> $600",
    "SMELTER'S CONTRACT: $600 -> 2 Gold",
    "BANKING HOUSE: $400 -> 2 Gold",
    "BANKING HOUSE: $1000 -> 3 Gold",
    "BULLION DEALER: $800 -> 3 Gold",
    "SOVEREIGN RESERVE: 3 Gold -> $1000",
    "GOLDSMITH: 3 Gold -> $1200",
    "JEWELLER'S GUILD: 3 Gold -> $1400",
    "FEDERAL MINT: 3 Gold -> $1600",
    "CROWN HOLDINGS: 3 Gold -> $1800",
    "CENTRAL BANK: 3 Gold -> $2000",
    "BANKING HOUSE: $600 -> 2 Gold",
    "BULLION DEALER: $500 -> 2 Gold",
    "LIQUIDATION SALE: $400 -> 2 Gold",
    "FEDERAL MINT: 2 Gold -> $400",
]


def _ensure_dirs() -> None:
    for path in (
        ASSET_SOURCE / "boards",
        ASSET_SOURCE / "raw",
        ASSET_GENERATED / "ore",
        ASSET_GENERATED / "upgrades",
        ASSET_GENERATED / "commerce",
        ASSET_GENERATED / "futures",
        ASSET_GENERATED / "backs",
        ASSET_GENERATED / "tokens",
        CONFIG_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)


def _copy_if_needed(src: Path, dst: Path) -> None:
    if not src.exists():
        return
    if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
        return
    shutil.copy2(src, dst)


def _extract_zip(src: Path, target: Path) -> list[Path]:
    if not src.exists():
        return []
    target.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    with zipfile.ZipFile(src) as zf:
        for name in sorted(zf.namelist()):
            if name.endswith("/"):
                continue
            out = target / Path(name).name
            with zf.open(name) as read_f, out.open("wb") as write_f:
                shutil.copyfileobj(read_f, write_f)
            extracted.append(out)
    return sorted(extracted)


def _convert_pdf_to_png(src: Path, dst: Path) -> bool:
    if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
        return True
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        subprocess.run(
            [pdftoppm, "-png", "-singlefile", str(src), str(dst.with_suffix(""))],
            check=False,
            capture_output=True,
        )
        return dst.exists()
    sips = shutil.which("sips")
    if sips:
        subprocess.run(
            [sips, "-s", "format", "png", str(src), "--out", str(dst)],
            check=False,
            capture_output=True,
        )
        return dst.exists()
    return False


def _write_svg(path: Path, content: str) -> None:
    path.write_text(content.strip() + "\n", encoding="utf-8")


def _public_url(path: Path) -> str:
    relative = path.relative_to(CLIENT_PUBLIC).as_posix()
    version = int(path.stat().st_mtime_ns) if path.exists() else 0
    return f"/{relative}?v={version}"


def _generate_tokens() -> dict[str, str]:
    tokens_dir = ASSET_GENERATED / "tokens"
    red_token = tokens_dir / "debt-red.svg"
    yellow_token = tokens_dir / "debt-yellow.svg"
    spot_marker = tokens_dir / "spot-marker.svg"
    futures_marker = tokens_dir / "futures-marker.svg"
    coin_burst = tokens_dir / "coin-burst.svg"
    _write_svg(
        red_token,
        """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <radialGradient id="r" cx="50%" cy="35%" r="70%">
      <stop offset="0%" stop-color="#ffb6a8"/>
      <stop offset="40%" stop-color="#d6462d"/>
      <stop offset="100%" stop-color="#7f160d"/>
    </radialGradient>
  </defs>
  <circle cx="50" cy="50" r="43" fill="url(#r)" stroke="#ffd3c3" stroke-width="4"/>
  <circle cx="50" cy="50" r="28" fill="none" stroke="#ffd9c7" stroke-width="4" stroke-dasharray="4 6"/>
</svg>
        """,
    )
    _write_svg(
        yellow_token,
        """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <radialGradient id="y" cx="50%" cy="35%" r="70%">
      <stop offset="0%" stop-color="#fff0b6"/>
      <stop offset="45%" stop-color="#e1b42d"/>
      <stop offset="100%" stop-color="#7f5d10"/>
    </radialGradient>
  </defs>
  <circle cx="50" cy="50" r="43" fill="url(#y)" stroke="#fff0bf" stroke-width="4"/>
  <circle cx="50" cy="50" r="28" fill="none" stroke="#fff6d3" stroke-width="4" stroke-dasharray="4 6"/>
</svg>
        """,
    )
    _write_svg(
        spot_marker,
        """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">
  <defs>
    <radialGradient id="s" cx="50%" cy="35%" r="65%">
      <stop offset="0%" stop-color="#fff8d7"/>
      <stop offset="35%" stop-color="#ffd765"/>
      <stop offset="100%" stop-color="#ae7302"/>
    </radialGradient>
  </defs>
  <circle cx="60" cy="60" r="44" fill="url(#s)" stroke="#fff4c0" stroke-width="6"/>
  <circle cx="60" cy="60" r="22" fill="#fff5d2" opacity=".4"/>
</svg>
        """,
    )
    _write_svg(
        futures_marker,
        """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">
  <defs>
    <radialGradient id="p" cx="50%" cy="35%" r="65%">
      <stop offset="0%" stop-color="#f4e4ff"/>
      <stop offset="35%" stop-color="#a45fff"/>
      <stop offset="100%" stop-color="#4b157f"/>
    </radialGradient>
  </defs>
  <circle cx="60" cy="60" r="44" fill="url(#p)" stroke="#f1dbff" stroke-width="6"/>
  <path d="M42 64c10-18 26-18 36 0" fill="none" stroke="#fff1ff" stroke-width="7" stroke-linecap="round"/>
</svg>
        """,
    )
    _write_svg(
        coin_burst,
        """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">
  <circle cx="60" cy="60" r="20" fill="#ffd45c"/>
  <g fill="none" stroke="#ffe8a5" stroke-width="6" stroke-linecap="round">
    <path d="M60 8v18"/><path d="M60 94v18"/><path d="M8 60h18"/><path d="M94 60h18"/>
    <path d="M23 23l13 13"/><path d="M84 84l13 13"/><path d="M23 97l13-13"/><path d="M84 36l13-13"/>
  </g>
</svg>
        """,
    )

    gold_bar_src = ASSET_SOURCE / "raw" / "gold_bar.png"
    gold_bar_url: str
    if gold_bar_src.exists():
        gold_bar_url = _public_url(gold_bar_src)
    else:
        gold_bar_fallback = tokens_dir / "gold-bar.svg"
        _write_svg(
            gold_bar_fallback,
            """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 96">
  <defs>
    <linearGradient id="g" x1="0" x2="1">
      <stop offset="0%" stop-color="#7d4c00"/>
      <stop offset="32%" stop-color="#f8d875"/>
      <stop offset="68%" stop-color="#d99c15"/>
      <stop offset="100%" stop-color="#6f4300"/>
    </linearGradient>
  </defs>
  <path d="M24 18 111 18 138 42 53 42Z" fill="#ffd984" opacity=".86"/>
  <path d="M24 18 53 42 53 78 18 54Z" fill="#b87408"/>
  <path d="M53 42 138 42 108 78 53 78Z" fill="url(#g)"/>
  <path d="M111 18 138 42 108 78 84 48Z" fill="#f4c547"/>
  <rect x="60" y="50" width="40" height="8" rx="4" fill="#fff5c5" opacity=".55"/>
</svg>
            """,
        )
        gold_bar_url = _public_url(gold_bar_fallback)

    return {
        "goldBar": gold_bar_url,
        "redDebt": _public_url(red_token),
        "yellowDebt": _public_url(yellow_token),
        "spotMarker": _public_url(spot_marker),
        "futuresMarker": _public_url(futures_marker),
        "coinBurst": _public_url(coin_burst),
    }


def prepare_assets() -> dict:
    _ensure_dirs()

    for key, src in BOARD_FILES.items():
        _copy_if_needed(src, ASSET_SOURCE / "boards" / src.name)
    for key, src in RAW_FILES.items():
        _copy_if_needed(src, ASSET_SOURCE / "raw" / src.name)

    ore_files = _extract_zip(RAW_FILES["ore_deck_zip"], ASSET_GENERATED / "ore")
    upgrade_files = _extract_zip(RAW_FILES["upgrade_deck_zip"], ASSET_GENERATED / "upgrades")
    commerce_files = _extract_zip(RAW_FILES["commerce_deck_zip"], ASSET_GENERATED / "commerce")
    commerce_back_files = _extract_zip(RAW_FILES["commerce_back_zip"], ASSET_GENERATED / "backs")
    futures_files = _extract_zip(RAW_FILES["futures_zip"], ASSET_GENERATED / "futures")

    manifest = {
        "branding": {
            "logo": _public_url(ASSET_SOURCE / "raw" / "au_the_game_of_gold_logo.png"),
        },
        "boards": {
            "goldRush": _public_url(ASSET_SOURCE / "boards" / "board_game_gold_rush.png"),
            "goldenTrade": _public_url(ASSET_SOURCE / "boards" / "board_game_the_golden_trade.png"),
        },
        "backs": {
            "ore": _public_url(ASSET_SOURCE / "raw" / "ore_back.png"),
            "upgrade": _public_url(ASSET_SOURCE / "raw" / "upgrade_back.png"),
            "commerce": {
                "early": _public_url(commerce_back_files[0]) if len(commerce_back_files) > 0 else "",
                "late": _public_url(commerce_back_files[1]) if len(commerce_back_files) > 1 else "",
                "bear": _public_url(commerce_back_files[2]) if len(commerce_back_files) > 2 else "",
            },
        },
        "oreCards": {
            name: _public_url(path)
            for name, path in zip(ORE_CARD_ORDER, ore_files)
        },
        "upgradeCards": {
            name: _public_url(path)
            for name, path in zip(UPGRADE_CARD_ORDER, upgrade_files)
        },
        "commerceCards": {
            name: _public_url(path)
            for name, path in zip(COMMERCE_CARD_ORDER, commerce_files)
        },
        "futuresCards": {
            "long": _public_url(futures_files[0]) if len(futures_files) > 0 else "",
            "short": _public_url(futures_files[1]) if len(futures_files) > 1 else "",
        },
        "tokens": _generate_tokens(),
    }

    manifest_path = CONFIG_DIR / "asset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    data = prepare_assets()
    print(json.dumps(data, indent=2))
