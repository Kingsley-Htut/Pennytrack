# Manual app checklist

The automated tests run the Mac app's shell with a fake window (ADR 0027).
They cannot open the real window, press its buttons or look at it. This
checklist covers what only a person on a Mac can check. It grows with each
desktop step and is completed in Step 21; every item is run before the
v3.0.0 release.

Sections 1 to 10 use throwaway data folders in `/tmp` and never touch
`~/.pennytrack`. Section 11 checks the built app, first on a throwaway
folder too; only its last part opens the app on `~/.pennytrack`. Section 12
installs the app in `/Applications` and opens it on `~/.pennytrack`, and
section 13 uses that installed app. Record each run in the log at the end.

## 1. Set up

Sections 2 to 10 run the app from `.venv`, with the desktop dependencies
installed (`requirements-desktop.txt`), started from Terminal with
`python -m pennytrack.desktop` on throwaway folders in `/tmp`. macOS may show
it there with Python's name and icon in the Dock and the menu bar instead of
PennyTrack's. Sections 11 to 13 use the built app.

Start sections 5 and 6 with folders that do not exist yet: delete the
`/tmp/pennytrack-dev*` folders left by an earlier run first. Items marked
"First time only" change `~/.pennytrack` or need an empty Applications
folder; a later run skips them and says so in the run log.

## 2. Open and quit

In a second Terminal tab:

```bash
cd "$HOME/Developer/Pennytrack"
source .venv/bin/activate
python -m pennytrack.desktop --data-folder /tmp/pennytrack-dev
```

- [ ] Within a few seconds a window titled "PennyTrack" appears in the
      middle of the screen, about 1200 by 800 points, already showing the
      dashboard. No white or empty page appears first.
- [ ] The window has the normal close, minimise and zoom buttons, and no
      address bar or browser buttons.
- [ ] Add an expense with "Add expense". It appears on the Expenses page.
- [ ] Text on a page can be selected with the mouse and copied with Cmd+C,
      and pasted into a form field with Cmd+V.
- [ ] Dragging a corner cannot make the window smaller than about 800 by 600
      points.
- [ ] Switch macOS between Light and Dark (System Settings > Appearance).
      The pages follow.
- [ ] Press Cmd+Q. The window closes and the Terminal tab shows its prompt
      again within a few seconds.
- [ ] Start it again with the same command, and close the window with its
      red close button. The window closes and the prompt comes back.
- [ ] Start it again and choose Quit from the first menu, next to the Apple
      menu (it may be named "Python" until the app is built). The window
      closes and the prompt comes back.
- [ ] Start it once more. The expense added earlier is still there. Quit.

## 3. Menus, shortcuts and the window

Start the app as in section 2.

- [ ] The menu bar has these menus: the app menu (its title may be "Python"
      until the app is built), Edit, View, Window and Help. There is no File
      menu.
- [ ] App menu > About PennyTrack shows a panel with the name PennyTrack and
      its version.
- [ ] Cmd+, opens the Settings page.
- [ ] Cmd+R reloads the page.
- [ ] In the "Add expense" form, type in Description, then Cmd+Z undoes it and
      Shift+Cmd+Z puts it back. Cmd+A, Cmd+C and Cmd+V select, copy and paste.
- [ ] Cmd+M minimises the window to the Dock; clicking it there brings it
      back. Window > Zoom fills the screen and Zoom again restores it.
- [ ] Control+Cmd+F enters full screen, and again leaves it.
- [ ] Help > Reporting a Problem opens the Settings page.
- [ ] Help > Show Log File in Finder opens a Finder window with
      `pennytrack.log` selected.
- [ ] Move the window and make it a different size. Press Cmd+W: the app
      quits, as Cmd+Q does. Start it again: the window has the same size and
      position.
- [ ] If you have a second display: move the window onto it and quit. Unplug
      the display and start the app: the window opens in the middle of the
      main display.

## 4. CSV files

Start the app as in section 2, with at least one expense.

- [ ] Import / Export > Export (leave the dates empty). The Mac's save
      dialog opens in Downloads with the name `pennytrack-export.csv`. Save.
      A green banner says how many expenses were exported and where. The
      file opens in Numbers or TextEdit and lists the expenses.
