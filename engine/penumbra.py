#!/usr/bin/env python3
"""penumbra: switch Umbriel + Noctalia themes at runtime.

A theme picks one of each component from the themes repo:

    palette    Noctalia palette (palettes/<id>.json, or builtin:/community:/wallpaper:)
    frame      Umbriel window look: borders, title bars, blur, animations (frames/<id>.toml)
    wallpaper  an image in walls/, or a day/evening/night set (walls/<id>_<variant>.*)
    widgets    desktop widgets placed as fractions of the screen (widgets/<id>.toml)
    bars       Noctalia bars and dock (bars/<id>.toml)
    font       the shell font (fonts/<id>.toml)

penumbra renders the selection into two files that the Nix-managed configs load
on top of their base settings, and both programs reload them live:

    ~/.config/noctalia/penumbra.toml   (sorts after config.toml, so it wins)
    ~/.config/umbriel/penumbra.toml    (an optional include of config.toml)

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

COMPONENTS = ("palette", "frame", "wallpaper", "widgets", "bars", "font")
COMPONENT_DIRS = {"palette": "palettes", "frame": "frames", "wallpaper": "walls",
                  "widgets": "widgets", "bars": "bars", "font": "fonts", "theme": "themes"}
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".jxl", ".avif", ".gif", ".bmp", ".heic")
VARIANTS = ("day", "evening", "night")
# Which image each period shows, best first. Morning uses the evening image.
PERIOD_PREFERENCE = {
    "morning": ("evening", "day", "night"),
    "day": ("day", "evening", "night"),
    "evening": ("evening", "day", "night"),
    "night": ("night", "evening", "day"),
}
# Noctalia settings a theme owns (None = the whole table). Settings-GUI edits
# to these are cleared from settings.toml when a theme is applied, or they
# would win over it. Other [theme] keys, such as templates, are left alone.
NOCTALIA_OWNED = {
    "theme": ("mode", "shell_mode", "source", "builtin", "community_palette",
              "custom_palette", "wallpaper_scheme", "pure_black_dark"),
    "bar": None,
    "dock": None,
    "desktop_widgets": None,
    "shell": ("font_family",),
}
# ...except these, which belong to the person rather than the look.
NOCTALIA_KEEP = {"dock": ("pinned",)}
# Widget sizes in theme files are logical pixels on this reference screen.
REF_W, REF_H = 1920.0, 1080.0
PALETTE_PREFIX = "penumbra-"
PLURAL = {"palette": "palettes", "frame": "frames", "wallpaper": "wallpapers",
          "widgets": "widgets", "bars": "bars", "font": "fonts", "theme": "themes"}
# Noctalia's current widget placement format. Writing it (with the screen size
# the layout was placed on) stops Noctalia migrating or remapping the widgets,
# which it would save to settings.toml, where they'd win over every theme.
WIDGET_SCHEMA = 2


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

class Config:
    def __init__(self, data: dict):
        self.themes_dir = Path(os.path.expanduser(
            data.get("themes_dir") or XDG_DATA / "penumbra/themes"))
        self.local_dir = Path(os.path.expanduser(
            data.get("local_dir") or XDG_DATA / "penumbra/local"))
        self.repo_url: str | None = data.get("repo_url")
        self.auto_update: bool = data.get("auto_update", True)
        self.capture_to_repo: bool = data.get("capture_to_repo", False)
        self.default_theme: str | None = data.get("default_theme")
        effects = data.get("umbriel_effects")
        self.umbriel_effects = Path(effects) if effects else None
        mon = data.get("monitor", {})
        self.monitor_name: str | None = mon.get("name")
        self.monitor_size = (float(mon.get("width", REF_W)), float(mon.get("height", REF_H)))
        sun = data.get("sun", {})
        self.window_minutes = float(sun.get("window_minutes", 90))
        self.offset_minutes = float(sun.get("offset_minutes", 0))
        self.fallback_lat = sun.get("fallback_latitude")
        self.fallback_lon = sun.get("fallback_longitude")

    @property
    def search_dirs(self) -> list[Path]:
        """Local captures shadow repo components with the same id."""
        return [self.local_dir, self.themes_dir]


def load_config() -> Config:
    return Config(read_toml(CONFIG_FILE))


def load_state() -> dict:
    return read_toml(STATE_FILE)


def save_state(state: dict) -> None:
    write_atomic(STATE_FILE, tomli_w.dumps(state))


# ---------------------------------------------------------------- component lookup

def component_path(cfg: Config, kind: str, cid: str, ext: str) -> Path | None:
    for base in cfg.search_dirs:
        p = base / COMPONENT_DIRS[kind] / f"{cid}{ext}"
        if p.is_file():
            return p
    return None


def list_ids(cfg: Config, kind: str) -> list[str]:
    if kind == "wallpaper":
        return sorted(wallpaper_sets(cfg))
    ext = ".json" if kind == "palette" else ".toml"
    ids: set[str] = set()
    for base in cfg.search_dirs:
        d = base / COMPONENT_DIRS[kind]
        if d.is_dir():
            ids.update(p.stem for p in d.glob(f"*{ext}"))
    return sorted(ids)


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

def wallpaper_sets(cfg: Config) -> dict[str, dict[str, Path]]:
    """Map wallpaper id -> {variant: path}; a plain image has the single variant 'static'."""
    sets: dict[str, dict[str, Path]] = {}
    for base in reversed(cfg.search_dirs):  # local overrides repo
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


def sun_times(cfg: Config, day: dt.date) -> tuple[dt.datetime, dt.datetime] | None:
    coords = coordinates(cfg)
    if coords is None:
        return None
    from astral import Observer
    from astral.sun import sunrise, sunset
    obs = Observer(latitude=coords[0], longitude=coords[1])
    try:
        return (sunrise(obs, date=day, tzinfo=dt.timezone.utc),
                sunset(obs, date=day, tzinfo=dt.timezone.utc))
    except ValueError:  # polar day/night
        return None


def periods(cfg: Config, day: dt.date) -> list[tuple[str, dt.datetime, dt.datetime]]:
    """(period, start, end) in UTC for a local calendar day."""
    local = dt.datetime.now().astimezone().tzinfo
    times = sun_times(cfg, day)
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
    """Effective component ids: the theme's choices with per-component overrides on top."""
    theme_id = state.get("theme") or cfg.default_theme
    if not theme_id:
        raise PenumbraError("no theme applied and no default_theme configured")
    path = component_path(cfg, "theme", theme_id, ".toml")
    if path is None:
        raise PenumbraError(f"no theme named '{theme_id}' (looked in themes/)")
    theme = read_toml(path)
    sel = {"theme": theme_id, "mode": theme.get("mode", "dark"),
           "noctalia": theme.get("noctalia", {}), "umbriel": theme.get("umbriel", {})}
    for c in COMPONENTS:
        sel[c] = state.get("overrides", {}).get(c, theme.get(c))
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
    write_atomic(NOCTALIA_PALETTES / f"{PALETTE_PREFIX}{spec}.json", path.read_text())
    return {"source": "custom", "custom_palette": f"{PALETTE_PREFIX}{spec}"}


