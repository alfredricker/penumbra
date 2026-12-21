# What penumbra needs from Umbriel and Noctalia to work, and nothing more:
# Noctalia started with the session, the files penumbra renders loaded, apps
# recolored by Noctalia's templates, and the location the sun times use.
# Keybinds, layout, window rules and the rest of the look are yours: set them
# in programs.umbriel.settings / programs.noctalia.settings, or in a shared
# module next to your themes.
#
# Keys penumbra renders must stay out of the Nix-managed configs: Umbriel
# applies its main config.toml last, so anything set there would beat it.
# Rendered by penumbra:
#   Umbriel   appearance.*, colors.*, animation.*, effects.*  (the frame,
#             programs.penumbra.frame)
#   Noctalia  theme palette/mode, wallpaper.default, shell.font_family, and
#             the look of the bars and dock (bars/, fonts/)
# Yours, never a theme's: Umbriel's layout (tiling/scrolling/floating);
# Noctalia's bar.order and each bar's position and widgets
# (bar.<name>.start/center/end), whether the dock shows and hides (dock.enabled,
# auto_hide, smart_auto_hide, position, reserve_space, show_running, pinned),
# and desktop widgets (arranged in Noctalia's edit mode, Mod+Shift+D).
{ config, lib, ... }:
let
  cfg = config.programs.penumbra;
in
{
  config = lib.mkIf cfg.enable {
    programs.umbriel = {
      enable = true;
      settings = {
        general.autostart = [ "noctalia" ];

        # Colors from Noctalia's umbriel template, then the theme's frame.
        include.optional.files = [
          "~/.config/umbriel/noctalia.toml"
          "~/.config/umbriel/penumbra.toml"
        ];
      };
    };

    programs.noctalia = {
      enable = true;
      settings = {
        # Copy wallpaper, palette and font to the login screen whenever they
        # change (no password prompt for users listed in the NixOS module).
        shell.greeter_sync.auto_sync = lib.mkDefault true;

        # Recolor apps with the theme's palette.
        theme.templates = {
          enable_builtin_templates = true;
          builtin_ids = [
            "umbriel"
            "luciole"
            "gtk3"
            "gtk4"
            "qt"
          ]
          ++ cfg.extraTemplates;
        };

        # Location from your IP (via noctalia.dev); drives the sunrise/sunset
        # wallpaper times (and Noctalia's weather).
        location.auto_locate = lib.mkDefault true;

        wallpaper = {
          enabled = true;
          # The first source's wallpapers (by priority); themes still pick
          # images from every source.
          directory = lib.mkDefault (
            let
              first = lib.head (
                lib.sort (a: b: if a.priority == b.priority then a.name < b.name else a.priority < b.priority) (
                  lib.attrValues cfg.sources
                )
              );
            in
            if cfg.sources == { } then "${config.xdg.dataHome}/penumbra/local/walls" else "${toString first.path}/walls"
          );
        };
      };
    };
  };
}
