#!/usr/bin/env python3
"""penumbra: switch Umbriel + Noctalia themes at runtime.

A theme is a look. It picks one of each of these from the themes repo:

    palette    Noctalia palette (palettes/<id>.json, or builtin:/community:/wallpaper:)
    wallpaper  an image in walls/, or a day/evening/night set (walls/<id>_<variant>.*)
    bars       how the bars and the dock look: thickness, corners, opacity, blur,
               icon size, magnification... (bars/<id>.toml)
    font       the shell font (fonts/<id>.toml)

Everything else is the machine's, and no theme changes it:

    frame      Umbriel window look: borders, title bars, blur, animations
               (frames/<id>.toml), picked in the Nix config (`frame`) or with
               `penumbra set frame`, which lasts across theme changes
    layout     tiling, scrolling or floating windows (Umbriel's [layout])
    bars/dock  which bars and widgets exist, where they sit, whether the dock
               shows and hides (Noctalia settings in Nix, or its Settings GUI)
    widgets    desktop widgets (Noctalia's edit mode)

penumbra renders the selection into two files that the Nix-managed configs load
on top of their base settings, and both programs reload them live:

    ~/.config/noctalia/penumbra.toml   (sorts after config.toml, so it wins)
    ~/.config/umbriel/penumbra.toml    (an optional include of config.toml)

Components and themes can also style apps that Noctalia's templates only
recolor:

    [luciole]  -> ~/.config/luciole/config.toml, with the Nix-set
                  ~/.config/penumbra/luciole.toml merged on top
    [gtk]      -> the GNOME interface settings GTK apps and Luciole read
                  (font_family: the UI font, keeping the size already set)

See docs/theme-format.md for the file formats.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

import tomli_w

HOME = Path.home()
XDG_CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
XDG_STATE = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state")
XDG_CACHE = Path(os.environ.get("XDG_CACHE_HOME") or HOME / ".cache")
XDG_DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")

CONFIG_FILE = Path(os.environ.get("PENUMBRA_CONFIG") or XDG_CONFIG / "penumbra/config.toml")
STATE_FILE = XDG_STATE / "penumbra/state.toml"

NOCTALIA_DIR = Path(os.environ.get("NOCTALIA_CONFIG_HOME") or XDG_CONFIG) / "noctalia"
NOCTALIA_OUT = NOCTALIA_DIR / "penumbra.toml"
NOCTALIA_PALETTES = NOCTALIA_DIR / "palettes"
NOCTALIA_SETTINGS = Path(os.environ.get("NOCTALIA_STATE_HOME") or XDG_STATE) / "noctalia/settings.toml"
NOCTALIA_LOCATION = XDG_CACHE / "noctalia/location.json"
UMBRIEL_OUT = XDG_CONFIG / "umbriel/penumbra.toml"
LUCIOLE_OUT = XDG_CONFIG / "luciole/config.toml"
LUCIOLE_USER = XDG_CONFIG / "penumbra/luciole.toml"  # written by the Nix module
GTK_SCHEMA_PATH = "/org/gnome/desktop/interface/"
# App tables a component or theme may carry, applied outside Noctalia/Umbriel.
APP_TABLES = ("luciole", "gtk")
GTK_KEYS = ("font_family",)
# What a theme picks, and what `set` changes. The frame is the machine's: a
# theme's `frame` key is ignored.
THEME_COMPONENTS = ("palette", "wallpaper", "bars", "font")
COMPONENTS = ("palette", "frame", "wallpaper", "bars", "font")
COMPONENT_DIRS = {"palette": "palettes", "frame": "frames", "wallpaper": "walls",
                  "bars": "bars", "font": "fonts", "theme": "themes"}
# Theme keys from older versions that no longer do anything.
RETIRED_THEME_KEYS = ("frame", "widgets")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".jxl", ".avif", ".gif", ".bmp", ".heic")
VARIANTS = ("day", "evening", "night")
# Which image each period shows, best first. Morning uses the evening image.
PERIOD_PREFERENCE = {
    "morning": ("evening", "day", "night"),
    "day": ("day", "evening", "night"),
    "evening": ("evening", "day", "night"),
    "night": ("night", "evening", "day"),
}
# Noctalia settings a theme owns. Settings-GUI edits to these are cleared
# from settings.toml when a theme is applied, or they would win over it.
# Other [theme] keys, such as templates, are left alone. The bars' and the
# dock's look keys (everything but the machine keys below) are owned too.
NOCTALIA_OWNED = {
    "theme": ("mode", "shell_mode", "source", "builtin", "community_palette",
              "custom_palette", "wallpaper_scheme", "pure_black_dark"),
    "shell": ("font_family",),
}
# Bar and dock settings about layout and behaviour rather than look: which
# bars exist, their widgets, where they sit, hiding. They belong to each
# machine; a bars component or a theme can't set them (they are dropped).
BAR_MACHINE_KEYS = frozenset((
    "order", "position", "start", "center", "end", "enabled", "auto_hide",
    "auto_hide_delay", "auto_hide_reserve_space", "reserve_space", "layer",
    "show_on_workspace_switch", "dead_zone_action", "dead_zone_click_through",
    "show_tooltip", "monitor", "monitors", "output", "outputs"))
DOCK_MACHINE_KEYS = frozenset((
    "enabled", "position", "auto_hide", "smart_auto_hide", "auto_hide_reveal_delay",
    "reserve_space", "layer", "show_running", "active_monitor_only",
    "launcher_position", "pinned", "monitor", "monitors", "output", "outputs"))
# Whole tables a theme never sets: desktop widgets (Noctalia), and how
# windows are laid out (Umbriel).
NOCTALIA_MACHINE_TABLES = ("desktop_widgets",)
UMBRIEL_MACHINE_TABLES = ("layout",)
PALETTE_PREFIX = "penumbra-"
# Noctalia's built-in palettes (src/cli/schema_msg.h kBuiltinPaletteNames).
BUILTIN_PALETTES = ("Ayu", "Catppuccin", "Dracula", "Eldritch", "Gruvbox", "Kanagawa",
                    "Noctalia", "Nord", "Rosé Pine", "Tokyo-Night")
PLURAL = {"palette": "palettes", "frame": "frames", "wallpaper": "wallpapers",
          "bars": "bars", "font": "fonts", "theme": "themes"}


class PenumbraError(Exception):
    pass


# ---------------------------------------------------------------- utilities

def log(msg: str) -> None:
    print(f"penumbra: {msg}", file=sys.stderr)


def read_toml(path: Path) -> dict:
    try:
        with path.open("rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        return {}
    except tomllib.TOMLDecodeError as e:
        raise PenumbraError(f"{path}: {e}") from e


def write_atomic(path: Path, text: str) -> bool:
    """Write text to path via a temp file; skip if unchanged. Returns True if written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.read_text() == text:
            return False
    except (FileNotFoundError, UnicodeDecodeError):
        pass
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)
    return True