def umbriel_outputs() -> list[dict]:
    r = run(["umbriel", "outputs", "--json"], timeout=3)
    if r is None or r.returncode != 0:
        return []
    try:
        data = json.loads(r.stdout)
    except json.JSONDecodeError:
        return []
    return data.get("outputs", []) if isinstance(data, dict) else data


def _size(v) -> tuple[float, float] | None:
    if isinstance(v, dict) and "width" in v:
        return float(v["width"]), float(v["height"])
    if isinstance(v, (list, tuple)) and len(v) == 2:
        return float(v[0]), float(v[1])
    return None


def widget_output(cfg: Config) -> tuple[str | None, float, float]:
    """The output desktop widgets go on, and its logical size."""
    outs = [o for o in umbriel_outputs() if o.get("enabled", True) and _size(o.get("logical_size"))]
    pick = next((o for o in outs if o.get("name") == cfg.monitor_name), None)
    pick = pick or next((o for o in outs if o.get("focused")), None) or (outs[0] if outs else None)
    if pick:
        w, h = _size(pick["logical_size"])
        if w > 0 and h > 0:
            return pick.get("name"), w, h
    return (cfg.monitor_name, *cfg.monitor_size)


def render_widgets(cfg: Config, cid: str | None) -> dict:
    if not cid:
        return {"desktop_widgets": {"enabled": False}}
    data, _ = load_component(cfg, "widgets", cid)
    name, w, h = widget_output(cfg)
    s = min(w / REF_W, h / REF_H)
    order, table = [], {}
    for i, wd in enumerate(data.get("widget", [])):
        wid = wd.get("id") or f"{wd['type']}_{i}"
        out = {"type": wd["type"],
               "cx": round(float(wd.get("x", 0.5)) * w, 1),
               "cy": round(float(wd.get("y", 0.5)) * h, 1),
               "box_width": round(float(wd.get("width", 300)) * s, 1),
               "box_height": round(float(wd.get("height", 200)) * s, 1),
               "placement_width": w,
               "placement_height": h,
               "rotation": float(wd.get("rotation", 0.0))}
        if name:
            out["output"] = name
        for k, v in wd.items():  # pass through anything else Noctalia knows
            if k not in ("id", "type", "x", "y", "width", "height", "rotation"):
                out[k] = v
        order.append(wid)
        table[wid] = out
    return {"desktop_widgets": {"enabled": True, "schema_version": WIDGET_SCHEMA,
                                "widget_order": order, "widget": table}}