- [ ] Export again and save with the same name. The dialog asks whether to
      replace the file; choose Replace. The banner appears again.
- [ ] Export again and press Cancel. The page comes back with no banner.
- [ ] "Choose file" in the import part opens the Mac's open panel. Only
      `.csv` files can be chosen. Choose the file just exported and press
      Preview: the preview shows every row as a duplicate. Press Cancel.

## 5. Welcome, Your data and Settings

Start the app with a new, empty folder:

```bash
python -m pennytrack.desktop --data-folder /tmp/pennytrack-dev-welcome
```

- [ ] The window opens on "Welcome to PennyTrack", which shows where the
      database is and says nothing is sent anywhere.
- [ ] "Show the database in Finder" opens Finder with `pennytrack.db`
      selected.
- [ ] "Start using PennyTrack" opens the dashboard. Quit and start the app
      again with the same command: it opens on the dashboard.
- [ ] Settings shows Your data (with the log file), Backups, About
      PennyTrack with the version, and Report a problem.
- [ ] "Show your files in Finder" opens Your data. "Show the data folder in
      Finder" opens the folder's contents; the database and log file buttons
      select those files.
- [ ] Help > Reporting a Problem opens Settings at "Report a problem". The
      "GitHub Issues page" link opens in your default browser, not in the
      app window.
- [ ] Tab through the Welcome and Your data pages: every button can be
      reached and shows a focus outline, and VoiceOver (Cmd+F5) reads each
      button's full name.

## 6. Importing PennyTrack 1.0 data

Make a data folder that holds only the synthetic 1.0 sample file, then start
the app on it:

```bash
mkdir -p /tmp/pennytrack-dev-1-0
cp examples/sample_expenses.json /tmp/pennytrack-dev-1-0/expenses.json
python -m pennytrack.desktop --data-folder /tmp/pennytrack-dev-1-0
```

- [ ] The welcome page says "Data from PennyTrack 1.0 was found" and shows
      the file. "Import it now" is the main button.
- [ ] "Import it now" shows the preview: the file, the number of expenses,
      the total, the dates and the IDs, and "Nothing has been imported yet."
- [ ] "Import N expenses" shows a green banner and a check table in which
      every line says "Matches" with a tick. The Files part lists the JSON
      file, its copy, the database and the database backup.
- [ ] "See your expenses" lists the sample expenses with their 1.0 IDs.
- [ ] Import / Export now explains that a 1.0 import needs a database with
      no expenses, with no button.
- [ ] With a new, empty folder (`--data-folder /tmp/pennytrack-dev-1-0b`),
      Import / Export > "Choose expenses.json" opens the Mac's open dialog,
      which only offers `.json` files. Choose
      `/tmp/pennytrack-dev-1-0/expenses.json`: the same preview appears.
      Press Cancel; nothing is imported.

## 7. Backups and restore

Start the app with the folder from section 2, which has expenses:

```bash
python -m pennytrack.desktop --data-folder /tmp/pennytrack-dev
```

- [ ] The navigation has Backups between Import / Export and Settings.
- [ ] Backups > "Back up now" shows a green banner with the backup's name,
      and the table lists it as Manual with today's date and time and a size.
- [ ] Add an expense. Then "Restore" on the manual backup shows "Restore
      this backup?" with the backup's number of expenses and total next to
      your data now, and a red "Restore this backup" button.
- [ ] "Cancel" changes nothing. "Restore" again, then "Restore this backup":
      the banner gives the new number of expenses and total and names the
      safety backup. The expense added after the backup is gone.
- [ ] "Restore" on that safety backup, then "Restore this backup", brings
      the expense back (the undo).
- [ ] "Choose a backup file" opens the Mac's open dialog, which only offers
      `.db` files. Choose a backup from the backups folder (Cmd+Shift+G,
      `/tmp/pennytrack-dev/backups`): the confirmation page shows "Chosen
      file". Press Cancel.
- [ ] Tab through the Backups page: every Restore link and button can be
      reached, and VoiceOver reads each Restore link with its kind and time.

## 8. A second copy

- [ ] Start the app as in section 2. In a third Terminal tab, run the same
      three commands. An alert says "PennyTrack is already running." and
      tells you to switch to it in the Dock. Press Quit. The first window
      still works. Quit it.

