# Building, installing, updating and removing PennyTrack.app

This page is for developers. To use PennyTrack, download it instead: the
[user guide](user_guide.md#getting-pennytrack) explains downloading,
opening, updating and removing it, with no Terminal commands.

PennyTrack.app can be built on your own Mac from this project and installed
in its Applications folder (ADR 0025, ADR 0029); that is also how the
release download is made (ADR 0032). There is no automatic update. Everyday
use of the app needs no Terminal; only building and installing it do.

Two scripts do the work. Both can be run from any folder, both stop with a
clear "STOP: ... Nothing was changed." line when something is not right, and
neither ever touches your data folder (`~/.pennytrack`), the log
(`~/Library/Logs/PennyTrack`) or the saved window position.

| Script | What it does |
|---|---|
| `scripts/build_app.zsh` | Rebuilds `build/pennytrack/macos/app/PennyTrack.app` with Briefcase, checks it and records where it came from in `build/pennytrack/built-from.txt` |
| `scripts/install_app.zsh` | Puts the built app in `/Applications`, keeping the installed copy until the new one is in place, and opens it |

## What you need

- A Mac with Apple silicon, and the Xcode Command Line Tools
  (`xcode-select -p` prints a folder).
- The project's `.venv` with the desktop dependencies:

  ```bash
  cd "$HOME/Developer/Pennytrack"
  source .venv/bin/activate
  python -m pip install -r requirements-desktop.txt
  ```

- An internet connection while building: Briefcase downloads the Python and
  the packages that go inside the app.

Homebrew is not needed.

## Building the app

```bash
cd "$HOME/Developer/Pennytrack"
zsh scripts/build_app.zsh
```

It takes a few minutes. The script first checks that it is on an Apple
silicon Mac, that `.venv` has the Briefcase version in
`requirements-desktop.txt`, and that no built copy of PennyTrack is running
from `build/`. Then it:

1. makes the `proxy_tools` wheel that Briefcase needs in `build/wheels`
   (the version comes from `pyproject.toml`);
2. deletes the previous build, `build/pennytrack`, because Briefcase does
   not replace an app that exists;
3. runs `briefcase create macOS app` and `briefcase build macOS app`, which
   signs the app ad hoc;
4. checks the result: the signature verifies and is ad hoc, the bundle
   identifier is `io.github.kingsley-htut.pennytrack`, the version is the
   code's version, and the app is for arm64;
5. writes `build/pennytrack/built-from.txt` with the commit, whether the
   project had uncommitted changes, the version and the time.

The last line is `DONE: built ... Install it with: zsh scripts/install_app.zsh`.
Everything it writes is in `build/`, which git ignores.

## Installing it

Quit PennyTrack if it is open (Cmd+Q). Then:

```bash
cd "$HOME/Developer/Pennytrack"
zsh scripts/install_app.zsh
```

The script stops, changing nothing, if PennyTrack is running, if there is no
built app or no `built-from.txt`, if the app was built from another commit
than the one the project is on (build it again), or if the built app fails
its checks. It prints the new version and where it came from, with a warning
if it was built with uncommitted changes.

If `/Applications/PennyTrack.app` already exists, the script checks that it
is PennyTrack (by its bundle identifier), shows its version and asks
`Replace it? Type y and press Return:`. Any other answer changes nothing.

Then it:

1. copies the new app into `/Applications` under a hidden name,
   `.PennyTrack.app.installing`, and checks the copy's signature;
2. moves the installed copy, if there is one, to
   `build/installed-previous/PennyTrack.app` (only one previous copy is
   kept), and renames the new copy to `PennyTrack.app`. If that rename fails,
   the installed copy is put back;
3. checks the installed app's signature and version, and opens it.

The installed app stays in place until the new one is complete, so a failed
copy never leaves you without an app.

### Keeping it in the Dock

While PennyTrack is open, Control-click its icon in the Dock and choose
Options > Keep in Dock. The Dock keeps pointing at
`/Applications/PennyTrack.app`, so the icon keeps working after updates. The
script does not change the Dock itself: macOS has no supported command for
it.

## Updating

When `main` has new work:

```bash
cd "$HOME/Developer/Pennytrack"
git switch main
git pull
source .venv/bin/activate
python -m pip install -r requirements-desktop.txt
zsh scripts/build_app.zsh
zsh scripts/install_app.zsh
```

The pip line matters only when the pins changed; it does nothing otherwise.
Your data, backups, log and window position stay as they are. If the new
version changes the database's format, the app upgrades it at its first
launch and keeps a backup first, as in 2.0.

### Going back to the previous copy

The copy that the last install replaced is in
`build/installed-previous/PennyTrack.app`. To use it again: quit PennyTrack,
open the project's `build/installed-previous` folder in Finder, and drag
`PennyTrack.app` onto Applications in the Finder sidebar, choosing Replace.
An older version refuses to open a database whose format is newer than it
knows, and says so; your data is not changed.

## Removing the app

1. Quit PennyTrack (Cmd+Q).
2. In Finder, open Applications and drag PennyTrack to the Bin.
3. If it is in the Dock, Control-click its icon and choose Options > Remove
   from Dock.

This removes the app only. These stay, so reinstalling brings everything
back:

| What | Where |
|---|---|
| Your data and backups | `~/.pennytrack` (the data folder you chose, if another) |
| The log | `~/Library/Logs/PennyTrack` |
| The window's size and position | macOS preferences for `io.github.kingsley-htut.pennytrack` |
| Build output and the previous copy | the project's `build/` folder |

To remove your data as well, which deletes every expense for good, first
back it up somewhere else if you might want it, then in Finder choose
Go > Go to Folder, type `~/.pennytrack` and move that folder to the Bin. The
log folder can go the same way. The window position can be removed in
Terminal with `defaults delete io.github.kingsley-htut.pennytrack`.

## Making the release download

For maintainers: the file people download from the GitHub release page is
made from a build with `scripts/package_release.zsh` (ADR 0032). It never
builds and never changes the build or the installed app.

```bash
zsh scripts/build_app.zsh
zsh scripts/package_release.zsh
```

Build first, from a clean project at the commit to release. For a release
the commit must carry the annotated tag `v<version>`; before the release,
`zsh scripts/package_release.zsh --test` makes a test package named after
the commit. The script prints each check it makes (signature, identifier,
version, Apple silicon, nothing pointing outside the app, none of this Mac's
paths, the third-party notices), zips the app, unpacks the zip into a
temporary folder to check it again, and writes the zip and its `.sha256`
file into the project's `dist/` folder, which git ignores.

## When a script stops

| Message | What to do |
|---|---|
| `PennyTrack is running. Quit it first` | Quit it with Cmd+Q, or from its Dock menu, and run the script again |
| `Briefcase ... is needed` | Run `python -m pip install -r requirements-desktop.txt` in `.venv` |
| `There is no built app` or `built-from.txt is missing` | Run `zsh scripts/build_app.zsh` first |
| `The built app is from ..., but the project is at ...` | The project changed since the build: build again |
| `... is not PennyTrack` or `... is not an app folder` | Something else is called `PennyTrack.app` in Applications. Move it away yourself, then run the script again |
| `Could not move the installed app aside` or `Operation not permitted` | macOS may be protecting apps from changes by Terminal: allow Terminal in System Settings > Privacy & Security > App Management, then run the script again |
| `FAILED: briefcase ... did not finish` | Read Briefcase's message above it; it also saves a log in the project's `logs/` folder |
