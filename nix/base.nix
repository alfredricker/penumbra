# Shared Umbriel + Noctalia base settings. Each machine adds its own on top
# through programs.umbriel.settings / programs.noctalia.settings; every bind
# and most values here are mkDefault so they can be replaced one at a time.
#
# Keys a theme controls are deliberately absent: Umbriel applies its main
# config.toml last, so anything set here would beat the theme. Theme-owned:
#   Umbriel   appearance.*, colors.*, animation.*, effects.*  (frames/)
#   Noctalia  theme palette/mode, bar.*, dock.*, desktop_widgets.*, wallpaper.default
{ config, lib, ... }:
let
  cfg = config.programs.penumbra;
  inherit (lib) mkDefault;

  noctalia = cmd: "spawn noctalia msg ${cmd}";
  bind = action: mkDefault action;
  once = action: mkDefault {
    inherit action;
    repeat = false;
  };
  locked = action: mkDefault {
    inherit action;
    allow_when_locked = true;
  };
in
{
  config = lib.mkIf cfg.enable {
    programs.umbriel = {
      enable = true;
      settings = {
        general.autostart = [ "noctalia" ];

        # Colors from Noctalia's umbriel template, then the theme's frame,
        # then this file.
        include.optional.files = [
          "~/.config/umbriel/noctalia.toml"
          "~/.config/umbriel/penumbra.toml"
        ];

        input.keyboard.numlock_toggle = mkDefault true;

        layout = {
          mode = mkDefault "dwindle";
          gap = mkDefault 8;
        };

        keybinds = {
          "Mod+Return" = once "spawn ${cfg.terminal}";
          "Mod+E" = bind "spawn luciole";

          # Noctalia
          "Mod+Space" = bind (noctalia "panel-toggle launcher");
          "Mod+S" = bind (noctalia "panel-toggle control-center");
          "Mod+Comma" = bind (noctalia "settings-toggle");
          "Mod+Shift+W" = bind (noctalia "panel-toggle wallpaper");
          "Mod+Shift+Space" = bind (noctalia "bar-toggle");
          "Mod+Shift+X" = bind (noctalia "notification-clear-active");
          "Mod+Escape" = bind (noctalia "session lock");
          "Mod+Shift+D" = bind (noctalia "desktop-widgets-toggle-edit");

          # Windows
          "Mod+W" = once "window-close";
          "Mod+Q" = once "window-close";
          "Mod+F" = once "window-toggle-maximize";
          "Mod+Shift+F" = once "window-toggle-fullscreen";
          "Mod+V" = once "window-toggle-floating";
          "Mod+Tab" = once "overview-toggle";
          "Mod+Shift+E" = bind "session-quit";
          "Mod+Left" = bind "window-focus-left";
          "Mod+Right" = bind "window-focus-right";
          "Mod+Up" = bind "window-focus-up";
          "Mod+Down" = bind "window-focus-down";
          "Mod+Shift+Left" = bind "window-move-left";
          "Mod+Shift+Right" = bind "window-move-right";
          "Mod+Shift+Up" = bind "window-move-up";
          "Mod+Shift+Down" = bind "window-move-down";
          "Mod+R" = once "layout-toggle-split";

          # Media keys through Noctalia so its on-screen display shows
          "XF86AudioRaiseVolume" = locked (noctalia "volume-up 2");
          "XF86AudioLowerVolume" = locked (noctalia "volume-down 2");
          "XF86AudioMute" = locked (noctalia "volume-mute");
          "XF86AudioPlay" = locked (noctalia "media toggle");
          "XF86AudioNext" = locked (noctalia "media next");
          "XF86AudioPrev" = locked (noctalia "media previous");
          "XF86MonBrightnessUp" = locked (noctalia "brightness-up 5");
          "XF86MonBrightnessDown" = locked (noctalia "brightness-down 5");
        }
        # Mod+1..9 switch workspace, Mod+Shift+1..9 send the window there
        // lib.listToAttrs (
          lib.concatMap (n: [
            (lib.nameValuePair "Mod+${toString n}" (bind "workspace-switch --index ${toString n}"))
            (lib.nameValuePair "Mod+Shift+${toString n}" (
              bind "window-move-to-workspace --index ${toString n}"
            ))
          ]) (lib.range 1 9)
        );

        window_rule = [
          {
            match.app_id = "^dev.noctalia.Noctalia$"; # settings window
            default_floating = true;
            default_floating_size_px = {
              width = 1020;
              height = 900;
            };
          }
          {
            match.app_id = "^dev.noctalia.UmbrielSharePicker$";
            default_floating = true;
            default_floating_size_px = {
              width = 800;
              height = 600;
            };
          }
          {
            match.title = "^(Picture-in-Picture|Picture in picture)$";
            default_floating = true;
            default_position = {
              x = 20;
              y = 20;
              anchor = "bottom_right";
            };
          }
        ];

        # Blur behind Noctalia's bars, panels, dock and desktop widgets (it
        # only shows when the frame turns blur on).
        layer_rule = [
          {
            match.namespace = "^noctalia-(bar-[^\"]+|notification|dock|panel|attached-panel|osd|desktop-widget-[^\"]*)$";
            blur = true;
            blur_ignore_alpha = 0.4;
            blur_popups = true;
          }
          {
            match.namespace = "^noctalia-(notification|dock|panel|attached-panel|osd)$";
            blur_optimized = false;
          }
        ];
      };
    };

    programs.noctalia = {
      enable = true;
      settings = {
        shell = {
          telemetry_enabled = mkDefault false;
          polkit_agent = mkDefault true;
          # Copy wallpaper, palette and font to the login screen whenever they
          # change (no password prompt for users listed in the NixOS module).
          greeter_sync.auto_sync = mkDefault true;
        };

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

        # Location from your IP (via noctalia.dev); drives weather and the
        # sunrise/sunset wallpaper times.
        location.auto_locate = mkDefault true;
        weather.enabled = mkDefault true;

        wallpaper = {
          enabled = true;
          fill_mode = mkDefault "crop";
          directory = mkDefault "${cfg.themes.path}/walls";
        };
      };
    };
  };
}
