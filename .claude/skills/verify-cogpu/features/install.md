# Install

A user installs cogpu from npm or from a source checkout, runs it from a new terminal, and removes it without losing preferences.

## Sub-features

- `npm-install` puts `cogpu` on PATH and reports the packaged version.
- `npm-uninstall` removes the command and keeps preferences.
- `install-no-gpu` never contacts Colab.
- `source-install` installs from a checkout whose path contains spaces.
- `source-reinstall` can run twice without duplicating the PATH line.
- `source-new-terminal` makes `cogpu` available in a new terminal window.

## How to get to it (user POV)

- Run `npm install -g @chentong98/cogpu`.
- Clone the repo and run `./install.sh`.
- Run `npm uninstall -g @chentong98/cogpu`.

## Driving it with verify.py

Preconditions:

- `npm` works offline. The archive has no dependencies.

- **Install and remove with npm.** Run `verify.py run install`. `npm-install` shows `cogpu <version>` from `package.json`. After removal the command is gone and `settings.json` remains.
- **Install from source.** The same run copies the working tree to `SSD with spaces/cogpu` and runs `./install.sh` twice. One PATH line exists.
- **Open a new terminal.** The same run starts the user's default shell, zsh on macOS and bash on Linux. `command -v cogpu` prints a path.
- **Proof.** Read `install/npm-*.txt` and `install/source-*.txt` in the evidence folder.

## Gotchas

- Known failure on Linux: `source-new-terminal`. `install.sh` writes only `~/.zshrc` unless it runs in WSL with bash. Login shells hide this because Debian and Ubuntu add `~/bin` themselves.
- This tests the working tree. The published npm version can differ. Install it separately to check a release.
