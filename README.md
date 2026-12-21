# Penumbra

Penumbra is a runtime theme switcher for [Umbriel](https://github.com/noctalia-dev/umbriel) and [Noctalia](https://github.com/noctalia-dev/noctalia) on NixOS.

Instead of hardcoding your desktop look into Nix and rebuilding every time you want a change, Penumbra splits your setup in two:

- **This flake** provides the engine: the `penumbra` CLI, a Noctalia theme-picker plugin, and NixOS / Home Manager modules that wire Umbriel, Noctalia, the login greeter, and app recoloring together.
- **Theme sources** (like [brittfred-themes](https://github.com/alfredricker/brittfred-themes)) hold only data—themes, color palettes, window frames, bar and dock styles, fonts, and wallpapers. Penumbra reads them at runtime, so sharing updates across machines is just a `git push`.

A **theme is only a look**: colors, light/dark, wallpaper, font, and how the bars and dock look. Everything about how a machine *works* stays with that machine and never changes with the theme: its window frame (`programs.penumbra.frame`), whether windows tile, scroll or float (Umbriel's `layout`), which bars exist and what is on them, whether the dock shows or hides, and its desktop widgets (Noctalia's edit mode). Two people can share every theme and still keep their own desktop.

---

## Contents

- [Terminal CLI](#terminal-cli)
- [Writing Themes](#writing-themes)
- [Using Penumbra with Noctalia](#using-penumbra-with-noctalia)
- [NixOS & Home Manager Setup](#nixos--home-manager-setup)
- [How Config Layering Works](#how-config-layering-works)

---

## Terminal CLI

Everything Penumbra does—including the Noctalia GUI picker—runs through the `penumbra` command.

### Switching & Customizing Themes

```bash
# List installed themes (or a specific component type)
penumbra list
penumbra list themes|palettes|frames|wallpapers|bars|fonts|sources|all [--json]

# Switch to a theme (clears any per-component overrides; keeps the frame)
penumbra apply <theme> [--no-check]

# Override a single piece of the current theme, or this machine's frame
penumbra set <component> <id|none> [--no-check]

# Revert one override, or all overrides back to the theme's defaults
# (`reset frame` goes back to the frame set in Nix)
penumbra reset [component]

# Show the active theme, overrides, sun period, and wallpaper file
penumbra current [--json]
```

**Components you can pass to `set` and `reset`:**
`palette`, `wallpaper`, `bars`, `font`, and `mode` (`dark`, `light`, or `auto`) change the current theme until the next `apply`. `frame` is the machine's window style: `set frame` keeps it across theme changes.

**Examples:**

```bash
penumbra apply cupertino
penumbra set mode auto                      # follow sunrise/sunset
penumbra set frame glass                    # this machine's window style, for every theme
penumbra set palette builtin:Catppuccin     # use a Noctalia built-in palette
penumbra set palette wallpaper:m3-content   # generate colors from the wallpaper
penumbra set wallpaper color:#1e1e2e        # solid color background
penumbra set bars none                      # Noctalia's plain bar and dock style
penumbra reset frame                        # back to programs.penumbra.frame
penumbra reset                              # undo all overrides
```

> **Tip:** Pass `--no-check` to `apply`, `set`, or `refresh` to skip running Umbriel/Noctalia/Luciole config validation before applying.

### Saving Live Tweaks (`capture`)

You can mix and match components, then save the result as a reusable theme:

```bash
# Save your current theme + all overrides as a new theme
penumbra capture theme <name> [--to SOURCE]
```

By default, captures are saved to `~/.local/share/penumbra/local/` (which shadows other sources). Use `--to <source>`—or set `programs.penumbra.captureTo` in Home Manager—to save directly into a writable git theme repo so you can commit and push it.

### Syncing, Sun Times & Validation

```bash
# Clone or fast-forward pull git theme sources (re-applies if anything changed)
penumbra update [source] [--force]

# Re-render the current theme (falls back to defaultTheme if missing)
penumbra refresh [--no-check]

# Swap day/evening/night wallpapers for the current sun period
penumbra tick [--force]

# Show detected coordinates and today's morning/day/evening/night windows
penumbra sun

# Render and validate every theme and component across all sources
penumbra validate
```

- `penumbra update --force` pulls a git source even if `autoUpdate = false`.
- `penumbra tick --force` updates the wallpaper even if you manually picked a different wallpaper in Noctalia's UI.
- `penumbra list all` prints a single JSON object with your current state, sources, themes, and every component (this is what the Noctalia picker reads).

---

## Writing Themes

A theme source is just a folder (a git repo, a Nix flake input, or a local directory) with this layout:

```text
penumbra.toml         # Optional: display name and description for this source
themes/<id>.toml      # Themes: a palette, wallpaper, bar style, font and mode
palettes/<id>.json    # Noctalia color palettes (palette format v2)
frames/<id>.toml      # Umbriel window styles a machine can pick (programs.penumbra.frame)
bars/<id>.toml        # How the bars and dock look
fonts/<id>.toml       # Shell (and optional GTK) font settings
walls/                # Wallpapers at any folder depth
```

Component **IDs** are filenames without their extension (e.g., `frames/glass.toml` has ID `glass`). For wallpapers inside subfolders, the relative path without extension is the ID (e.g., `walls/anime/boats.png` → `anime/boats`).

Optional source metadata in `penumbra.toml`:

```toml
name = "My Themes"
description = "Personal themes and components."
```

### Multiple Sources & Priority

When you configure more than one source, Penumbra resolves plain IDs in this order:

1. `local` (`~/.local/share/penumbra/local/`, where `penumbra capture` saves by default)
2. The source that owns the currently active theme
3. All other sources, ordered by `priority` (lower number wins)

Because a theme's own source is checked before other repos, `bars = "floating"` inside a theme file will pick that repo's `floating` even if another repo also has one. To explicitly reference a component from a specific source, prefix it with `<source>:<id>` (e.g., `bars = "brittfred:floating"` or `penumbra set frame brittfred:glass`).

### 1. Theme Files (`themes/<id>.toml`)

A theme picks one component of each kind. All component keys are optional; leaving `bars` or `font` empty (`""`) falls back to Noctalia's own style or the system font.

```toml
name = "Cupertino"
description = "Plum colors, a slim menu bar and a magnifying dock."
mode = "light"                        # "dark" | "light" | "auto" (follows sun)
palette = "plum"                      # See Palettes below
wallpaper = "anime/boats"             # walls/anime/boats.* or _day/_evening/_night set
bars = "menubar-dock"                 # bars/menubar-dock.toml (or "" for Noctalia's style)
font = "inter"                        # fonts/inter.toml (or omit for system font)

# Optional: raw Noctalia or Umbriel settings merged last
[umbriel.appearance]
corner_radius = 12

[noctalia.shell]
# any extra Noctalia config keys
```

A theme can't change how a machine works. penumbra drops (and logs) these wherever they appear in theme data—`[umbriel]`, `[noctalia]` or a bars file: Umbriel's `[layout]`; Noctalia's `[desktop_widgets]`; a bar's `order`, `position`, `start`/`center`/`end`, `enabled`, hiding and space reservation; and the dock's `enabled`, `position`, `auto_hide`/`smart_auto_hide`, `reserve_space`, `show_running`, `launcher_position` and `pinned`. Older themes' `frame` and `widgets` keys are ignored (`penumbra validate` points them out).

### 2. Palettes (`palettes/<id>.json`)

In a theme or `penumbra set palette`, you can use four kinds of palette values:

| Value | What it does |
| --- | --- |
| `plum` | Loads `palettes/plum.json` (Noctalia's [palette v2 JSON format](https://docs.noctalia.dev/noctalia/theming/palette/)). Penumbra copies it into Noctalia's palettes folder automatically. |
| `builtin:Catppuccin` | Uses a palette built into Noctalia: `Ayu`, `Catppuccin`, `Dracula`, `Eldritch`, `Gruvbox`, `Kanagawa`, `Noctalia`, `Nord`, `Rosé Pine`, `Tokyo-Night`. |
| `community:Oxocarbon` | Uses a palette from Noctalia's online community catalog. |
| `wallpaper:m3-content` | Extracts colors dynamically from the active wallpaper (updates with day/night wallpaper swaps too). Available schemes: `m3-tonal-spot`, `m3-content`, `m3-fruit-salad`, `m3-rainbow`, `m3-monochrome`, `vibrant`, `faithful`, `soft`, `muted`. |

### 3. Frames (`frames/<id>.toml`)

A frame is a window style a machine picks, whatever the theme: `programs.penumbra.frame = "mac";` in Nix, or `penumbra set frame <id>` (the picker's Windows row), which lasts until `penumbra reset frame`. Frames control Umbriel's window look: `[appearance]` (borders, corner radius, title bars, shadows, blur), `[colors]`, `[animation]`, `[effects]`, and `[[window_rule]]`. See the [Umbriel documentation](https://docs.noctalia.dev/umbriel/) for all options.

Add an optional `[penumbra]` table for metadata (stripped before handing the file to Umbriel):

```toml
[penumbra]
name = "Glass"
description = "Soft blur, rounded corners, and subtle glow."

[appearance]
corner_radius = 14
border_width = 2
```

- **Colors:** Noctalia's template already feeds palette colors into Umbriel. Only set `[colors]` in a frame when you want to pin specific colors (such as traffic-light window buttons).
- **Shaders & Effects:** Umbriel's sample effects are available under the `@effects/` prefix, and relative paths resolve from the frame file's directory so a frame can ship its own shaders alongside it:

```toml
[include]
files = ["@effects/border/pulse/effect.toml"]

[effects]
border = "pulse"
```

Built-in `@effects/` samples: `animation/{reveal,squash,workspace_wipe}`, `border/{audio,pulse}`, `cursor/{glow,trail,trail-path}`, `screen/vignette`, `window/scanlines`.

### 4. Bar Styles (`bars/<id>.toml`)

A bars file styles a machine's bars and dock; it doesn't decide which exist or what is on them. Its `[bar]` table holds look keys (thickness, corners, margins, opacity, blur, shadow, padding, widget spacing, capsules...), applied to every bar the machine has (its `bar.order`). Its `[dock]` table holds the dock's look (icon size, corners, opacity, blur, magnification, dots...). See Noctalia's [bar](https://docs.noctalia.dev/noctalia/bar/) and [dock](https://docs.noctalia.dev/noctalia/dock/) docs.

```toml
[penumbra]
name = "Menu bar + dock"
description = "A slim, flat, translucent menu bar and a magnifying dock."

[bar]
thickness = 28
radius = 0
background_opacity = 0.75
compositor_blur = true

[dock]
icon_size = 48
magnification = true
```

The machine sets the rest in Nix (or Noctalia's Settings GUI):

```nix
programs.noctalia.settings = {
  bar.order = [ "main" ];
  bar.main = {
    position = "top";
    start = [ "launcher" "workspaces" ];
    center = [ "clock" ];
    end = [ "tray" "penumbra/picker:button" "control-center" ];
  };
  dock = { enabled = true; smart_auto_hide = false; pinned = [ "firefox" ]; };
};
```

### 5. Desktop Widgets

Desktop widgets belong to each machine, not to a theme: arrange them with Noctalia's edit mode (`Mod+Shift+D`), which saves them in its own settings, and no theme change touches them. (Machines upgrading from a penumbra that put widgets in themes keep their current widgets: they're handed over to Noctalia's settings once.)

### 6. Fonts (`fonts/<id>.toml`)

Fonts set the Noctalia shell font (and optionally the GTK/Luciole UI font). Make sure the font package is installed in your NixOS/Home Manager config; missing fonts fall back to `sans-serif`.

```toml
[penumbra]
name = "Geist"
description = "Clean and modern, slightly tighter than Inter."

[shell]
font_family = "Geist"

[gtk]
font_family = "Geist"
```

### 7. Wallpapers (`walls/`)

Drop image files (`.jpg`, `.jpeg`, `.png`, `.webp`, `.jxl`, `.avif`, `.gif`, `.bmp`, `.heic`) anywhere inside `walls/`.

- **Static wallpaper:** `walls/mountains.png` → `wallpaper = "mountains"`.
- **Solid color:** `wallpaper = "color:#112233"`.
- **Direct file path:** `wallpaper = "~/Pictures/custom.png"` or `"/path/to/image.jpg"`.
- **Time-of-day set:** Name files with `_day`, `_evening`, and `_night` suffixes (e.g., `walls/harbor_day.jpg`, `walls/harbor_evening.jpg`, `walls/harbor_night.jpg`) and reference the base name (`wallpaper = "harbor"`). Penumbra swaps them automatically around sunrise and sunset:

| Sun Period | Image Chosen | Fallback Order |
| --- | --- | --- |
| `morning` (around sunrise) | `_evening` | `evening → day → night` |
| `day` | `_day` | `day → evening → night` |
| `evening` (around sunset) | `_evening` | `evening → day → night` |
| `night` | `_night` | `night → evening → day` |

### 8. Styling Apps: Luciole & GTK

Noctalia's templates handle colors for GTK, Qt, and Luciole. If you also want a component or theme to adjust non-color styling (like Luciole's corner radius or the GTK UI font), add `[luciole]` or `[gtk]` tables to any `frame`, `font`, `bars`, or `theme` file:

```toml
# Written to ~/.config/luciole/config.toml (Luciole reloads live)
[luciole.browser]
corner_radius_scale = 1.4

# Updates GNOME/GTK interface font family via dconf (preserves your font size)
[gtk]
font_family = "Geist"
```

App tables are stripped before files are sent to Noctalia/Umbriel and layered in order:
`frame` → `font` → `bars` → `theme` → your `programs.penumbra.luciole.settings` in Nix.

### Checking Your Work

Before pushing a theme repo, run:

```bash
penumbra validate
```

It renders every theme across all sources and validates the output with `noctalia config validate`, `umbriel config validate`, and `luciole config validate`. See [docs/theme-format.md](docs/theme-format.md) for a compact format reference.

---

## Using Penumbra with Noctalia

### The Theme Picker Plugin

Penumbra ships with a built-in Noctalia plugin (`penumbra/picker`), enabled by default:

- **Themes tab:** Shows a two-column grid of theme cards with wallpaper/color previews and descriptions. Click any card to switch immediately.
- **Customize tab:** Lets you toggle `Dark` / `Light` / `Auto` mode and swap the theme's pieces (`Colors`, `Wallpaper`, `Font`, `Bar style`) via dropdowns, plus this machine's `Windows` (frame), which stays across theme changes. Each changed piece gets an undo button, plus a **Reset all** button at the bottom for the theme's pieces.

**Opening the picker:**

- **Bar button:** add `"penumbra/picker:button"` to one of your bars' widget lists in Nix (`programs.noctalia.settings.bar.<name>.end`). Hovering over it shows the active theme and any active overrides.
- **Keybind / IPC:** Bind a shortcut in Umbriel to open the picker or jump straight to a tab:

```bash
noctalia msg panel-toggle penumbra/picker:panel
noctalia msg plugin penumbra/picker:panel all tab customize
noctalia msg plugin penumbra/picker:panel all tab themes
```

### Working Alongside Noctalia's Settings GUI

Noctalia's settings GUI saves changes to `~/.local/state/noctalia/settings.toml`, which takes precedence over config files. To keep GUI tweaks from getting stuck across theme switches:

- When you run `penumbra apply` or `penumbra set`, Penumbra clears **theme-owned keys** from `settings.toml` (`theme` palette/mode, the look keys of the bars and dock, `shell.font_family`, and `wallpaper.default`) so the new theme applies cleanly.
- Machine settings—which bars exist and their widgets, where bars and the dock sit, hiding, **`dock.pinned`**, desktop widgets, notification preferences, keybinds, and template settings—are never cleared.
- **Hand-picked wallpapers:** If you pick a wallpaper manually inside Noctalia, the background sun timer (`penumbra tick`) detects it and leaves it alone until you switch themes or run `penumbra tick --force`.
- **Desktop widgets:** Arrange them with `Mod+Shift+D`; they stay as they are when themes change.

### App Recoloring (Noctalia Templates)

Penumbra enables Noctalia's built-in color templates for `umbriel`, `luciole`, `gtk3`, `gtk4`, and `qt` automatically. To recolor additional apps (like Ghostty, Kitty, or Fuzzel), list them in `programs.penumbra.extraTemplates`:

```nix
programs.penumbra.extraTemplates = [ "ghostty" ];
```

Run `noctalia theme --list-templates` to see all available template IDs.

### Login Screen Sync (Noctalia Greeter)

When `programs.penumbra.greeter.enable = true` (the default on NixOS), Penumbra configures `noctalia-greeter` in `Synced` mode and enables `shell.greeter_sync.auto_sync` in Noctalia. Every time your theme, palette, wallpaper, or font changes, your login screen updates automatically—with no password prompt for users listed in `programs.penumbra.users`.

---

## NixOS & Home Manager Setup

> **Important:** Do **not** import the `umbriel`, `noctalia`, `noctalia-greeter`, or `luciole` NixOS/Home Manager modules yourself. Penumbra imports and wires them up for you, and adds the `noctalia.cachix.org` binary cache so nothing has to be compiled locally.

```nix
# flake.nix
{
  inputs.penumbra.url = "github:alfredricker/penumbra";
}
```

### NixOS Module (`nixosModules.default`)

Sets up the Umbriel session, Noctalia greeter, `noctalia.cachix.org` binary cache, `dconf`, `qt5ct`, GNOME keyring auto-unlock on login, `upower`, `power-profiles-daemon`, and imports Luciole's module (enable it with `programs.luciole.enable = true;`).

```nix
# configuration.nix
{ inputs, ... }:
{
  imports = [ inputs.penumbra.nixosModules.default ];

  programs.penumbra = {
    enable = true;
    users = [ "alice" ]; # Passwordless greeter sync; first user is preselected
    greeter = {
      enable = true;     # Default: true
      settings = {       # Optional extra greeter.toml settings
        clock.position = "top-center";
      };
    };
  };
}
```

### Home Manager Module (`homeModules.default`)

Installs the `penumbra` CLI, configures Umbriel and Noctalia to load Penumbra's generated files, installs the theme picker plugin, and sets up systemd user timers for login rendering, 5-minute sun wallpaper updates, and hourly git source pulls.

```nix
# home.nix
{ inputs, ... }:
{
  imports = [ inputs.penumbra.homeModules.default ];

  programs.penumbra = {
    enable = true;
    defaultTheme = "cupertino";
    frame = "mac";       # This machine's window style, whatever the theme

    sources = {
      # Cloned to ~/.local/share/penumbra/sources/mine and pulled hourly
      mine.url = "https://github.com/you/your-themes.git";

      # Or use a flake input (read-only, updated via `nix flake update`)
      # shared.path = inputs.shared-themes;

      # Or edit a local checkout directly
      # dev = {
      #   path = "/home/alice/Projects/my-themes";
      #   autoUpdate = false;
      #   priority = 50; # Lower priority wins plain-ID lookups (default: 100)
      # };
    };

    captureTo = "local"; # Or a writable source name like "mine"

    picker.enable = true; # Install and enable the Noctalia picker plugin

    extraTemplates = [ "ghostty" ];

    # Personal Luciole preferences (merged on top of any theme's [luciole] table)
    luciole.settings.browser.background_opacity = 0.88;

    # Optional: tune sunrise/sunset wallpaper switching
    sun = {
      windowMinutes = 90;  # Morning & evening window length centered on sunrise/sunset
      offsetMinutes = 0;   # Shift windows earlier (negative) or later (positive)
      # fallbackLocation = { latitude = 47.6; longitude = -122.3; };
    };
  };
}
```

> **Luciole note:** Use `programs.penumbra.luciole.settings` instead of `programs.luciole.settings`. Penumbra manages `~/.config/luciole/config.toml` so themes can style Luciole while keeping your preferences on top; if another module manages that file, Penumbra leaves it untouched.

---

## How Config Layering Works

Penumbra renders your active selection into two files that Umbriel and Noctalia reload live, without touching your Nix-managed base configs:

| File | Written by | Precedence |
| --- | --- | --- |
| `~/.config/umbriel/config.toml` | Home Manager (`programs.umbriel.settings`) | **Highest** (Umbriel applies main config last) |
| `~/.config/umbriel/penumbra.toml` | Penumbra (the machine's `frame` + theme `[umbriel]`) | Overrides `noctalia.toml` |
| `~/.config/umbriel/noctalia.toml` | Noctalia's `umbriel` color template | Base Umbriel colors |
| `~/.local/state/noctalia/settings.toml` | Noctalia's settings GUI | **Highest** (Penumbra clears theme-owned keys on apply) |
| `~/.config/noctalia/penumbra.toml` | Penumbra (palette, bar and dock look, font, wallpaper) | Overrides `config.toml` |
| `~/.config/noctalia/config.toml` | Home Manager (`programs.noctalia.settings`) | Base Noctalia settings |

Because Umbriel evaluates `~/.config/umbriel/config.toml` **last**, keep theme-owned settings (`appearance.*`, `colors.*`, `animation.*`, `effects.*`) out of `programs.umbriel.settings`—otherwise your Nix config will override every frame. Put keybinds, layout (tiling/scrolling/floating), bar contents, dock behaviour and personal preferences in Nix, and let the frame and theme control the look.

### Background Services

The Home Manager module enables three lightweight `systemd --user` units tied to `graphical-session.target`:

- **`penumbra.service`** — Runs `penumbra update` and `penumbra refresh` at login (and whenever your Penumbra Nix config changes).
- **`penumbra-tick.timer`** — Runs `penumbra tick` every 5 minutes to swap day/evening/night wallpapers (a no-op when the period hasn't changed).
- **`penumbra-update.timer`** — Runs `penumbra update` 2 minutes after login and hourly after that for any git source with `autoUpdate = true`.
