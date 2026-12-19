# Theme format

A themes repo (for us, `brittfred-themes`) holds only data. penumbra reads it
at runtime, so adding or editing a theme needs a `git push`, not a rebuild.

```
themes/<id>.toml      a theme: one choice per component
palettes/<id>.json    Noctalia palette files
frames/<id>.toml      Umbriel window look
widgets/<id>.toml     desktop widget layouts
bars/<id>.toml        Noctalia bars and dock
fonts/<id>.toml       the shell font
walls/                wallpapers (any folder depth)
```

Ids are file names without the extension. Things saved with
`penumbra capture` go to `~/.local/share/penumbra/local/` (same layout) and
shadow repo files with the same id.

## Themes

```toml
name = "Cupertino"
description = "Shown in the theme picker."
mode = "light"                  # dark | light | auto (auto follows sunrise/sunset)
palette = "plum"                # see Palettes
frame = "mac"
wallpaper = "anime_a_building_with_boats"
widgets = "corner"              # or "" for no desktop widgets
bars = "menubar-dock"           # or "" for no bar
font = "inter"                  # or leave out for the system font

# Optional: any other Noctalia or Umbriel settings, merged last.
[umbriel.layout]
gap = 12
```

Every component can be changed on its own (`penumbra set frame glass`) and
`penumbra reset` goes back to the theme's choices.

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

Umbriel config: `[appearance]` (borders, corners, title bars, shadow, blur),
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

Noctalia `[bar]`, `[bar.<name>]` and `[dock]` settings. See
<https://docs.noctalia.dev/noctalia/bar/> and `/noctalia/dock/`. Leave
`dock.pinned` out: pinned apps belong to the person, and are set in Nix
(`programs.noctalia.settings.dock.pinned`) or by pinning in the dock.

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

## Widgets

```toml
[penumbra]
name = "Corner"

[[widget]]
id = "clock"              # any unique name
type = "clock"            # clock, weather, media_player, sysmon, calendar...
x = 0.84                  # center, as a fraction of the screen width
y = 0.2                   # center, as a fraction of the screen height
width = 420               # logical pixels on a 1920x1080 screen,
height = 150              #   scaled to the real one
settings = { clock_style = "digital", format = "{:%I:%M}" }
```

Fractions keep a layout working on both our screens. To lay one out by hand:
`Mod+Shift+D` toggles Noctalia's widget editor, then
`penumbra capture widgets <name>` saves what you arranged.

Widget settings: <https://docs.noctalia.dev/noctalia/desktop/widgets/>.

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

## Checking

`penumbra validate` renders every theme and runs `noctalia config validate`
and `umbriel config validate` on the result.