def render_frame(cfg: Config, cid: str | None, extra: dict) -> dict:
    data: dict = {}
    if cid:
        data, path = load_component(cfg, "frame", cid)
        inc = data.get("include", {})
        for section in (inc, inc.get("optional", {})):
            if isinstance(section, dict) and "files" in section:
                section["files"] = [resolve_include(cfg, f, path.parent) for f in section["files"]]
    return deep_merge(data, extra)


def resolve_include(cfg: Config, f: str, base: Path) -> str:
    if f.startswith("@effects/"):
        if cfg.umbriel_effects is None:
            raise PenumbraError("frame uses @effects/ but umbriel_effects is not configured")
        return str(cfg.umbriel_effects / f.removeprefix("@effects/"))
    p = Path(os.path.expanduser(f))
    return str(p if p.is_absolute() else (base / p).resolve())


def render(cfg: Config, sel: dict, period: str) -> tuple[dict, dict, str | None]:
    """Build (noctalia, umbriel, wallpaper path) for a selection."""
    noct: dict = {"theme": {"mode": sel["mode"], **render_palette(cfg, sel["palette"])}}
    if sel["bars"]:
        bars, _ = load_component(cfg, "bars", sel["bars"])
        noct = deep_merge(noct, bars)
    else:  # no bar at all (Noctalia would otherwise show its default one)
        noct = deep_merge(noct, {"bar": {"order": []}})
    noct = deep_merge(noct, render_widgets(cfg, sel["widgets"]))
    if sel["font"]:
        font, _ = load_component(cfg, "font", sel["font"])
        noct = deep_merge(noct, font)
    wall = resolve_wallpaper(cfg, sel["wallpaper"], period) if sel["wallpaper"] else None
    if wall:
        noct = deep_merge(noct, {"wallpaper": {"default": {"path": wall}}})
    noct = deep_merge(noct, sel["noctalia"])
    umb = render_frame(cfg, sel["frame"], sel["umbriel"])
    return noct, umb, wall


def validate_rendered(noct: dict, umb: dict) -> list[str]:
    """Check generated files with the real programs, when they are installed."""
    errors = []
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
    return errors


def clean_noctalia_settings(keep_wallpaper: bool = False) -> bool:
    """Drop settings-GUI overrides of theme-owned keys so the theme shows through.
    Returns True if settings.toml was changed."""
    data = read_toml(NOCTALIA_SETTINGS)
    if not data:
        return False
    changed = False
    for table, keys in NOCTALIA_OWNED.items():
        if table not in data:
            continue
        if keys is None:
            keep = {k: v for k, v in data[table].items() if k in NOCTALIA_KEEP.get(table, ())}
            if keep != data[table]:
                changed = True
            if keep:
                data[table] = keep
            else:
                del data[table]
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


