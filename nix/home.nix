{ inputs }:
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.programs.penumbra;
  toml = pkgs.formats.toml { };
  exe = lib.getExe cfg.package;

  engineConfig = toml.generate "penumbra-config.toml" (
    {
      themes_dir = cfg.themes.path;
      local_dir = "${config.xdg.dataHome}/penumbra/local";
      repo_url = cfg.themes.url;
      auto_update = cfg.themes.autoUpdate;
      capture_to_repo = cfg.themes.captureToRepo;
      default_theme = cfg.defaultTheme;
      # Umbriel's sample effects (pulse borders, reveal, glow cursor...),
      # referenced from frames as @effects/<kind>/<name>/effect.toml.
      umbriel_effects = "${inputs.umbriel}/examples/effects";
      monitor = lib.filterAttrs (_: v: v != null) {
        inherit (cfg.monitor) name width height;
      };
      sun = {
        window_minutes = cfg.sun.windowMinutes;
        offset_minutes = cfg.sun.offsetMinutes;
      }
      // lib.optionalAttrs (cfg.sun.fallbackLocation != null) {
        fallback_latitude = cfg.sun.fallbackLocation.latitude;
        fallback_longitude = cfg.sun.fallbackLocation.longitude;
      };
    }
  );

  sessionUnit = {
    After = [ "graphical-session.target" ];
    PartOf = [ "graphical-session.target" ];
  };
in
{
  imports = [
    inputs.umbriel.homeModules.default
    inputs.noctalia.homeModules.default
    ./base.nix
  ];

  options.programs.penumbra = {
    enable = lib.mkEnableOption "the penumbra Umbriel + Noctalia desktop";

    package = lib.mkOption {
      type = lib.types.package;
      default = pkgs.callPackage ./package.nix { };
      defaultText = lib.literalExpression "penumbra built with your nixpkgs";
      description = "The penumbra engine.";
    };

    defaultTheme = lib.mkOption {
      type = lib.types.str;
      default = "noctalia";
      description = "Theme used until one is picked, and when the picked one disappears from the repo.";
    };

    themes = {
      url = lib.mkOption {
        type = lib.types.nullOr lib.types.str;
        default = "https://github.com/alfredricker/brittfred-themes.git";
        description = "Git repository with themes, components and wallpapers. Cloned at first login.";
      };
      path = lib.mkOption {
        type = lib.types.str;
        default = "${config.xdg.dataHome}/penumbra/themes";
        defaultText = lib.literalExpression ''"''${config.xdg.dataHome}/penumbra/themes"'';
        description = ''
          Where the themes live. Point it at your own working copy to edit
          themes in place (and turn autoUpdate off so it is never pulled).
        '';
      };
      autoUpdate = lib.mkOption {
        type = lib.types.bool;
        default = true;
        description = "Pull the themes repo hourly. New themes and wallpapers then appear without a rebuild.";
      };
      captureToRepo = lib.mkOption {
        type = lib.types.bool;
        default = false;
        description = ''
          Save `penumbra capture` output into the themes repo (to commit and
          share) instead of ~/.local/share/penumbra/local.
        '';
      };
    };

    monitor = {
      name = lib.mkOption {
        type = lib.types.nullOr lib.types.str;
        default = null;
        example = "DP-1";
        description = "Output desktop widgets go on. Null picks the focused one. List outputs with `umbriel outputs`.";
      };
      width = lib.mkOption {
        type = lib.types.int;
        default = 1920;
        description = "Logical width of that output, used only when Umbriel can't be asked.";
      };
      height = lib.mkOption {
        type = lib.types.int;
        default = 1080;
        description = "Logical height of that output, used only when Umbriel can't be asked.";
      };
    };

    sun = {
      windowMinutes = lib.mkOption {
        type = lib.types.ints.positive;
        default = 90;
        description = ''
          Length of the morning and evening windows, centered on sunrise and
          sunset. Both show a wallpaper's evening image. Sun times come from
          Noctalia's location (looked up from your IP every 6 hours).
        '';
      };
      offsetMinutes = lib.mkOption {
        type = lib.types.int;
        default = 0;
        example = -30;
        description = "Shift both windows; negative is earlier (e.g. to start the evening look at golden hour).";
      };
      fallbackLocation = lib.mkOption {
        type = lib.types.nullOr (
          lib.types.submodule {
            options = {
              latitude = lib.mkOption { type = lib.types.float; };
              longitude = lib.mkOption { type = lib.types.float; };
            };
          }
        );
        default = null;
        description = "Used when Noctalia has no location yet. Without either, sunrise is taken as 6:30 and sunset as 19:00.";
      };
    };

    terminal = lib.mkOption {
      type = lib.types.str;
      default = "ghostty";
      description = "Command for Mod+Return.";
    };

    extraTemplates = lib.mkOption {
      type = with lib.types; listOf str;
      default = [ ];
      example = [ "ghostty" ];
      description = ''
        More Noctalia built-in templates to recolor with the theme, on top of
        umbriel, luciole, gtk3, gtk4 and qt. List them with
        `noctalia theme --list-templates`.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    home.packages = [ cfg.package ];
    xdg.configFile."penumbra/config.toml".source = engineConfig;

    # Render the current theme at login (cloning the repo the first time).
    systemd.user.services.penumbra = {
      Unit = sessionUnit // {
        Description = "Apply the penumbra theme";
        X-Restart-Triggers = [ engineConfig ];
      };
      Service = {
        Type = "oneshot";
        RemainAfterExit = true;
        ExecStart = toString (
          pkgs.writeShellScript "penumbra-login" ''
            ${exe} update || true
            ${exe} refresh
          ''
        );
      };
      Install.WantedBy = [ "graphical-session.target" ];
    };

    # Day / evening / night wallpaper swaps. Cheap when nothing changes.
    systemd.user.services.penumbra-tick = {
      Unit = sessionUnit // {
        Description = "Update the time-of-day wallpaper";
      };
      Service = {
        Type = "oneshot";
        ExecStart = "${exe} tick";
      };
    };
    systemd.user.timers.penumbra-tick = {
      Unit = sessionUnit;
      Timer = {
        OnCalendar = "*:0/5";
        AccuracySec = "30s";
      };
      Install.WantedBy = [ "graphical-session.target" ];
    };

    systemd.user.services.penumbra-update = lib.mkIf cfg.themes.autoUpdate {
      Unit = sessionUnit // {
        Description = "Pull the penumbra themes repo";
      };
      Service = {
        Type = "oneshot";
        ExecStart = "${exe} update";
      };
    };
    systemd.user.timers.penumbra-update = lib.mkIf cfg.themes.autoUpdate {
      Unit = sessionUnit;
      Timer = {
        OnStartupSec = "2min";
        OnUnitActiveSec = "1h";
      };
      Install.WantedBy = [ "graphical-session.target" ];
    };
  };
}
