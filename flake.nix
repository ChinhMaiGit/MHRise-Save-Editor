{
  description = "MHRise-Save-Editor (mhrise-save-bridge package): MH Rise save editor window (Qt + pycryptodome + Pillow from Nix, no pip wheels)";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      py = pkgs.python3.withPackages (ps: [ ps.pyside6 ps.pycryptodome ps.pillow ]);
      # Plain wrappers around the source tree: the code needs only PySide6 and pycryptodome.
      wrap = name: module: pkgs.writeShellScriptBin name ''
        export PYTHONPATH=${./src}
        exec ${py}/bin/python -c 'from ${module} import main; main()' "$@"
      '';
    in {
      packages.${system} = rec {
        mhrise-save-bridge = wrap "mhrise-save-bridge" "mhrise_save_bridge.cli";
        mhrise-save-bridge-gui = wrap "mhrise-save-bridge-gui" "mhrise_save_bridge.gui";
        default = pkgs.symlinkJoin {
          name = "mhrise-save-bridge";
          paths = [ mhrise-save-bridge mhrise-save-bridge-gui ];
        };
      };
      devShells.${system}.default = pkgs.mkShell { packages = [ py pkgs.uv ]; };
    };
}
