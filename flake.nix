{
  description = "penumbra: a shared Umbriel + Noctalia desktop with runtime-switchable themes";

  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";

    # The Noctalia projects track their `cachix` branches without `follows`,
    # so the prebuilt binaries on noctalia.cachix.org match and nothing is
    # compiled locally. Each pins its own nixpkgs.
    umbriel.url = "github:noctalia-dev/umbriel/cachix";
    noctalia.url = "github:noctalia-dev/noctalia/cachix";
    noctalia-greeter.url = "github:noctalia-dev/noctalia-greeter/cachix";
    luciole.url = "github:noctalia-dev/luciole/cachix";
  };

  outputs =
    { self, nixpkgs, ... }@inputs:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forEachSystem = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      packages = forEachSystem (pkgs: {
        default = pkgs.callPackage ./nix/package.nix { };
      });

      # System side: Umbriel session, Noctalia greeter, Luciole, binary
      # cache, fonts/icons themes may use, keyring unlock at login.
      nixosModules.default = import ./nix/nixos.nix { inherit inputs; };

      # User side: shared Umbriel/Noctalia base config, the penumbra engine,
      # the themes checkout and the day/evening/night wallpaper timer.
      homeModules.default = import ./nix/home.nix { inherit inputs; };

      checks = forEachSystem (pkgs: {
        engine = pkgs.runCommand "penumbra-engine-check" { } ''
          ${pkgs.lib.getExe (pkgs.callPackage ./nix/package.nix { })} --help > /dev/null
          touch $out
        '';
      });

      formatter = forEachSystem (pkgs: pkgs.nixfmt);
    };
}