## 9. The log file

- [ ] In Finder, choose Go > Go to Folder, enter
      `~/Library/Logs/PennyTrack` and open `pennytrack.log` (it opens in
      Console or TextEdit). Each run has a line ending "is starting." and,
      after a normal quit, a line ending "PennyTrack stopped.". No line
      contains an amount, a description or a category.

## 10. When the app cannot start

In Terminal:

```bash
mkdir -p /tmp/pennytrack-dev-damaged
python -c "open('/tmp/pennytrack-dev-damaged/pennytrack.db', 'w').write('not a database ' * 20)"
python -m pennytrack.desktop --data-folder /tmp/pennytrack-dev-damaged
```

- [ ] No window opens. An alert says "PennyTrack could not start.", that the
      database is damaged and that your data was not changed, with the
      buttons "Quit" and "Show Log File".
- [ ] Press "Show Log File". A Finder window opens with `pennytrack.log`
      selected, and the Terminal prompt comes back.

## 11. The built app

Quit any copy started from `.venv`, then build the app (docs/installing.md):

```bash
cd "$HOME/Developer/Pennytrack"
zsh scripts/build_app.zsh
```

- [ ] The last line starts with `DONE: built` and names the app, the
      version and the commit.

Briefcase puts the app in `build/pennytrack/macos/app/PennyTrack.app` and
signs it ad hoc. In Terminal, from the project folder:

```bash
open build/pennytrack/macos/app/PennyTrack.app --args --data-folder /tmp/pennytrack-built
```

- [ ] While it starts, PennyTrack's icon appears in the Dock and shows that
      it is opening. Within a few seconds the window appears with the
      dashboard or the welcome page. No Terminal window opens and no
      "unidentified developer" warning appears.
