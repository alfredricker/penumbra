# Theme format

A theme source (for us, `brittfred-themes`) holds only data. penumbra reads it
at runtime, so adding or editing a theme in a git source needs a `git push`,
not a rebuild. A source can also be a flake input (updated with
`nix flake update`) or any folder.

A theme is only a look: colors, light/dark, wallpaper, font, and how the bars
and dock look. How a machine works is the machine's and no theme changes it:
its window frame (`programs.penumbra.frame`, or `penumbra set frame`), its
window layout (Umbriel `[layout]`), which bars it has and what is on them,
whether its dock shows or hides, and its desktop widgets (Noctalia's edit
mode, Mod+Shift+D).

```
penumbra.toml         optional: name and description of the source
themes/<id>.toml      a theme: palette, wallpaper, bar style, font, mode
palettes/<id>.json    Noctalia palette files
frames/<id>.toml      Umbriel window styles, picked per machine
bars/<id>.toml        how the bars and dock look
fonts/<id>.toml       the shell font
walls/                wallpapers (any folder depth)
```

Ids are file names without the extension. Things saved with
`penumbra capture` go to `~/.local/share/penumbra/local/` (same layout) and
shadow files with the same id elsewhere.

### Several sources

With more than one source, a plain id is looked up in `local`, then in the
source of the current theme, then in the others by priority. So a theme's
own `bars = "floating"` means its own repo's floating. To take a piece from a
particular source, prefix it: `bars = "brittfred:floating"`, or
`penumbra set frame brittfred:glass`. `penumbra list` shows clashing copies
with the prefix, and `--json` gives each entry a `ref` that never changes
meaning.

```toml
# penumbra.toml at the root of a source (optional)
name = "Brittfred"
description = "Fred's and Britt's themes."
```

## Themes

```toml
name = "Cupertino"
description = "Shown in the theme picker."
mode = "light"                  # dark | light | auto (auto follows sunrise/sunset)
palette = "plum"                # see Palettes
wallpaper = "anime_a_building_with_boats"
bars = "menubar-dock"           # bar and dock style, or "" for Noctalia's own
font = "inter"                  # or leave out for the system font

# Optional: any other Noctalia or Umbriel look settings, merged last.
[umbriel.appearance]
corner_radius = 12
```

Every piece can be changed on its own (`penumbra set palette builtin:Nord`)
and `penumbra reset` goes back to the theme's choices.

penumbra drops (and logs) machine settings wherever they appear in theme
data, so a theme can't change how a machine works: Umbriel `[layout]`;
Noctalia `[desktop_widgets]`; a bar's `order`, `position`,
`start`/`center`/`end`, `enabled`, hiding and space reservation; the dock's
`enabled`, `position`, `auto_hide`, `smart_auto_hide`, `reserve_space`,
`show_running`, `launcher_position` and `pinned`. Older `frame` and
`widgets` keys in a theme are ignored (`penumbra validate` lists them).

## Palettes

A palette value is one of:

| Value                   | Meaning                                                         |
| ----------------------- | --------------------------------------------------------------- |
| `plum`                  | `palettes/plum.json`, Noctalia's palette format (version 2)     |
| `builtin:Catppuccin`    | a palette built into Noctalia (Ayu, Catppuccin, Dracula, Eldritch, Gruvbox, Kanagawa, Noctalia, Nord, Rosé Pine, Tokyo-Night) |
| `community:Oxocarbon`   | a palette from Noctalia's online catalog                        |
| `wallpaper:m3-content`  | generated from the wallpaper, so it changes day to night too. Schemes: m3-tonal-spot, m3-content, m3-fruit-salad, m3-rainbow, m3-monochrome, vibrant, faithful, soft, muted |

Noctalia's templates carry the palette to Umbriel's borders and title bars,
GTK and Qt apps, Luciole, Ghostty (if enabled) and Noctalia plugins.

