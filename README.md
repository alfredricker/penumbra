# penumbra

A shared [Umbriel](https://github.com/noctalia-dev/umbriel) +
[Noctalia](https://github.com/noctalia-dev/noctalia) desktop for two NixOS
machines, with themes that switch at runtime instead of on rebuild.

- **This flake** is the code: NixOS and home-manager modules, and the
  `penumbra` engine. Changing it means updating the flake and rebuilding.
- **A themes repo** (`brittfred-themes`) is data: themes, components and
  wallpapers. Changes reach both machines with a `git push`.

## What you get

System (`nixosModules.default`, `programs.penumbra`):

- Umbriel session, Noctalia greeter (follows the theme), Luciole file manager
- the noctalia.cachix.org binary cache
- the fonts, icons and cursors themes may use
- login keyring unlock, dconf, Qt theming hooks, upower and power profiles

User (`homeModules.default`, `programs.penumbra`):

- shared Umbriel and Noctalia base settings (`nix/base.nix`), on top of
  which each machine adds its own keybinds, rules and apps
- the themes repo cloned to `~/.local/share/penumbra/themes`, pulled hourly
- the theme applied at login, and day/evening/night wallpapers swapped
  around sunrise and sunset

## Use

```nix
# flake.nix
inputs.penumbra.url = "github:alfredricker/penumbra";

# NixOS modules
inputs.penumbra.nixosModules.default
{ programs.penumbra = { enable = true; users = [ "alice" ]; }; }

# home-manager modules
inputs.penumbra.homeModules.default
{ programs.penumbra = { enable = true; defaultTheme = "cupertino"; }; }
```

Don't also import the umbriel or noctalia modules yourself: this flake does.

## Commands

```
penumbra list [themes|palettes|frames|wallpapers|widgets|bars] [--json]
penumbra apply <theme>              switch theme
penumbra set <component> <id>       change one piece: palette, frame, wallpaper, widgets, bars, mode
penumbra reset [component]          back to the theme's choices
penumbra current [--json]           what is applied
penumbra capture widgets <name>     save the widget layout you arranged (Mod+Shift+D)
penumbra capture theme <name>       save the current mix as a theme
penumbra sun                        today's morning/day/evening/night times
penumbra validate                   check every theme in the repo
penumbra update                     pull the themes repo now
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
