{ inputs }:
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.programs.penumbra;
in
{
  imports = [
    inputs.umbriel.nixosModules.default
    inputs.noctalia-greeter.nixosModules.default
    inputs.luciole.nixosModules.default
  ];

  options.programs.penumbra = {
    enable = lib.mkEnableOption "the penumbra Umbriel + Noctalia desktop";

    users = lib.mkOption {
      type = with lib.types; listOf str;
      default = [ ];
      example = [ "alice" ];
      description = ''
        People who log in to this desktop. They may sync their theme to the
        login screen without a password prompt, and the first one is
        preselected on the login screen.
      '';
    };

    greeter = {
      enable = lib.mkOption {
        type = lib.types.bool;
        default = true;
        description = "Use the Noctalia greeter as the login screen (it follows the user's theme).";
      };
      settings = lib.mkOption {
        type = (pkgs.formats.toml { }).type;
        default = { };
        description = ''
          Extra greeter.toml settings: clock position, wallpaper blur/tint,
          idle timeout, keyboard layout... Palette, wallpaper, font and
          monitor layout come from the user's theme through sync.
          See https://docs.noctalia.dev/greeter/configuration/.
        '';
        example = {
          clock.position = "top-center";
          appearance.wallpaper.blur = 0.5;
        };
      };
    };
  };

  config = lib.mkIf cfg.enable (
    lib.mkMerge [
      {
        programs.umbriel.enable = true;

        # File manager, themed by Noctalia's luciole template. gvfs gives it
        # trash and network locations.
        programs.luciole.enable = true;
        services.gvfs.enable = true;

        # Prebuilt Umbriel / Noctalia / greeter / Luciole binaries.
        nix.settings.extra-substituters = [ "https://noctalia.cachix.org" ];
        nix.settings.extra-trusted-public-keys = [
          "noctalia.cachix.org-1:pCOR47nnMEo5thcxNDtzWpOxNFQsBRglJzxWPp3dkU4="
        ];

        # Noctalia's GTK template runs gsettings; its Qt template writes qtct
        # colors, so Qt apps need the qtct platform theme.
        programs.dconf.enable = true;
        qt = {
          enable = lib.mkDefault true;
          platformTheme = lib.mkDefault "qt5ct";
        };

        # Secrets (browser passwords, app tokens) unlock with the login password.
        services.gnome.gnome-keyring.enable = lib.mkDefault true;
        security.pam.services.greetd.enableGnomeKeyring = lib.mkDefault true;

        # Battery/power widgets and the control center's power profiles.
        services.upower.enable = lib.mkDefault true;
        services.power-profiles-daemon.enable = lib.mkDefault true;

        # Everything a theme may reference: fonts, icon and cursor themes, and
        # adw-gtk3 (which Noctalia recolors for GTK apps). Themes only use
        # what is installed here, so switching never needs a rebuild.
        fonts.packages = with pkgs; [
          inter
          noto-fonts
          noto-fonts-cjk-sans
          noto-fonts-color-emoji
          nerd-fonts.jetbrains-mono
          nerd-fonts.symbols-only
        ];
        environment.systemPackages = with pkgs; [
          adw-gtk3
          adwaita-icon-theme
          papirus-icon-theme
          whitesur-icon-theme
          bibata-cursors
          wl-clipboard
        ];
      }

      (lib.mkIf cfg.greeter.enable {
        services.displayManager.noctalia-greeter = {
          enable = true;
          passwordless-sync-users = cfg.users;
          greeter-args = "--session umbriel";
          settings = lib.recursiveUpdate (
            {
              appearance.scheme = "Synced";
              clock.enabled = true;
            }
            // lib.optionalAttrs (cfg.users != [ ]) { user.default = lib.head cfg.users; }
          ) cfg.greeter.settings;
        };
      })
    ]
  );
}