def deep_merge(base: dict, over: dict) -> dict:
    """Merge over into a copy of base: tables merge by key, everything else is replaced."""
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def run(argv: list[str], timeout: float = 10) -> subprocess.CompletedProcess | None:
    """Run a command, returning None when the program is missing or hangs."""
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None


def header(kind: str) -> str:
    return (f"# Generated by penumbra ({kind}). Do not edit: it is rewritten on every\n"
            f"# theme change. Run `penumbra current` to see what is applied.\n\n")


# ---------------------------------------------------------------- config / state

# Names that already mean something before a colon in a component id.
RESERVED_SOURCES = {"builtin", "community", "wallpaper", "color"}


class Source:
    """A directory of themes and components: a git checkout penumbra keeps
    updated (url set), a read-only Nix store path, or a plain folder."""

    def __init__(self, name: str, path: Path, url: str | None = None, auto_update: bool = True):
        self.name, self.path, self.url, self.auto_update = name, path, url, auto_update

    @property
    def writable(self) -> bool:
        return not str(self.path).startswith("/nix/store/")

    def manifest(self) -> dict:
        return read_toml(self.path / "penumbra.toml")


class Config:
    def __init__(self, data: dict):
        local = Path(os.path.expanduser(data.get("local_dir") or XDG_DATA / "penumbra/local"))
        self.sources: list[Source] = [Source("local", local, auto_update=False)]
        entries = data.get("source")
        if entries is None and (data.get("themes_dir") or data.get("repo_url")):
            # Older single-repo config.
            entries = [{"name": "themes", "path": data.get("themes_dir") or str(XDG_DATA / "penumbra/themes"),
                        "url": data.get("repo_url"), "auto_update": data.get("auto_update", True)}]
        for e in entries or []:
            name = e["name"]
            if name in RESERVED_SOURCES or name == "local" or ":" in name or not name:
                raise PenumbraError(f"source name '{name}' is reserved or invalid")
            path = Path(os.path.expanduser(e.get("path") or XDG_DATA / "penumbra/sources" / name))
            self.sources.append(Source(name, path, e.get("url"), e.get("auto_update", True)))
        self.capture_to: str = data.get("capture_to") or (
            self.sources[1].name if data.get("capture_to_repo") and len(self.sources) > 1 else "local")
        # The source of the theme being rendered; its components win plain-id lookups.
        self.prefer: str | None = None
        self.default_theme: str | None = data.get("default_theme")
        # This machine's window frame, unless `penumbra set frame` chose another.
        self.frame: str | None = data.get("frame") or None
        effects = data.get("umbriel_effects")
        self.umbriel_effects = Path(effects) if effects else None
        sun = data.get("sun", {})
        self.window_minutes = float(sun.get("window_minutes", 90))
        self.offset_minutes = float(sun.get("offset_minutes", 0))
        self.fallback_lat = sun.get("fallback_latitude")
        self.fallback_lon = sun.get("fallback_longitude")

    def source(self, name: str) -> Source:
        for src in self.sources:
            if src.name == name:
                return src
        raise PenumbraError(f"no source named '{name}' (have: {', '.join(s.name for s in self.sources)})")

    def ordered(self) -> list[Source]:
        """Lookup order: local captures, then the current theme's source, then the rest."""
        rest = [s for s in self.sources[1:] if s.name != self.prefer]
        pref = [s for s in self.sources[1:] if s.name == self.prefer]
        return [self.sources[0], *pref, *rest]


def split_ref(cfg: Config, ref: str) -> tuple[Source | None, str]:
    """'brittfred:glass' -> (that source, 'glass'); a plain id -> (None, id)."""
    head, sep, tail = ref.partition(":")
    if sep and head not in RESERVED_SOURCES and any(s.name == head for s in cfg.sources):
        return cfg.source(head), tail
    return None, ref


def load_config() -> Config:
    return Config(read_toml(CONFIG_FILE))


def load_state() -> dict:
    return read_toml(STATE_FILE)


def save_state(state: dict) -> None:
    write_atomic(STATE_FILE, tomli_w.dumps(state))


# ---------------------------------------------------------------- component lookup

def find_component(cfg: Config, kind: str, ref: str, ext: str) -> tuple[Source, Path] | None:
    src, cid = split_ref(cfg, ref)
    for s in ([src] if src else cfg.ordered()):
        p = s.path / COMPONENT_DIRS[kind] / f"{cid}{ext}"
        if p.is_file():
            return s, p
    return None


def component_path(cfg: Config, kind: str, ref: str, ext: str) -> Path | None:
    found = find_component(cfg, kind, ref, ext)
    return found[1] if found else None


