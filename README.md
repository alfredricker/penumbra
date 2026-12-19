# penumbra

A shared [Umbriel](https://github.com/noctalia-dev/umbriel) +
[Noctalia](https://github.com/noctalia-dev/noctalia) desktop engine
for NixOS, with runtime theme switching.

- **This flake** is the engine: NixOS and home-manager modules, and the
  `penumbra` command. It holds no look or preferences of its own.
- **A themes repo** (ours is
  [brittfred-themes](https://github.com/alfredricker/brittfred-themes)) is
  the look: themes, components and wallpapers, read at runtime, so changes
  reach every machine with a `git push`. It can also be a flake with the
  shared Nix side (keybinds, fonts, icon themes).

## What you get

System (`nixosModules.default`, `programs.penumbra`):

- Umbriel session, Noctalia greeter (follows the theme)
- the noctalia.cachix.org binary cache
- login keyring unlock, dconf, Qt theming hooks, upower and power profiles
- Luciole's module (`programs.luciole.enable` to turn it on)

User (`homeModules.default`, `programs.penumbra`):

- Umbriel and Noctalia set up to load what penumbra renders (`nix/base.nix`):
  Noctalia autostart, the generated includes, app recoloring templates
- theme sources (`sources.<name>`): git repos cloned to
  `~/.local/share/penumbra/sources/<name>` and pulled hourly, flake inputs, or
  your own working copy
- the theme applied at login, and day/evening/night wallpapers swapped
  around sunrise and sunset
- a theme picker in the bar (a Noctalia plugin, `noctalia-plugins/picker`):
  theme cards with previews, and one dropdown per piece with undo
  (`picker.enable`, `picker.barButton`; open it with
  `noctalia msg panel-toggle penumbra/picker:panel`)

## Use

```nix
# flake.nix
inputs.penumbra.url = "github:alfredricker/penumbra";

# NixOS modules
inputs.penumbra.nixosModules.default
{ programs.penumbra = { enable = true; users = [ "alice" ]; }; }

# home-manager modules
inputs.penumbra.homeModules.default
{
  programs.penumbra = {
    enable = true;
    sources.mine.url = "https://github.com/you/your-themes.git";
    # sources.friend.path = inputs.friend-themes;   # a flake input works too
    defaultTheme = "cupertino";
  };
}
```

Don't also import the umbriel or noctalia modules yourself: this flake does.

## Commands

```
penumbra list [themes|palettes|frames|wallpapers|widgets|bars|fonts|sources] [--json]
penumbra apply <theme>              switch theme
penumbra set <component> <id>       change one piece: palette, frame, wallpaper, widgets, bars, font, mode
penumbra reset [component]          back to the theme's choices
penumbra current [--json]           what is applied
penumbra list all --json            everything at once (what the picker reads)
penumbra capture widgets <name> [--to SOURCE]   save the widget layout you arranged (Mod+Shift+D)
penumbra capture theme <name>       save the current mix as a theme
penumbra sun                        today's morning/day/evening/night times
penumbra validate                   check every theme in the repo
penumbra update [source]            pull the git sources now
```

## How it layers

| File                                 | Written by          | Wins over                 |
| ------------------------------------ | ------------------- | ------------------------- |
| `~/.config/umbriel/config.toml`      | home-manager        | everything below          |
| `~/.config/umbriel/penumbra.toml`    | penumbra (frame)    | noctalia.toml             |
| `~/.config/umbriel/noctalia.toml`    | Noctalia (colors)   |                           |
| `~/.local/state/noctalia/settings.toml` | Noctalia's settings GUI | everything below    |
| `~/.config/noctalia/penumbra.toml`   | penumbra            | config.toml               |
| `~/.config/noctalia/config.toml`     | home-manager        |                           |

Umbriel applies its main file last, so the Nix base must not set what a
frame sets (borders, corners, colors, animation, effects). Noctalia's
settings GUI wins over everything, so penumbra clears the keys it owns from
`settings.toml` when it applies a theme. Tweak in the GUI, then
`penumbra capture` to keep it.

Theme file format: [docs/theme-format.md](docs/theme-format.md).
