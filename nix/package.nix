{
  lib,
  stdenvNoCC,
  python3,
  makeWrapper,
  git,
  dconf,
}:
let
  python = python3.withPackages (ps: [
    ps.tomli-w
    ps.astral
  ]);
in
stdenvNoCC.mkDerivation {
  pname = "penumbra";
  version = "0.1.0";
  src = ../engine;

  nativeBuildInputs = [ makeWrapper ];

  installPhase = ''
    runHook preInstall
    install -Dm644 penumbra.py $out/libexec/penumbra/penumbra.py
    makeWrapper ${python}/bin/python3 $out/bin/penumbra \
      --add-flags $out/libexec/penumbra/penumbra.py \
      --prefix PATH : ${lib.makeBinPath [
        git
        dconf
      ]}
    runHook postInstall
  '';

  meta = {
    description = "Switch Umbriel + Noctalia themes at runtime";
    mainProgram = "penumbra";
    platforms = lib.platforms.linux;
  };
}