def list_entries(cfg: Config, kind: str) -> list[dict]:
    """Every component of a kind across sources: {id, source, shadowed}. `id` is
    what to pass to apply/set: the plain id for the one a plain lookup finds,
    'source:id' for copies shadowed by an earlier source."""
    if kind == "wallpaper":
        per_source = {s.name: set(wallpaper_sets(cfg, only=s)) for s in cfg.sources}
    else:
        ext = ".json" if kind == "palette" else ".toml"
        per_source = {}
        for s in cfg.sources:
            d = s.path / COMPONENT_DIRS[kind]
            per_source[s.name] = {p.stem for p in d.glob(f"*{ext}")} if d.is_dir() else set()
    out, seen = [], set()
    for s in cfg.ordered():
        for cid in sorted(per_source[s.name]):
            shadowed = cid in seen
            seen.add(cid)
            out.append({"id": f"{s.name}:{cid}" if shadowed else cid, "source": s.name,
                        "shadowed": shadowed})
    return sorted(out, key=lambda e: (e["id"].partition(":")[2] or e["id"], e["shadowed"]))


def list_ids(cfg: Config, kind: str) -> list[str]:
    return [e["id"] for e in list_entries(cfg, kind)]


def load_component(cfg: Config, kind: str, cid: str) -> tuple[dict, Path]:
    path = component_path(cfg, kind, cid, ".toml")
    if path is None:
        raise PenumbraError(f"no {kind} named '{cid}' (looked in {COMPONENT_DIRS[kind]}/)")
    data = read_toml(path)
    data.pop("penumbra", None)  # metadata: name, description
    return data, path


def component_meta(cfg: Config, kind: str, cid: str) -> dict:
    path = component_path(cfg, kind, cid, ".json" if kind == "palette" else ".toml")
    if path is None:
        return {}
    if kind == "palette":
        try:
            return {"name": json.loads(path.read_text()).get("name", cid)}
        except (OSError, json.JSONDecodeError):
            return {}
    data = read_toml(path)
    return data if kind == "theme" else data.get("penumbra", {})


# ---------------------------------------------------------------- wallpapers