Palette file: <https://docs.noctalia.dev/noctalia/theming/palette/>.

## Frames

A machine's window style, the same under every theme: set it with
`programs.penumbra.frame = "mac";`, or `penumbra set frame <id>` (kept until
`penumbra reset frame`). Umbriel config: `[appearance]` (borders, corners, title bars, shadow, blur),
`[colors]`, `[animation]`, `[effects]` and `[[window_rule]]` entries. See
<https://docs.noctalia.dev/umbriel/>. A `[penumbra]` table holds the name
and description.

Colors come from the palette already, so set `[colors]` only to pin
something, like macOS's red/yellow/green buttons.

Umbriel's sample effects are available as `@effects/...`:

```toml
[include]
files = ["@effects/border/pulse/effect.toml"]

[effects]
border = "pulse"
```

Samples: `animation/{reveal,squash,workspace_wipe}`, `border/{audio,pulse}`,
`cursor/{glow,trail,trail-path}`, `screen/vignette`, `window/scanlines`.
Relative include paths are relative to the frame file, so a frame can ship
its own shaders next to it.

## Bars

How the bars and the dock look, not which exist or what is on them. `[bar]`
keys (thickness, corners, margins, opacity, blur, shadow, padding, widget
spacing, capsules...) style every bar the machine has; `[dock]` keys (icon
size, corners, opacity, blur, magnification, dots...) style its dock. See
<https://docs.noctalia.dev/noctalia/bar/> and `/noctalia/dock/`.

```toml
[bar]
thickness = 28
background_opacity = 0.75

[dock]
icon_size = 48
magnification = true
```

Each machine sets its bars (`bar.order`, `bar.<name>.position` and
`start`/`center`/`end`) and its dock's behaviour (`dock.enabled`,
`smart_auto_hide`, `pinned`...) in `programs.noctalia.settings`.

## Fonts

Noctalia settings merged after the bar, usually just the family. The font has
to be installed on the machine (in Nix); a missing one falls back to sans-serif.

```toml
[penumbra]
name = "Geist"
description = "Clean and modern, a little tighter than Inter."

[shell]
font_family = "Geist"
```

## Desktop widgets

Not part of a theme: each machine arranges its own with Noctalia's edit mode
(`Mod+Shift+D`), and theme changes leave them alone.

## Wallpapers

`wallpaper = "anime_playground"` finds `walls/anime_playground.*`, or the set
`walls/anime_playground_{day,evening,night}.*`. A set follows the sun:

| Period                       | Image   |
| ---------------------------- | ------- |
| morning (around sunrise)     | evening |
| day                          | day     |
| evening (around sunset)      | evening |
| night                        | night   |

The windows are 90 minutes centered on sunrise and sunset by default
(`programs.penumbra.sun`). A missing image falls back to the nearest one
(evening → day → night). `color:#112233` is a solid color.

## Apps: Luciole and GTK

Noctalia's templates recolor GTK, Qt and Luciole. For the rest of an app's
look, any frame, font, bars or theme file may carry these tables. They are
layered frame < font < bars < theme, and penumbra takes them out before
handing the file to Noctalia or Umbriel.

```toml
# Luciole: the same layout as its config.toml, written to
# ~/.config/luciole/config.toml. Luciole reloads it live.
[luciole.browser]
corner_radius_scale = 1.4      # 0 square .. 2 extra round

# GTK: the GNOME interface font that GTK apps and Luciole use. Only the
# family changes; the size already set stays.
[gtk]
font_family = "Geist"
```

A user's own Luciole preferences (`programs.penumbra.luciole.settings` in Nix)
are merged over the theme's, so a theme sets the look but never overrides
someone's settings. penumbra leaves `config.toml` alone if it didn't write it,
for example if `programs.luciole.settings` manages it.

## Checking

`penumbra validate` renders every theme and runs `noctalia config validate`
and `umbriel config validate` on the result.