- [ ] The Dock shows the Harbour coin icon (a white coin on a dark teal
      tile, the same size as other apps' icons), and the first menu next to
      the Apple menu is "PennyTrack".
- [ ] PennyTrack > About PennyTrack shows the name, the version and the
      icon.
- [ ] Add an expense. Quit with Cmd+Q: the window closes and the icon leaves
      the Dock. Run the `open` command again: the expense is still there.
- [ ] While it runs, double-click `PennyTrack.app` in Finder (in
      `build/pennytrack/macos/app`). No second window or alert appears; the
      open window comes to the front.
- [ ] Help > Show Log File in Finder: the log has this run's "is starting."
      line. Quit.

Then the first real run. First time only: it creates `~/.pennytrack`, so
only do it when that folder does not hold data you would not want
PennyTrack to use. A later run only checks that the app opens on your data
and that Your data (Settings > Show your files in Finder) shows
`~/.pennytrack`, without adding anything.

- [ ] Double-click `PennyTrack.app` in Finder. It opens on the welcome page,
      and Help > Show Log File in Finder works. Your data (Settings > Show
      your files in Finder) shows the data folder `~/.pennytrack`.
- [ ] Add an expense, quit, and open it again from Finder: the expense is
      still there. Quit.

## 12. Installing, updating and removing

This uses the real `/Applications` folder, and the installed app opens on
`~/.pennytrack`. Build the app first (section 11).

- [ ] Open the built app (section 11's `open` command). While it runs,
      `zsh scripts/install_app.zsh` ends with "STOP: PennyTrack is running.
      Quit it first (Cmd+Q), then run this again. Nothing was changed."
      Quit it.
- [ ] First time only: run `zsh scripts/install_app.zsh` with no PennyTrack
      in Applications.
      It shows the new version and "Installed: none", ends with
      `DONE: installed PennyTrack ... in /Applications.`, and PennyTrack
      opens. Applications in Finder shows PennyTrack with its icon.
- [ ] Control-click its Dock icon and choose Options > Keep in Dock. Quit,
      then open it from the Dock: it opens on the same data.
- [ ] Quit, and run the install script again. It shows the installed
      version and asks "Replace it?". Answer `n`: it ends with "STOP: You
      did not answer y. Nothing was changed." and the app still opens from
      the Dock.
- [ ] Quit, run it again and answer `y`: it ends with "the replaced copy is
      in build/installed-previous.", that folder holds `PennyTrack.app`, and
      the Dock icon opens the new copy with the same data.
- [ ] After a new commit (for example after `git pull`), without building
      again, the install script stops with "The built app is from ..., but
      the project is at ...".
- [ ] `docs/installing.md` describes removing the app in Finder and lists
      what stays behind (the data folder, the log, the window position and
      `build/`).

## 13. Hardening checks

These use the installed app (section 12) and `~/.pennytrack`; none of them
changes your expenses. `tests/test_journey_desktop.py` covers the journeys
that can be automated; these are the parts only a person on a Mac can see.

- [ ] **Force quit.** Open PennyTrack. Choose Apple menu > Force Quit,
      select PennyTrack and press Force Quit. Open it again from the Dock: it
      opens normally, with no "already running" alert. Help > Show Log File
      in Finder: the log's newest lines say the last run "did not quit
      cleanly" and that the lock was taken over.
- [ ] **Sleep and wake.** With PennyTrack open, choose Apple menu > Sleep,
      wait at least a minute, and wake the Mac. In PennyTrack, go to Expenses
      and open "Add expense": the pages load, with no "Not this window" page
      and no connection error. Press Cancel.
- [ ] **A taken port.** In Terminal, start the browser mode on a throwaway
      database, which takes port 8765:

      ```bash
      cd "$HOME/Developer/Pennytrack"
      source .venv/bin/activate
      pennytrack serve --db-file /tmp/pennytrack-serve.db
      ```

      Open PennyTrack from the Dock: it opens normally, because it picks a
      free port of its own. Quit it, and stop `serve` with Ctrl+C.
- [ ] **Other programs are refused.** With PennyTrack open, in Terminal:

      ```bash
      port=$(lsof -nP -a -c PennyTrack -iTCP -sTCP:LISTEN -Fn | sed -n 's/^n127.0.0.1://p' | head -n 1)
      echo "port $port"
      curl -s -o /dev/null -w '%{http_code}\n' "http://127.0.0.1:$port/"
      ```

      It prints a port number and then `403`. In Safari, open
      `http://127.0.0.1:` followed by that port number: the page says "Not
      this window". PennyTrack's own window keeps working.
- [ ] **Keyboard only.** Turn on System Settings > Keyboard > Keyboard
      navigation. In PennyTrack, use only Tab, Shift+Tab, Return and Space on
      Your data, Backups, a restore confirmation page (press Cancel there),
      Import / Export's "Import from PennyTrack 1.0" part and Settings. Every
      link and button can be reached, the focus ring is always visible, and
      nothing traps the focus.
- [ ] **VoiceOver.** Turn VoiceOver on with Cmd+F5. On the same pages, it
      reads each page's heading, every button and link by its name, and the
      backup kinds and check results as words. In the menu bar it reads
      PennyTrack, Edit, View, Window and Help items by their names.
      Turn VoiceOver off with Cmd+F5.

## Run log

| Date | macOS | Sections | Result | Notes |
|---|---|---|---|---|
| 2026-12-21 | 26.3.1 | 11 (build), 12 | Pass | Step 20: built from b8b7378 with the Step 20 files not yet committed. The install stopped while PennyTrack ran, installed it, changed nothing after "n" and replaced it after "y", keeping the old copy. No App Management prompt. |
| 2026-12-21 | 26.3.1 | 11 (build), 12 (replace), 13 | Pass | Step 21: built from 98c808b (clean) and installed. Force quit and reopen, sleep and wake, a taken port (and a clean Ctrl+C in `serve`), `curl` refused with 403 and Safari's "Not this window", keyboard only and VoiceOver on the new pages. |
| 2026-12-21 | 26.3.1 (a) | 2 to 13 | Pass | Step 23: built from 7cb1b9d (clean), signature ad hoc and verified, arm64; installed with `y`, the replaced copy kept in `build/installed-previous`, and `diff` confirmed the installed app is that build. Sections 2 to 13 run by the owner's team on this Mac against that build and reported as all passing, with nothing out of place. The first-time-only items (section 11's first real run and section 12's install into an empty Applications) were not repeated, to keep `~/.pennytrack` and the installed app as they were. |
