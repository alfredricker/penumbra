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

  # Sources in lookup order: lower priority first, then by name.
  sourceList = lib.sort (a: b: if a.priority == b.priority then a.name < b.name else a.priority < b.priority) (
    lib.attrValues cfg.sources
  );
  gitSources = lib.filter (s: s.url != null) sourceList;

  engineConfig = toml.generate "penumbra-config.toml" (
    lib.filterAttrs (_: v: v != null) {
      local_dir = "${config.xdg.dataHome}/penumbra/local";
      source = map (
        s:
        {
          inherit (s) name;
          path = toString s.path;
          auto_update = s.autoUpdate;
        }
        // lib.optionalAttrs (s.url != null) { inherit (s) url; }
      ) sourceList;
      capture_to = cfg.captureTo;
      default_theme = cfg.defaultTheme;
      inherit (cfg) frame;
      # Umbriel's sample effects (pulse borders, reveal, glow cursor...),
      # referenced from frames as @effects/<kind>/<name>/effect.toml.
      umbriel_effects = "${inputs.umbriel}/examples/effects";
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

  lucioleSettings = toml.generate "penumbra-luciole.toml" cfg.luciole.settings;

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
    (lib.mkRemovedOptionModule [ "programs" "penumbra" "monitor" ] ''
      Desktop widgets are no longer part of a theme: arrange them in
      Noctalia's edit mode (Mod+Shift+D), which keeps them per output.
    '')
    (lib.mkRemovedOptionModule [ "programs" "penumbra" "picker" "barButton" ] ''
      Themes no longer decide what is in a bar. Put the picker's
      "penumbra/picker:button" in your own bar's widgets
      (programs.noctalia.settings.bar.<name>.end), or open the picker with
      `noctalia msg panel-toggle penumbra/picker:panel`.
    '')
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
      type = lib.types.nullOr lib.types.str;
      default = null;
      example = "noctalia";
      description = "Theme used until one is picked, and when the picked one disappears from the repo.";
    };

    frame = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      example = "mac";
      description = ''
        This machine's window look (a frames/<id>.toml from a source): borders,
        title bars, shadows, animations. It stays the same whichever theme is
        applied. `penumbra set frame <id>` (or the picker's Windows row)
        changes it until `penumbra reset frame`. Null: Umbriel's own look.
      '';
    };

    sources = lib.mkOption {
      type = lib.types.attrsOf (
        lib.types.submodule (
          { name, ... }:
          {
            options = {
              name = lib.mkOption {
                type = lib.types.str;
                default = name;
                readOnly = true;
                internal = true;
              };
              url = lib.mkOption {
                type = lib.types.nullOr lib.types.str;
                default = null;
                example = "https://github.com/alfredricker/brittfred-themes.git";
                description = "Git repository to clone into `path` at first login and pull hourly (if autoUpdate).";
              };
              path = lib.mkOption {
                type = lib.types.either lib.types.path lib.types.str;
                default = "${config.xdg.dataHome}/penumbra/sources/${name}";
                defaultText = lib.literalExpression ''"''${config.xdg.dataHome}/penumbra/sources/<name>"'';
                example = lib.literalExpression "inputs.my-themes";
                description = ''
                  Where the source lives. Either a flake input or other store
                  path (read-only; it changes with `nix flake update`), or a
                  folder: a clone of `url`, or your own working copy to edit
                  themes in place (then turn autoUpdate off).
                '';
              };
              autoUpdate = lib.mkOption {
                type = lib.types.bool;
                default = true;
                description = "Pull `url` hourly, so new themes appear without a rebuild.";
              };
              priority = lib.mkOption {
                type = lib.types.int;
                default = 100;
                description = ''
                  Lookup order when two sources have a theme or component with
                  the same id; lower comes first. A theme always prefers its own
                  source's components, and `source:id` picks one exactly.
                '';
              };
            };
          }
        )
      );
      default = { };
      example = lib.literalExpression ''
        {
          brittfred.url = "https://github.com/alfredricker/brittfred-themes.git";
          mine.path = inputs.my-themes;
        }
      '';
      description = ''
        Where themes and components come from. Each source is a folder laid
        out as in docs/theme-format.md. Captures go to
        ~/.local/share/penumbra/local, which is always searched first.
      '';
    };

    captureTo = lib.mkOption {
      type = lib.types.str;
      default = "local";
      example = "brittfred";
      description = ''
        Source `penumbra capture` saves into: "local", or a writable source
        (a git checkout, to commit and share).
      '';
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

    picker = {
      enable = lib.mkOption {
        type = lib.types.bool;
        default = true;
        description = ''
          The theme picker: a Noctalia panel for switching themes and
          changing pieces. Open it from the bar button or with
          `noctalia msg panel-toggle penumbra/picker:panel`.
        '';
      };
    };

    luciole.settings = lib.mkOption {
      type = toml.type;
      default = { };
      example = lib.literalExpression ''
        {
          browser.background_opacity = 0.88;
        }
      '';
      description = ''
        Luciole preferences, in the layout of its config.toml. penumbra owns
        ~/.config/luciole/config.toml so themes can style Luciole (a `[luciole]`
        table in a frame, font, bars or theme); these settings are merged on
        top and always win. Use this instead of `programs.luciole.settings`,
        which would take the file over and stop the theming. Changes made in
        Luciole's own Settings page still win over both.
      '';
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
    assertions = [
      {
        assertion = lib.all (n: !(lib.elem n [ "local" "builtin" "community" "wallpaper" "color" ]) && !(lib.hasInfix ":" n)) (
          lib.attrNames cfg.sources
        );
        message = "programs.penumbra.sources: names local, builtin, community, wallpaper and color are reserved, and names can't contain ':'.";
      }
      {
        assertion = cfg.captureTo == "local" || cfg.sources ? ${cfg.captureTo};
        message = "programs.penumbra.captureTo: no source named ${cfg.captureTo}.";
      }
    ];

    home.packages = [ cfg.package ];
    xdg.configFile."penumbra/config.toml".source = engineConfig;
    xdg.configFile."penumbra/luciole.toml".source = lucioleSettings;

    # The picker is a Noctalia plugin; Noctalia scans this folder (keeping its
    # official and community plugin sources).
    xdg.dataFile."noctalia/plugins/penumbra-picker" = lib.mkIf cfg.picker.enable {
      source = ../noctalia-plugins/picker;
    };
    programs.noctalia.settings.plugins.enabled = lib.mkIf cfg.picker.enable [ "penumbra/picker" ];

    # Render the current theme at login (cloning the repo the first time).
    systemd.user.services.penumbra = {
      Unit = sessionUnit // {
        Description = "Apply the penumbra theme";
        X-Restart-Triggers = [
          engineConfig
          lucioleSettings
          # The theme styles whichever bars this machine has: re-render when
          # they change.
          (builtins.toJSON (config.programs.noctalia.settings.bar or { }))
        ];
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

    systemd.user.services.penumbra-update = lib.mkIf (lib.any (s: s.autoUpdate) gitSources) {
      Unit = sessionUnit // {
        Description = "Pull the penumbra theme sources";
      };
      Service = {
        Type = "oneshot";
        ExecStart = "${exe} update";
      };
    };
    systemd.user.timers.penumbra-update = lib.mkIf (lib.any (s: s.autoUpdate) gitSources) {
      Unit = sessionUnit;
      Timer = {
        OnStartupSec = "2min";
        OnUnitActiveSec = "1h";
      };
      Install.WantedBy = [ "graphical-session.target" ];
    };
  };
}