def wallpaper_sets(cfg: Config, only: Source | None = None) -> dict[str, dict[str, Path]]:
    """Map wallpaper id -> {variant: path}; a plain image has the single variant 'static'.
    Earlier sources win a plain id; every set is also reachable as 'source:id'."""
    sets: dict[str, dict[str, Path]] = {}
    if only is None:
        for s in reversed(cfg.ordered()):
            for k, v in wallpaper_sets(cfg, only=s).items():
                sets[k] = v
                sets[f"{s.name}:{k}"] = v
        return sets
    for base in [only.path]:
        walls = base / "walls"
        if not walls.is_dir():
            continue
        for p in sorted(walls.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in IMAGE_EXTS:
                continue
            rel = p.relative_to(walls).with_suffix("").as_posix()
            m = re.fullmatch(r"(.+)_(day|evening|night)", rel)
            if m:
                sets.setdefault(m.group(1), {})[m.group(2)] = p
            else:
                sets.setdefault(rel, {})["static"] = p
    return sets


def resolve_wallpaper(cfg: Config, spec: str, period: str) -> str:
    if spec.startswith("color:"):
        return spec
    if spec.startswith(("/", "~")):
        return str(Path(spec).expanduser())
    variants = wallpaper_sets(cfg).get(spec)
    if not variants:
        raise PenumbraError(f"no wallpaper named '{spec}' in walls/")
    for v in PERIOD_PREFERENCE[period]:
        if v in variants:
            return str(variants[v])
    return str(variants["static"])


# ---------------------------------------------------------------- sun / periods

def coordinates(cfg: Config) -> tuple[float, float] | None:
    """Noctalia's own IP-based location (refreshed every 6 h), else the configured fallback."""
    try:
        loc = json.loads(NOCTALIA_LOCATION.read_text())
        lat, lon = float(loc["latitude"]), float(loc["longitude"])
        if (lat, lon) != (0.0, 0.0):
            return lat, lon
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if cfg.fallback_lat is not None and cfg.fallback_lon is not None:
        return float(cfg.fallback_lat), float(cfg.fallback_lon)
    return None


def sun_times(cfg: Config, day: dt.date, tz: dt.tzinfo | None = None) -> tuple[dt.datetime, dt.datetime] | None:
    coords = coordinates(cfg)
    if coords is None:
        return None
    from astral import Observer
    from astral.sun import sunrise, sunset
    obs = Observer(latitude=coords[0], longitude=coords[1])
    # Pass the local tz so astral computes sunrise/sunset for the local calendar
    # day rather than the UTC date (which shifts sunset/sunrise across midnight).
    tz = tz or dt.datetime.now().astimezone().tzinfo
    try:
        return (sunrise(obs, date=day, tzinfo=tz).astimezone(dt.timezone.utc),
                sunset(obs, date=day, tzinfo=tz).astimezone(dt.timezone.utc))
    except ValueError:  # polar day/night
        return None


def periods(cfg: Config, day: dt.date) -> list[tuple[str, dt.datetime, dt.datetime]]:
    """(period, start, end) in UTC for a local calendar day."""
    local = dt.datetime.now().astimezone().tzinfo
    times = sun_times(cfg, day, local)
    if times is None:  # no location: fixed local clock times
        def at(h: float) -> dt.datetime:
            return dt.datetime.combine(day, dt.time(int(h), int(h % 1 * 60)), local).astimezone(dt.timezone.utc)
        rise, set_ = at(6.5), at(19.0)
    else:
        rise, set_ = times
    half = dt.timedelta(minutes=cfg.window_minutes / 2)
    off = dt.timedelta(minutes=cfg.offset_minutes)
    midnight = dt.datetime.combine(day, dt.time(0), local).astimezone(dt.timezone.utc)
    return [
        ("night", midnight, rise + off - half),
        ("morning", rise + off - half, rise + off + half),
        ("day", rise + off + half, set_ + off - half),
        ("evening", set_ + off - half, set_ + off + half),
        ("night", set_ + off + half, midnight + dt.timedelta(days=1)),
    ]


def current_period(cfg: Config, now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now(dt.timezone.utc)
    for name, start, end in periods(cfg, now.astimezone().date()):
        if start <= now < end:
            return name
    return "night"


# ---------------------------------------------------------------- selection

def selection(cfg: Config, state: dict) -> dict:
    """Effective component ids: the theme's choices with per-component overrides
    on top, and the machine's frame."""
    theme_id = state.get("theme") or cfg.default_theme
    if not theme_id:
        raise PenumbraError("no theme applied and no default_theme configured")
    cfg.prefer = None
    found = find_component(cfg, "theme", theme_id, ".toml")
    if found is None:
        raise PenumbraError(f"no theme named '{theme_id}' (looked in themes/ of every source)")
    src, path = found
    cfg.prefer = src.name  # the theme's own components win plain-id lookups
    theme = read_toml(path)
    sel = {"theme": theme_id, "source": src.name, "mode": theme.get("mode", "dark"),
           "noctalia": theme.get("noctalia", {}), "umbriel": theme.get("umbriel", {}),
           **{t: theme.get(t, {}) for t in APP_TABLES}}
    for c in THEME_COMPONENTS:
        sel[c] = state.get("overrides", {}).get(c, theme.get(c))
    sel["frame"] = state.get("frame") or cfg.frame
    if "mode" in state.get("overrides", {}):
        sel["mode"] = state["overrides"]["mode"]
    return sel


# ---------------------------------------------------------------- rendering

def render_palette(cfg: Config, spec: str | None) -> dict:
    """[theme] keys for a palette spec. Copies palette files into Noctalia's palettes/."""
    if not spec:
        return {}
    kind, _, arg = spec.partition(":")
    if kind == "builtin" and arg:
        return {"source": "builtin", "builtin": arg}
    if kind == "community" and arg:
        return {"source": "community", "community_palette": arg}
    if kind == "wallpaper":
        return {"source": "wallpaper", **({"wallpaper_scheme": arg} if arg else {})}
    path = component_path(cfg, "palette", spec, ".json")
    if path is None:
        raise PenumbraError(f"no palette named '{spec}' in palettes/")
    try:
        json.loads(path.read_text())
    except json.JSONDecodeError as e:
        raise PenumbraError(f"{path}: {e}") from e
    name = PALETTE_PREFIX + spec.replace(":", "-")
    write_atomic(NOCTALIA_PALETTES / f"{name}.json", path.read_text())
    return {"source": "custom", "custom_palette": name}


def without(data: dict, keys, what: str) -> dict:
    """data minus the machine's keys, saying which were dropped."""
    dropped = sorted(k for k in data if k in keys)
    if dropped:
        log(f"ignoring {what} {', '.join(dropped)}: set by each machine, not a theme")
    return {k: v for k, v in data.items() if k not in keys}


def bar_style(bars: dict, what: str) -> dict:
    """A bars component's look for every bar: the plain keys of its [bar]
    table. (Older files styled one named bar, [bar.<name>]; the first one
    counts.)"""
    bar = bars.get("bar", {})
    style = {k: v for k, v in bar.items() if not isinstance(v, dict)}
    named = [k for k, v in bar.items() if isinstance(v, dict)]
    first = (bar.get("order") or named or [None])[0]
    if isinstance(bar.get(first), dict):
        style = deep_merge({k: v for k, v in bar[first].items() if not isinstance(v, dict)}, style)
    return without(style, BAR_MACHINE_KEYS, f"{what} bar")


def machine_bars() -> list[str]:
    """The bars this machine shows: bar.order from Noctalia's Settings GUI if
    changed there, else from its config files (Nix's), not penumbra's own."""
    gui = read_toml(NOCTALIA_SETTINGS).get("bar", {})
    if "order" in gui:
        return list(gui["order"])
    merged: dict = {}
    for p in sorted(NOCTALIA_DIR.glob("*.toml")):
        if p != NOCTALIA_OUT:
            merged = deep_merge(merged, read_toml(p))
    bar = merged.get("bar", {})
    return list(bar.get("order") or [k for k, v in bar.items() if isinstance(v, dict)])


def without_machine_noctalia(data: dict, what: str) -> dict:
    """Noctalia settings from a theme, minus everything a machine owns."""
    out = without(data, NOCTALIA_MACHINE_TABLES, what)
    if isinstance(out.get("dock"), dict):
        out["dock"] = without(out["dock"], DOCK_MACHINE_KEYS, f"{what} dock")
    if isinstance(out.get("bar"), dict):
        bar = without(out["bar"], BAR_MACHINE_KEYS, f"{what} bar")
        for k, v in bar.items():
            if isinstance(v, dict):
                bar[k] = without(v, BAR_MACHINE_KEYS, f"{what} bar.{k}")
        out["bar"] = bar
    return out


def take_apps(data: dict, apps: dict) -> dict:
    """Move a component's app tables ([luciole], [gtk]) into apps; return the rest."""
    for t in APP_TABLES:
        if t in data:
            apps[t] = deep_merge(apps.get(t, {}), data.pop(t))
    return data


def render_frame(cfg: Config, cid: str | None, extra: dict, apps: dict) -> dict:
    data: dict = {}
    if cid:
        data, path = load_component(cfg, "frame", cid)
        take_apps(data, apps)
        inc = data.get("include", {})
        for section in (inc, inc.get("optional", {})):
            if isinstance(section, dict) and "files" in section:
                section["files"] = [resolve_include(cfg, f, path.parent) for f in section["files"]]
        data = without(data, UMBRIEL_MACHINE_TABLES, f"frame '{cid}'")
    return deep_merge(data, without(extra, UMBRIEL_MACHINE_TABLES, "theme [umbriel]"))


def resolve_include(cfg: Config, f: str, base: Path) -> str:
    if f.startswith("@effects/"):
        if cfg.umbriel_effects is None:
            raise PenumbraError("frame uses @effects/ but umbriel_effects is not configured")
        return str(cfg.umbriel_effects / f.removeprefix("@effects/"))
    p = Path(os.path.expanduser(f))
    return str(p if p.is_absolute() else (base / p).resolve())


def render(cfg: Config, sel: dict, period: str) -> tuple[dict, dict, str | None, dict]:
    """Build (noctalia, umbriel, wallpaper path, app tables) for a selection.
    App tables layer frame < font < bars < theme, then the user's Nix settings."""
    apps: dict = {t: {} for t in APP_TABLES}
    umb = render_frame(cfg, sel["frame"], sel["umbriel"], apps)
    noct: dict = {"theme": {"mode": sel["mode"], **render_palette(cfg, sel["palette"])}}
    font: dict = {}
    if sel["font"]:
        font, _ = load_component(cfg, "font", sel["font"])
        take_apps(font, apps)
    if sel["bars"]:
        # Styles this machine's own bars and dock; which exist is its business.
        bars, _ = load_component(cfg, "bars", sel["bars"])
        take_apps(bars, apps)
        what = f"bars '{sel['bars']}'"
        style, names = bar_style(bars, what), machine_bars()
        if style and names:
            noct = deep_merge(noct, {"bar": {n: style for n in names}})
        dock = without(bars.get("dock", {}), DOCK_MACHINE_KEYS, f"{what} dock")
        if dock:
            noct = deep_merge(noct, {"dock": dock})
    noct = deep_merge(noct, font)
    wall = resolve_wallpaper(cfg, sel["wallpaper"], period) if sel["wallpaper"] else None
    if wall:
        noct = deep_merge(noct, {"wallpaper": {"default": {"path": wall}}})
    noct = deep_merge(noct, without_machine_noctalia(sel["noctalia"], "theme [noctalia]"))
    for t in APP_TABLES:
        apps[t] = deep_merge(apps[t], sel.get(t, {}))
    apps["luciole"] = deep_merge(apps["luciole"], read_toml(LUCIOLE_USER))
    return noct, umb, wall, apps


def validate_rendered(noct: dict, umb: dict, apps: dict | None = None) -> list[str]:
    """Check generated files with the real programs, when they are installed."""
    errors = []
    apps = apps or {}
    for k, v in apps.get("gtk", {}).items():
        if k not in GTK_KEYS or not isinstance(v, str) or not v.strip():
            errors.append(f"gtk: unknown key or non-text value '{k}' (known: {', '.join(GTK_KEYS)})")
    with tempfile.TemporaryDirectory() as tmp:
        n = Path(tmp) / "noctalia.toml"
        n.write_text(tomli_w.dumps(noct))
        r = run(["noctalia", "config", "validate", str(n)], timeout=20)
        if r is not None and r.returncode != 0:
            errors.append("noctalia:\n" + (r.stdout + r.stderr).strip())
        u = Path(tmp) / "umbriel.toml"
        u.write_text(tomli_w.dumps(umb))
        r = run(["umbriel", "config", "validate", "-c", str(u)], timeout=20)
        if r is not None and r.returncode != 0:
            errors.append("umbriel:\n" + (r.stdout + r.stderr).strip())
        if apps.get("luciole"):
            lu = Path(tmp) / "luciole.toml"
            lu.write_text(tomli_w.dumps(luciole_config(apps["luciole"])))
            r = run(["luciole", "config", "validate", str(lu)], timeout=20)
            if r is not None and r.returncode != 0:
                errors.append("luciole:\n" + (r.stdout + r.stderr).strip())
    return errors


def luciole_config(data: dict) -> dict:
    return {"schema_version": 1, **{k: v for k, v in data.items() if k != "schema_version"}}


def apply_luciole(data: dict) -> None:
    """Write Luciole's base config (it never writes that file itself and reloads
    it live). Leaves a hand-written or Nix-managed file alone."""
    if LUCIOLE_OUT.is_symlink() or (LUCIOLE_OUT.exists() and not
                                    LUCIOLE_OUT.read_text().startswith("# Generated by penumbra")):
        if data:
            log(f"not styling Luciole: {LUCIOLE_OUT} is not penumbra's (set "
                "programs.penumbra.luciole.settings instead of programs.luciole.settings)")
        return
    write_atomic(LUCIOLE_OUT, header("luciole") + tomli_w.dumps(luciole_config(data)))


def apply_gtk(data: dict) -> None:
    """Set the desktop UI font, keeping whatever size is already chosen."""
    family = data.get("font_family")
    if not family:
        return
    key = GTK_SCHEMA_PATH + "font-name"
    r = run(["dconf", "read", key])
    m = re.search(r"\s(\d+(?:\.\d+)?)'?\s*$", r.stdout) if r and r.returncode == 0 else None
    size = m.group(1) if m else "11"
    value = f"{family} {size}"
    r = run(["dconf", "write", key, "'" + value.replace("'", "") + "'"])
    if r is None or r.returncode != 0:
        log(f"could not set the GTK font to {value}: {r.stderr.strip() if r else 'dconf missing'}")


def clean_noctalia_settings(keep_wallpaper: bool = False) -> bool:
    """Drop settings-GUI overrides of theme-owned keys so the theme shows through.
    Returns True if settings.toml was changed."""
    data = read_toml(NOCTALIA_SETTINGS)
    if not data:
        return False
    changed = False
    # The look keys of the dock and of every bar (not their layout).
    looks = [(data, "dock", DOCK_MACHINE_KEYS)]
    if isinstance(data.get("bar"), dict):
        looks += [(data["bar"], k, BAR_MACHINE_KEYS) for k, v in data["bar"].items() if isinstance(v, dict)]
    for parent, table, machine in looks:
        if not isinstance(parent.get(table), dict):
            continue
        keep = {k: v for k, v in parent[table].items() if k in machine or isinstance(v, dict)}
        if keep != parent[table]:
            changed = True
            parent[table] = keep
        if not parent[table]:
            del parent[table]
    if data.get("bar") == {}:
        del data["bar"]
    for table, keys in NOCTALIA_OWNED.items():
        if table not in data:
            continue
        for k in keys:
            if k in data[table]:
                del data[table][k]
                changed = True
        if not data[table]:
            del data[table]
    if not keep_wallpaper and "default" in data.get("wallpaper", {}):
        del data["wallpaper"]["default"]
        if not data["wallpaper"]:
            del data["wallpaper"]
        changed = True
    if changed:
        write_atomic(NOCTALIA_SETTINGS, tomli_w.dumps(data))
    return changed


def set_wallpaper_live(path: str) -> None:
    if os.environ.get("WAYLAND_DISPLAY"):
        run(["noctalia", "msg", "wallpaper-set", path], timeout=5)


def hand_over_widgets() -> None:
    """Older versions wrote the desktop widgets into penumbra.toml. Give them to
    Noctalia's own settings once, so they stay where they are and its edit
    mode (Mod+Shift+D) keeps what is changed there."""
    old = read_toml(NOCTALIA_OUT).get("desktop_widgets")
    data = read_toml(NOCTALIA_SETTINGS)
    if not old or "desktop_widgets" in data:
        return
    data["desktop_widgets"] = old
    write_atomic(NOCTALIA_SETTINGS, tomli_w.dumps(data))
    log("desktop widgets handed over to Noctalia's settings (edit them with its edit mode)")


def apply_selection(cfg: Config, state: dict, *, check: bool = True) -> dict:
    sel = selection(cfg, state)
    period = current_period(cfg)
    noct, umb, wall, apps = render(cfg, sel, period)
    if check:
        errors = validate_rendered(noct, umb, apps)
        if errors:
            raise PenumbraError("generated config is invalid, nothing changed:\n" + "\n".join(errors))
    hand_over_widgets()
    clean_noctalia_settings()
    write_atomic(NOCTALIA_OUT, header("noctalia") + tomli_w.dumps(noct))
    write_atomic(UMBRIEL_OUT, header("umbriel") + tomli_w.dumps(umb))
    apply_luciole(apps["luciole"])
    apply_gtk(apps["gtk"])
    if os.environ.get("WAYLAND_DISPLAY"):
        # A running Noctalia can save its old in-memory state back over the
        # cleanup while it reloads; clean again once it has settled.
        time.sleep(1.0)
        if clean_noctalia_settings(keep_wallpaper=True):
            run(["noctalia", "msg", "config-reload"], timeout=5)
    if wall:
        set_wallpaper_live(wall)
    state["last_wallpaper"] = wall or ""
    state["period"] = period
    save_state(state)
    return sel


# ---------------------------------------------------------------- commands

def cmd_apply(cfg: Config, args) -> None:
    if not component_path(cfg, "theme", args.theme, ".toml"):
        raise PenumbraError(f"no theme named '{args.theme}'. Try `penumbra list themes`.")
    state = load_state()
    state["theme"] = args.theme
    state["overrides"] = {}
    apply_selection(cfg, state, check=not args.no_check)
    log(f"applied theme '{args.theme}'")


def cmd_set(cfg: Config, args) -> None:
    kind, value = args.component, args.id
    if kind == "mode":
        if value not in ("dark", "light", "auto"):
            raise PenumbraError("mode is dark, light or auto")
    elif value not in ("none", "") and not value.startswith(("builtin:", "community:", "wallpaper:", "color:", "/", "~")):
        if kind_missing(cfg, kind, value):
            raise PenumbraError(f"no {kind} named '{value}'. Try `penumbra list {PLURAL[kind]}`.")
    state = load_state()
    if kind == "frame":  # the machine's choice: kept across theme changes
        state["frame"] = "" if value == "none" else value
    else:
        state.setdefault("overrides", {})[kind] = "" if value == "none" else value
    apply_selection(cfg, state, check=not args.no_check)
    log(f"{kind} set to '{value}'")


def cmd_reset(cfg: Config, args) -> None:
    state = load_state()
    if args.component == "frame":  # back to the frame set in Nix
        state.pop("frame", None)
    elif args.component:
        state.get("overrides", {}).pop(args.component, None)
    else:
        state["overrides"] = {}
    apply_selection(cfg, state)


def cmd_refresh(cfg: Config, args) -> None:
    """Re-render the current selection (login, after a repo update or a rebuild)."""
    state = load_state()
    try:
        apply_selection(cfg, state, check=not args.no_check)
    except PenumbraError as e:
        if state.get("theme") and state.get("theme") != cfg.default_theme and cfg.default_theme:
            log(f"{e}; falling back to default theme '{cfg.default_theme}'")
            state["theme"], state["overrides"] = cfg.default_theme, {}
            apply_selection(cfg, state, check=not args.no_check)
        else:
            raise


def cmd_tick(cfg: Config, args) -> None:
    """Swap to the right day/evening/night image when the period changes."""
    state = load_state()
    try:
        sel = selection(cfg, state)
    except PenumbraError:
        return
    if not sel["wallpaper"]:
        return
    if not NOCTALIA_OUT.exists():  # never rendered: do the full thing
        apply_selection(cfg, state)
        return
    period = current_period(cfg)
    want = resolve_wallpaper(cfg, sel["wallpaper"], period)
    last = state.get("last_wallpaper", "")
    # A wallpaper picked by hand in Noctalia lands in settings.toml; leave it
    # alone until the next theme change.
    picked = read_toml(NOCTALIA_SETTINGS).get("wallpaper", {}).get("default", {}).get("path")
    if picked and os.path.expanduser(picked) != last and not args.force:
        return
    if want == last and not args.force:
        return
    noct = read_toml(NOCTALIA_OUT)
    noct = deep_merge(noct, {"wallpaper": {"default": {"path": want}}})
    write_atomic(NOCTALIA_OUT, header("noctalia") + tomli_w.dumps(noct))
    set_wallpaper_live(want)
    state["last_wallpaper"], state["period"] = want, period
    save_state(state)
    log(f"{period}: {Path(want).name}" if not want.startswith("color:") else f"{period}: {want}")


def update_source(src: Source, force: bool) -> bool:
    """Clone or fast-forward one git source. Returns True if its contents changed."""
    d = src.path
    if not (d / ".git").exists():
        if not src.url:
            return False  # a Nix store path or a plain folder: nothing to pull
        if d.exists() and any(d.iterdir()):
            raise PenumbraError(f"{src.name}: {d} exists but is not a git checkout")
        d.parent.mkdir(parents=True, exist_ok=True)
        r = run(["git", "clone", "--depth", "1", src.url, str(d)], timeout=1800)
        if r is None or r.returncode != 0:
            raise PenumbraError(f"{src.name}: git clone failed: {r.stderr.strip() if r else 'git missing'}")
        log(f"{src.name}: cloned {src.url}")
        return True
    if not (src.auto_update or force):
        return False
    head = run(["git", "-C", str(d), "rev-parse", "HEAD"])
    r = run(["git", "-C", str(d), "pull", "--ff-only", "--quiet"], timeout=1800)
    if r is None or r.returncode != 0:
        raise PenumbraError(f"{src.name}: git pull failed: {r.stderr.strip() if r else 'git missing'}")
    return run(["git", "-C", str(d), "rev-parse", "HEAD"]).stdout != head.stdout


def cmd_update(cfg: Config, args) -> None:
    """Clone or fast-forward git sources, then re-render if anything changed."""
    targets = [cfg.source(args.source)] if args.source else cfg.sources[1:]
    changed, errors = False, []
    for src in targets:
        try:
            changed |= update_source(src, args.force)
        except PenumbraError as e:  # one broken source shouldn't block the others
            errors.append(str(e))
    if changed and (load_state().get("theme") or cfg.default_theme):
        cmd_refresh(cfg, argparse.Namespace(no_check=False))
    if errors:
        raise PenumbraError("\n".join(errors))


LIST_KINDS = {"themes": "theme", "palettes": "palette", "frames": "frame", "wallpapers": "wallpaper",
              "bars": "bars", "fonts": "font"}


def source_items(cfg: Config) -> list[dict]:
    items = []
    for src in cfg.sources:
        m = src.manifest()
        items.append({"name": src.name, "title": m.get("name", src.name),
                      "description": m.get("description", ""), "path": str(src.path),
                      "url": src.url or "", "exists": src.path.is_dir(),
                      "writable": src.writable, "auto_update": src.auto_update})
    return items


def list_items(cfg: Config, kind: str, period: str) -> list[dict]:
    """JSON entries for one kind. `ref` (source:id) always means the same file."""
    items = []
    for e in list_entries(cfg, kind):
        i = e["id"]
        bare = i.partition(":")[2] if e["shadowed"] else i
        item = {"id": i, "ref": f"{e['source']}:{bare}", "source": e["source"], "shadowed": e["shadowed"]}
        if kind == "wallpaper":
            item["name"] = Path(bare).name.replace("_", " ").capitalize()
            item["variants"] = sorted(wallpaper_sets(cfg)[i])
            item["preview"] = resolve_wallpaper(cfg, i, period)
        else:
            meta = component_meta(cfg, kind, i)
            item["name"] = meta.get("name", i)
            item["description"] = meta.get("description", "")
            if kind == "theme" and meta.get("wallpaper"):
                try:
                    item["preview"] = resolve_wallpaper(cfg, meta["wallpaper"], period)
                except PenumbraError:
                    pass
        items.append(item)
    if kind == "palette":
        items += [{"id": f"builtin:{b}", "ref": f"builtin:{b}", "source": "noctalia",
                   "shadowed": False, "name": b, "description": "Built into Noctalia"}
                  for b in BUILTIN_PALETTES]
    return items


def current_info(cfg: Config, state: dict) -> dict:
    sel = selection(cfg, state)
    return {"theme": sel["theme"], "source": sel["source"], "mode": sel["mode"],
            **{c: sel[c] for c in COMPONENTS},
            "overridden": sorted(state.get("overrides", {})),
            "frame_changed": "frame" in state,  # by `set frame`, over the Nix one
            "period": current_period(cfg),
            "wallpaper_file": state.get("last_wallpaper", "")}


def cmd_list(cfg: Config, args) -> None:
    if args.kind == "sources":
        items = source_items(cfg)
        if args.json:
            print(json.dumps(items, indent=2))
        else:
            for it in items:
                print(f"{it['name']:12} {it['path']}" + (f"  ({it['url']})" if it["url"] else ""))
        return
    state = load_state()
    try:  # shadowing follows the current theme, so ids mean what `set` would pick
        selection(cfg, state)
    except PenumbraError:
        cfg.prefer = None
    period = current_period(cfg)
    if args.kind == "all":  # everything a picker needs, in one call
        out: dict = {"sources": source_items(cfg)}
        try:
            out["current"] = current_info(cfg, state)
        except PenumbraError as e:
            out["current"], out["error"] = {}, str(e)
        prefer = cfg.prefer
        for plural, kind in LIST_KINDS.items():
            cfg.prefer = prefer
            out[plural] = list_items(cfg, kind, period)
        print(json.dumps(out, indent=2))
        return
    kind = LIST_KINDS[args.kind]
    if args.json:
        print(json.dumps(list_items(cfg, kind, period), indent=2))
    else:
        print("\n".join(e["id"] + (f"  ({e['source']})" if len(cfg.sources) > 2 else "")
                        for e in list_entries(cfg, kind)))


def cmd_current(cfg: Config, args) -> None:
    out = current_info(cfg, load_state())
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        for k, v in out.items():
            print(f"{k:15} {v}")


def cmd_sun(cfg: Config, args) -> None:
    coords = coordinates(cfg)
    src = "noctalia" if coords and NOCTALIA_LOCATION.exists() else ("fallback" if coords else "none: fixed times")
    print(f"location  {coords} ({src})")
    today = dt.datetime.now().astimezone().date()
    for name, start, end in periods(cfg, today):
        print(f"{name:8}  {start.astimezone():%H:%M} - {end.astimezone():%H:%M}")
    print(f"now       {current_period(cfg)}")


def cmd_validate(cfg: Config, args) -> None:
    """Check every theme renders; run the real validators where installed."""
    problems, notes = [], []
    for t in list_ids(cfg, "theme"):
        try:
            theme = component_meta(cfg, "theme", t)
            notes += [f"theme {t}: '{k}' is no longer part of a theme (the machine picks it)"
                      for k in RETIRED_THEME_KEYS if k in theme]
            sel = selection(cfg, {"theme": t})
            for c in COMPONENTS:
                v = sel[c]
                if v and not str(v).startswith(("builtin:", "community:", "wallpaper:", "color:")) and kind_missing(cfg, c, v):
                    problems.append(f"theme {t}: {c} '{v}' not found")
            noct, umb, _, apps = render(cfg, sel, "day")
            for e in validate_rendered(noct, umb, apps):
                problems.append(f"theme {t}: {e}")
        except PenumbraError as e:
            problems.append(f"theme {t}: {e}")
    for c in ("frame", "bars", "font"):
        for i in list_ids(cfg, c):
            try:
                load_component(cfg, c, i)
            except PenumbraError as e:
                problems.append(f"{c} {i}: {e}")
    if notes:
        print("\n".join(notes))
    if problems:
        print("\n".join(problems))
        sys.exit(1)
    print(f"ok: {len(list_ids(cfg, 'theme'))} themes")


def kind_missing(cfg: Config, kind: str, cid: str) -> bool:
    if kind == "wallpaper":
        return cid not in wallpaper_sets(cfg) and not cid.startswith(("/", "~"))
    return find_component(cfg, kind, cid, ".json" if kind == "palette" else ".toml") is None


def cmd_capture(cfg: Config, args) -> None:
    """Save the current selection (with any `set` changes) as a new theme."""
    target = cfg.source(args.to or cfg.capture_to)
    if not target.writable:
        raise PenumbraError(f"source '{target.name}' is read-only ({target.path}); "
                            "capture into 'local' or a git checkout")
    state = load_state()
    sel = selection(cfg, state)
    theme = {"name": args.name, "mode": sel["mode"]}
    theme.update({c: sel[c] for c in THEME_COMPONENTS if sel[c]})
    if sel["noctalia"]:
        theme["noctalia"] = sel["noctalia"]
    for t in APP_TABLES:
        if sel.get(t):
            theme[t] = sel[t]
    if sel["umbriel"]:
        theme["umbriel"] = sel["umbriel"]
    path = target.path / "themes" / f"{args.name}.toml"
    write_atomic(path, tomli_w.dumps(theme))
    state["theme"], state["overrides"] = args.name, {}
    apply_selection(cfg, state)
    log(f"saved {path}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="penumbra", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("apply", help="switch to a theme (clears per-component changes, keeps the frame)")
    a.add_argument("theme")
    a.add_argument("--no-check", action="store_true", help="skip validating the generated config")

    s = sub.add_parser("set", help="change one component of the current theme, or this machine's frame")
    s.add_argument("component", choices=(*COMPONENTS, "mode"))
    s.add_argument("id", help="component id, or 'none'")
    s.add_argument("--no-check", action="store_true")

    r = sub.add_parser("reset", help="drop per-component changes")
    r.add_argument("component", nargs="?", choices=(*COMPONENTS, "mode"))

    f = sub.add_parser("refresh", help="re-render the current selection")
    f.add_argument("--no-check", action="store_true")

    t = sub.add_parser("tick", help="update the day/evening/night wallpaper")
    t.add_argument("--force", action="store_true", help="also replace a hand-picked wallpaper")

    u = sub.add_parser("update", help="clone or pull the git sources")
    u.add_argument("source", nargs="?", help="only this source")
    u.add_argument("--force", action="store_true", help="pull even when auto_update is off")

    ls = sub.add_parser("list", help="list themes or components")
    ls.add_argument("kind", nargs="?", default="themes",
                    choices=(*LIST_KINDS, "sources", "all"))
    ls.add_argument("--json", action="store_true")

    c = sub.add_parser("current", help="show what is applied")
    c.add_argument("--json", action="store_true")

    sub.add_parser("sun", help="show today's sunrise/sunset periods")
    sub.add_parser("validate", help="check every theme in the repo")

    cap = sub.add_parser("capture", help="save the current look as a new theme")
    cap.add_argument("what", choices=("theme",))
    cap.add_argument("name")
    cap.add_argument("--to", metavar="SOURCE", help="source to save into (default: capture_to, else local)")

    args = p.parse_args(argv)
    try:
        cfg = load_config()
        globals()[f"cmd_{args.cmd}"](cfg, args)
    except PenumbraError as e:
        log(str(e))
        sys.exit(1)


if __name__ == "__main__":
    main()