def apply_selection(cfg: Config, state: dict, *, check: bool = True) -> dict:
    sel = selection(cfg, state)
    period = current_period(cfg)
    noct, umb, wall = render(cfg, sel, period)
    if check:
        errors = validate_rendered(noct, umb)
        if errors:
            raise PenumbraError("generated config is invalid, nothing changed:\n" + "\n".join(errors))
    clean_noctalia_settings()
    write_atomic(NOCTALIA_OUT, header("noctalia") + tomli_w.dumps(noct))
    write_atomic(UMBRIEL_OUT, header("umbriel") + tomli_w.dumps(umb))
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
        if value not in list_ids(cfg, kind):
            raise PenumbraError(f"no {kind} named '{value}'. Try `penumbra list {PLURAL[kind]}`.")
    state = load_state()
    state.setdefault("overrides", {})[kind] = "" if value == "none" else value
    apply_selection(cfg, state, check=not args.no_check)
    log(f"{kind} set to '{value}'")


def cmd_reset(cfg: Config, args) -> None:
    state = load_state()
    if args.component:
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


def cmd_update(cfg: Config, args) -> None:
    """Clone or fast-forward the themes repo, then re-render if anything changed."""
    d = cfg.themes_dir
    if not (d / ".git").exists():
        if not cfg.repo_url:
            raise PenumbraError(f"{d} is not a git checkout and no repo_url is set")
        d.parent.mkdir(parents=True, exist_ok=True)
        r = run(["git", "clone", "--depth", "1", cfg.repo_url, str(d)], timeout=1800)
        if r is None or r.returncode != 0:
            raise PenumbraError(f"git clone failed: {r.stderr.strip() if r else 'git missing'}")
        log(f"cloned {cfg.repo_url}")
        changed = True
    elif cfg.auto_update or args.force:
        head = run(["git", "-C", str(d), "rev-parse", "HEAD"])
        r = run(["git", "-C", str(d), "pull", "--ff-only", "--quiet"], timeout=1800)
        if r is None or r.returncode != 0:
            raise PenumbraError(f"git pull failed: {r.stderr.strip() if r else 'git missing'}")
        changed = run(["git", "-C", str(d), "rev-parse", "HEAD"]).stdout != head.stdout
    else:
        changed = False
    if changed and (load_state().get("theme") or cfg.default_theme):
        cmd_refresh(cfg, argparse.Namespace(no_check=False))


def cmd_list(cfg: Config, args) -> None:
    kind = {"themes": "theme", "palettes": "palette", "frames": "frame",
            "wallpapers": "wallpaper", "fonts": "font"}.get(args.kind, args.kind)
    if kind == "theme":
        ids = list_ids(cfg, "theme")
    else:
        ids = list_ids(cfg, kind)
    if args.json:
        period = current_period(cfg)
        items = []
        for i in ids:
            item = {"id": i}
            if kind == "wallpaper":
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
        print(json.dumps(items, indent=2))
    else:
        print("\n".join(ids))


def cmd_current(cfg: Config, args) -> None:
    state = load_state()
    sel = selection(cfg, state)
    out = {"theme": sel["theme"], "mode": sel["mode"],
           **{c: sel[c] for c in COMPONENTS},
           "overridden": sorted(state.get("overrides", {})),
           "period": current_period(cfg),
           "wallpaper_file": state.get("last_wallpaper", "")}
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
    problems = []
    for t in list_ids(cfg, "theme"):
        try:
            sel = selection(cfg, {"theme": t})
            for c in COMPONENTS:
                v = sel[c]
                if v and not str(v).startswith(("builtin:", "community:", "wallpaper:", "color:")) and kind_missing(cfg, c, v):
                    problems.append(f"theme {t}: {c} '{v}' not found")
            noct, umb, _ = render(cfg, sel, "day")
            for e in validate_rendered(noct, umb):
                problems.append(f"theme {t}: {e}")
        except PenumbraError as e:
            problems.append(f"theme {t}: {e}")
    for c in ("frame", "bars", "widgets", "font"):
        for i in list_ids(cfg, c):
            try:
                load_component(cfg, c, i)
            except PenumbraError as e:
                problems.append(f"{c} {i}: {e}")
    if problems:
        print("\n".join(problems))
        sys.exit(1)
    print(f"ok: {len(list_ids(cfg, 'theme'))} themes")


def kind_missing(cfg: Config, kind: str, cid: str) -> bool:
    if kind == "wallpaper":
        return cid not in wallpaper_sets(cfg) and not cid.startswith(("/", "~"))
    return cid not in list_ids(cfg, kind)


def cmd_capture(cfg: Config, args) -> None:
    """Save the live widget layout, or the whole current selection, as a new component."""
    base = cfg.themes_dir if (args.repo or cfg.capture_to_repo) else cfg.local_dir
    state = load_state()
    if args.what == "widgets":
        dw = deep_merge(read_toml(NOCTALIA_OUT).get("desktop_widgets", {}),
                        read_toml(NOCTALIA_SETTINGS).get("desktop_widgets", {}))
        _, w, h = widget_output(cfg)
        s = min(w / REF_W, h / REF_H)
        widgets = []
        table = dw.get("widget", {})
        for wid in dw.get("widget_order", list(table)):
            wd = table.get(wid)
            if not wd:
                continue
            out = {"id": wid, "type": wd["type"],
                   "x": round(wd.get("cx", w / 2) / w, 4), "y": round(wd.get("cy", h / 2) / h, 4),
                   "width": round(wd.get("box_width", 300) / s), "height": round(wd.get("box_height", 200) / s)}
            for k, v in wd.items():
                if k not in ("type", "cx", "cy", "box_width", "box_height", "output",
                             "placement_width", "placement_height"):
                    out[k] = v
            widgets.append(out)
        path = base / "widgets" / f"{args.name}.toml"
        write_atomic(path, tomli_w.dumps({"penumbra": {"name": args.name}, "widget": widgets}))
        state.setdefault("overrides", {})["widgets"] = args.name
        apply_selection(cfg, state)
    elif args.what == "theme":
        sel = selection(cfg, state)
        theme = {"name": args.name, "mode": sel["mode"]}
        theme.update({c: sel[c] for c in COMPONENTS if sel[c]})
        if sel["noctalia"]:
            theme["noctalia"] = sel["noctalia"]
        if sel["umbriel"]:
            theme["umbriel"] = sel["umbriel"]
        path = base / "themes" / f"{args.name}.toml"
        write_atomic(path, tomli_w.dumps(theme))
        state["theme"], state["overrides"] = args.name, {}
        apply_selection(cfg, state)
    log(f"saved {path}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="penumbra", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("apply", help="switch to a theme (clears per-component changes)")
    a.add_argument("theme")
    a.add_argument("--no-check", action="store_true", help="skip validating the generated config")

    s = sub.add_parser("set", help="change one component of the current theme")
    s.add_argument("component", choices=(*COMPONENTS, "mode"))
    s.add_argument("id", help="component id, or 'none'")
    s.add_argument("--no-check", action="store_true")

    r = sub.add_parser("reset", help="drop per-component changes")
    r.add_argument("component", nargs="?", choices=(*COMPONENTS, "mode"))

    f = sub.add_parser("refresh", help="re-render the current selection")
    f.add_argument("--no-check", action="store_true")

    t = sub.add_parser("tick", help="update the day/evening/night wallpaper")
    t.add_argument("--force", action="store_true", help="also replace a hand-picked wallpaper")

    u = sub.add_parser("update", help="clone or pull the themes repo")
    u.add_argument("--force", action="store_true", help="pull even when auto_update is off")

    ls = sub.add_parser("list", help="list themes or components")
    ls.add_argument("kind", nargs="?", default="themes",
                    choices=("themes", "palettes", "frames", "wallpapers", "widgets", "bars", "fonts"))
    ls.add_argument("--json", action="store_true")

    c = sub.add_parser("current", help="show what is applied")
    c.add_argument("--json", action="store_true")

    sub.add_parser("sun", help="show today's sunrise/sunset periods")
    sub.add_parser("validate", help="check every theme in the repo")

    cap = sub.add_parser("capture", help="save the live setup as a new component")
    cap.add_argument("what", choices=("widgets", "theme"))
    cap.add_argument("name")
    cap.add_argument("--repo", action="store_true", help="write into the themes repo, not the local folder")

    args = p.parse_args(argv)
    cfg = load_config()
    try:
        globals()[f"cmd_{args.cmd}"](cfg, args)
    except PenumbraError as e:
        log(str(e))
        sys.exit(1)


if __name__ == "__main__":
    main()
