# PennyTrack user guide

PennyTrack keeps track of your spending on your own Mac. This guide is in
three parts:

- **[Getting PennyTrack](#getting-pennytrack)** covers downloading the app,
  opening it the first time, updating it and removing it.
- **[Everyday use](#everyday-use)** covers using PennyTrack.app. Nothing in
  it needs Terminal.
- **[For developers](#for-developers)** covers building the app from its
  source code, and the terminal menu, browser mode and commands that come
  with the project.

The [changelog](../CHANGELOG.md) lists what each version adds.

## Getting PennyTrack

### What you need

- A Mac with Apple silicon (an M1 chip or newer). Macs with an Intel
  processor are not supported. PennyTrack has been tested on macOS 26 Tahoe.
- An administrator of the Mac, once, to allow PennyTrack the first time it
  opens (see [Opening it the first time](#opening-it-the-first-time)).

PennyTrack does not need an internet connection, an account or any other
software.

### Downloading

1. Open PennyTrack's
   [latest release](https://github.com/Kingsley-Htut/Pennytrack/releases/latest)
   on GitHub.
2. Under **Assets**, click the zip file whose name starts with `PennyTrack`
   and ends with `macOS-arm64.zip`. The numbers in its name are the
   version, for example `PennyTrack-3.1.0-macOS-arm64.zip`. Your browser
   saves it, usually in your Downloads folder.
3. Open your Downloads folder in Finder. If you see the zip file rather than
   PennyTrack, double-click the zip file: PennyTrack appears next to it.
4. Drag **PennyTrack** onto **Applications** in the Finder sidebar.
5. Open PennyTrack from Applications. The first time, macOS asks you to allow
   it, as described next.

### Opening it the first time

PennyTrack is not notarised: Apple has not checked it, because that needs a
paid Apple developer membership. So the first time you open it, macOS stops
it and you allow it once. These are the messages on macOS 26:

1. macOS says **“PennyTrack.app” Not Opened**: "Apple could not verify
   “PennyTrack.app” is free of malware that may harm your Mac or compromise
   your privacy." Click **Done** (not Move to Bin).

   ![The message “PennyTrack.app” Not Opened, with the buttons Done and Move
   to Bin](images/first-open-not-opened.png)

2. Open **System Settings** (from the Apple menu), click **Privacy &
   Security** and scroll down to **Security**. It says "“PennyTrack.app” was
   blocked to protect your Mac." Click **Open Anyway** next to it.

   ![Privacy & Security in System Settings: “PennyTrack.app” was blocked to
   protect your Mac, with an Open Anyway button](images/first-open-privacy-security.png)

3. macOS asks **Open “PennyTrack.app”?**. Click **Open Anyway**. Click it
   with the mouse: the highlighted button is **Move to Bin**, so pressing
   Return would move PennyTrack to the Bin.

   ![The message Open “PennyTrack.app”?, with the buttons Move to Bin, Open
   Anyway and Done](images/first-open-confirm.png)

4. macOS asks for an administrator's Touch ID or password. Use Touch ID, or
   click **Use Password…** and type your Mac's password. If your account is
   not an administrator, ask the person who is to do this step.

   ![Privacy & Security asks to approve with an administrator's Touch ID or
   password](images/first-open-approve.png)

PennyTrack opens. From then on it opens like any other app, with no
messages. The first time, it shows a welcome page (see
[The first time you open it](#the-first-time-you-open-it)).

If you clicked Move to Bin by mistake, take PennyTrack out of the Bin (or
download it again) and start again.

### Checking the download

This is optional. The release page also has a file ending in `.sha256` that
holds the zip file's checksum, a fingerprint that changes if even one byte of
the download is different. Checking it shows that your download is complete
and is the file that was published.

1. From the release page, download the `.sha256` file as well, into the same
   folder as the zip file (usually Downloads).
2. Open Terminal: press Cmd+Space, type `Terminal` and press Return.
3. Paste this line and press Return:

   ```bash
   cd ~/Downloads && shasum -a 256 -c PennyTrack-*-macOS-arm64.zip.sha256
   ```

4. It prints the zip file's name followed by `OK`. If it prints `FAILED`,
   delete both files and download them again. If it says the zip file does
   not exist, your browser has unpacked and removed it: download the zip
   file again and check it before you unpack it. If it says
   `no matches found`, the `.sha256` file is not in your Downloads folder.

### Updating to a new version

PennyTrack does not update itself. To install a newer version:

1. Quit PennyTrack (Cmd+Q).
2. Download the newer zip file as in [Downloading](#downloading).
3. Drag the new **PennyTrack** onto **Applications** and choose **Replace**.
4. Open PennyTrack. macOS may ask you to allow the new copy, as in
   [Opening it the first time](#opening-it-the-first-time).

Your expenses, budgets, settings and backups are kept, because they are not
inside the app. If you go back to an older version, it refuses to open data
that a newer version has already upgraded, and says so; your data is not
changed.

### Removing PennyTrack

To remove the app only: quit PennyTrack, open Applications in Finder and
drag PennyTrack to the Bin. If it is in the Dock, Control-click its icon and
choose Options > Remove from Dock. Your data stays on your Mac, so
installing PennyTrack again brings everything back.

To remove your data as well, which deletes every expense for good: first
copy a backup somewhere else if you might want it again (see
[Backups and restoring](#backups-and-restoring)). Then:

1. In Finder choose Go > Go to Folder, type `~/.pennytrack` and press
   Return. Move that folder to the Bin. It holds your data and backups.
2. In the same way, go to `~/Library/Logs/PennyTrack` and move that folder
   to the Bin. It holds PennyTrack's log.
3. In the same way, go to `~/Library/Caches` and to `~/Library/WebKit`. In
   each, move the folder named `io.github.kingsley-htut.pennytrack` to the
   Bin. They hold what macOS keeps for PennyTrack's window.
4. The window's size and position are kept by macOS. To remove them too,
   paste this line into Terminal and press Return:

   ```bash
   defaults delete io.github.kingsley-htut.pennytrack
   ```

Then empty the Bin.

## Everyday use

### Opening and quitting PennyTrack

Open PennyTrack from the Dock, or from the Applications folder in Finder.
macOS shows the app as opening for a moment, then the window appears with the
dashboard already drawn. The first time, the window is 1200 by 800 points in
the middle of the screen. After that it opens where you left it, at the size
you left it. It cannot be made smaller than 800 by 600 points, and if it
would open off every screen, for example after you unplug a display, it opens
in the middle of the main screen instead.

![PennyTrack's window showing the dashboard with synthetic data for
December 2026](images/app-dashboard.png)

- **Opening it again** while it runs brings its window to the front. Only one
  PennyTrack runs at a time.
- **Closing the window** (the red button or Cmd+W) quits PennyTrack, the same
  as Cmd+Q. It does not ask first: every change is saved as soon as you press
  its button, so there is nothing left to save.
- **Light and dark** follow your Mac's appearance setting.
- **Full screen:** the green button, or View > Enter Full Screen
  (Control+Cmd+F).
- **Links to websites**, such as the GitHub Issues page, open in your default
  browser, not inside PennyTrack.

To keep PennyTrack in the Dock, Control-click its icon while it is open and
choose Options > Keep in Dock.

### The menu bar

| Menu | Item (shortcut) | What it does |
|---|---|---|
| PennyTrack | About PennyTrack | Shows the name and version |
| | Settings... (Cmd+,) | Opens the Settings page |
| | Hide PennyTrack (Cmd+H), Hide Others (Option+Cmd+H), Show All | As in every Mac app |
| | Quit PennyTrack (Cmd+Q) | Quits |
| Edit | Undo (Cmd+Z), Redo (Shift+Cmd+Z), Cut (Cmd+X), Copy (Cmd+C), Paste (Cmd+V), Select All (Cmd+A) | Work in every text box |
| View | Reload (Cmd+R) | Loads the page again |
| | Enter Full Screen (Control+Cmd+F) | As in every Mac app |
| Window | Minimize (Cmd+M), Zoom, Close (Cmd+W) | Close quits PennyTrack |
| Help | Reporting a Problem | Opens "Report a problem" in Settings |
| | Show Log File in Finder | Shows the log file in Finder. Missing when PennyTrack could not write its log file |

### The first time you open it

Until you add your first expense, PennyTrack opens on a welcome page instead
of the dashboard. It says where your expenses are stored, with a button to
show that file in Finder, and that PennyTrack backs up your data once a day.
Press **Start using PennyTrack** to go to the dashboard; the welcome page then
does not come back.

If your data folder holds data from PennyTrack 1.0 (`expenses.json`), the
welcome page says so and offers **Import it now**. See
[Moving from PennyTrack 1.0](#moving-from-pennytrack-10).

### A tour of the pages

Every page has the same header: the PennyTrack name (a link to the
dashboard), an **Add expense** button and links to the pages. In a narrow
window the links are behind a **Menu** button. Every page works with the
keyboard alone and with VoiceOver.

- **Dashboard** shows one month: what was spent, how many expenses, the
  average, the overall budget, and the budgets that need attention. Its
  charts show spending by category, budget progress, spending over time (up to
  24 months) and one month compared with another. Choose the months at the
  top and press **Show**. Each chart has a sentence that sums it up and a
  table with every figure.
- **Expenses** lists every expense, newest first, 25 to a page, with search,
  filters and sorting (see [below](#search-filter-and-sort)). Each row has
  an Edit and a Delete link for that expense.

  ![The expenses list](images/expenses.png)

- **Budgets** shows each budget for a month with a bar, the amount spent and
  left, and its status: **OK** below 80%, **Approaching** from 80% to 100%,
  and **Exceeded** above 100%. The status is always a word and a shape, never
  only a colour. **Add budget** sets a monthly budget for a category, or an
  overall one, from a month you choose. Each budget can be changed or stopped
  from a month you choose onward; earlier months keep their amounts, and
  nothing rolls over. **Budget changes** lists every change.

  ![Budgets for December 2026](images/budgets.png)

- **Reports** gives the count, total, average, smallest and largest amount,
  totals by category and totals by month for any date range, with a link
  to export the same expenses as a CSV file.
- **Categories** lists every category: whether it is a default, one you
  added, or one that only comes from your expenses, and how many expenses use
  it, with a link to them. **Add category** adds your own.
- **Import / Export** exports and imports CSV files, and imports PennyTrack
  1.0 data (see [CSV files](#csv-files)).
- **Backups** lists your backups, makes one now and restores one (see
  [Backups and restoring](#backups-and-restoring)).
- **Settings** sets the currency symbol, and shows your data, the backup
  rules, the version and how to report a problem (see [Settings](#settings)).

### Adding an expense

Press **Add expense** at the top of any page. The form asks for:

1. **Date.** Today is filled in.
2. **Amount**, for example `45.9` or `45.90`. It must be more than zero, can
   have at most two decimal places and cannot be more than 999,999,999.99.
   Amounts are never rounded for you.
3. **Category**, chosen from the list. To use a new one, add it on the
   Categories page first.
4. **Description**, which cannot be empty or contain tabs or other control
   characters.

If something is wrong, the form keeps what you typed and says what to fix
next to each field. When it is saved, PennyTrack says so with the new
expense's ID, such as "Expense EXP-0001 added."

![The Add expense form in a narrow window](images/add-expense-narrow.png)

The default categories are Food, Transport, Housing, Utilities, Health,
Entertainment, Shopping and Other.

### Editing and deleting an expense

On the Expenses page, each row has an **Edit** and a **Delete** link, such
as "Edit EXP-0001". Editing
opens the same form with the current values. Deleting shows the expense and
asks you to confirm; a confirmed delete cannot be undone, except by restoring
a backup.

### Search, filter and sort

The Expenses page has these fields above the list. All of them are optional;
press **Apply** to use them and **Clear** to start again.

| Field | What it does |
|---|---|
| Search | Finds expenses whose ID, description or category contains the text, ignoring capital letters |
| From and To | Dates to include, both included. To cannot be before From |
| Category | One whole category, ignoring capital letters |
| Minimum amount and Maximum amount | Amounts to include, both included. The maximum cannot be below the minimum |
| Sort by and Order | Date or Amount, and "Newest or highest first" or "Oldest or lowest first" |

Every field you fill in must match. Expenses with the same date or amount are
always listed by ID, lowest first, so the order is the same every time.

### CSV files

CSV files open in spreadsheet programs such as Numbers and Excel.

**Exporting.** On the Import / Export page, choose a date range or leave it
empty for every expense, and press **Download CSV**. The Mac's save dialog
opens in Downloads with the name `pennytrack-export.csv`; it asks before
replacing a file. When the file is saved, the page says how many expenses it
holds and where it is. Cancel saves nothing. On the Reports page,
"Download these expenses as CSV" exports its date range the same way.

The columns are `id`, `date`, `amount`, `category` and `description`, ordered
by date and then ID. Amounts keep two decimal places. Text that starts with
`=`, `+`, `-` or `@` gets an apostrophe in front, so a spreadsheet shows it
instead of running it as a formula. Exports are plain, unencrypted text.

**Importing.** On the Import / Export page, choose a CSV file and press
**Preview import**. PennyTrack lists every row with an error, the duplicates
of expenses you already have and the new expenses, and saves nothing until
you press one of the import buttons. If any row has an error, nothing can be
imported: fix the file and try again. Before an import is saved, PennyTrack
makes a backup of your data. The file format is in
[csv-import.md](csv-import.md).

### Moving from PennyTrack 1.0

PennyTrack 1.0 kept expenses in a file called `expenses.json`. PennyTrack can
copy them in, once, into a database that has no expenses yet:

1. On the welcome page press **Import it now**, or on the Import / Export
   page, under "Import from PennyTrack 1.0", press **Choose expenses.json**
   and choose the file.
2. A preview shows the file, the number of expenses, the total, the dates and
   the IDs. Nothing is imported yet. Press the import button, or **Cancel**.
3. PennyTrack backs up your database, copies the expenses in, reads them back
   and shows a check table: the number of expenses, the total and the IDs, in
   the file and in PennyTrack, each marked **Matches** or **Does not match**.

The 1.0 file itself is never changed; a copy of it is kept beside it. If the
file changed after the preview, nothing is imported and a new preview is
shown. Once you have added expenses, a 1.0 file can no longer be imported, and
the page says so.

### Backups and restoring

![The Backups page with one automatic backup](images/app-backups.png)

PennyTrack makes these backups of your data in the `backups` folder of your
data folder:

| Kind | Made | Kept |
|---|---|---|
| Automatic | Once a day, when PennyTrack opens | The newest 10 |
| Manual | When you press **Back up now** on the Backups page | All of them: PennyTrack never deletes these |
| Safety | Before every restore, of the data you had then | The newest 10 |
| Import | Before every CSV or 1.0 import is saved, next to the database | The newest 5 |

The Backups page lists them all, newest first, with their kind, date and
size. If today's automatic backup failed, the dashboard says so, with a link
to the Backups page, until you make one with **Back up now**.

**Restoring a backup** replaces all your current data with the backup:

1. On the Backups page, press **Restore** on the backup's row. To use a
   backup kept somewhere else, such as on an external drive, press
   **Choose a backup file** instead.
2. PennyTrack checks the backup first. A damaged backup, one from a newer
   PennyTrack or a file that is not a PennyTrack backup is refused, and
   nothing changes.
3. A confirmation page shows the backup's kind and date, and its number of
   expenses and total next to your data now. Press **Restore this backup**,
   or **Cancel**.

   ![The confirmation page before a restore](images/app-restore.png)

4. PennyTrack makes a safety backup of your current data, then restores. The
   page names the safety backup: restore it to undo the restore.

**Keeping a copy somewhere else.** Backups are on the same disk as your data.
To protect against losing the Mac or its disk, copy a backup file now and
then to an external drive: on the Your data page, press **Show the data
folder** in Finder, open `backups`, and copy the newest file. Time Machine
also backs up the data folder if it backs up your home folder.

### Your data and where it lives

Everything PennyTrack stores is on this Mac, in your data folder,
`~/.pennytrack` (the `.pennytrack` folder in your home folder; Finder hides
folders whose names start with a dot). Settings shows the paths, and
**Show your files in Finder** opens the Your data page, which has a button
to show each one in Finder.

| File | What it is |
|---|---|
| `pennytrack.db` | The database: every expense, category, budget and setting |
| `pennytrack.db.lock` | Marks the database as in use while PennyTrack runs. Harmless; leave it |
| `backups/` | Automatic, manual and safety backups, named like `pennytrack-automatic-20261221-091200+1100.db` |
| `pennytrack.db.pre-import-0001.bak` and so on | The backups made before imports |
| `pennytrack.db.v1.bak` and so on | A backup made before a newer PennyTrack upgrades the database's format |
| `expenses.json` and `expenses.json.pre-sqlite.bak` | PennyTrack 1.0's data and its copy, if you had 1.0 |

The log file is kept apart, in `~/Library/Logs/PennyTrack/pennytrack.log`
(see [Version, problems and the log file](#version-problems-and-the-log-file)).

Your data is not encrypted: anyone who can read your home folder can read it.
There is no account, and PennyTrack sends nothing anywhere.

### Settings

Open Settings from the navigation, or with Cmd+, from anywhere.

- **Currency symbol** is shown before amounts on the pages, such as `$` or
  `€`, at most 5 characters. It is for display only: amounts are never
  converted, and CSV files keep plain numbers.
- **Your data** shows the data folder, the database and the log file.
- **Backups** shows the backup rules and the backups folder.
- **About PennyTrack** shows the version.
- **Report a problem** says what to write down and links to PennyTrack's
  GitHub Issues page, which opens in your browser.

### Version, problems and the log file

- **The version** is under PennyTrack > About PennyTrack, and in Settings.
- **The log file** records what PennyTrack did and any errors, with the time.
  It never holds amounts, descriptions or categories. It does show folder
  paths such as `/Users/<name>/.pennytrack`, which include your Mac account
  name, so replace the name before you share the log in public, for example
  in a GitHub issue. Help > Show Log File in Finder shows it. It is at most 1 MB; older entries
  move to up to 4 older files beside it, `pennytrack.log.1` to
  `pennytrack.log.4`, and the oldest are then deleted.
- **Reporting a problem:** Help > Reporting a Problem opens Settings at
  "Report a problem", which says what to write down and where to send it.

### Messages and what to do

| Message | What to do |
|---|---|
| "PennyTrack is already running." | Another PennyTrack is open: switch to it in the Dock, or quit it and open PennyTrack again. If it names the terminal menu or `pennytrack serve`, quit that first. |
| "PennyTrack could not start." | The message says why and what to do, and whether your data was changed (it says "Your data was not changed." when it was not). **Show Log File** shows the details. |
| "The database ... is damaged and cannot be used." | PennyTrack has not changed the file. Quit PennyTrack. In Finder, choose Go > Go to Folder, type `~/.pennytrack` and press Return. Rename `pennytrack.db` to `pennytrack-damaged.db`, copy the newest file from `backups`, rename the copy to `pennytrack.db`, and open PennyTrack again. |
| "... was made by a newer version of PennyTrack" | The database or backup comes from a newer PennyTrack than the one you opened. Install the newer version again (see [Updating to a new version](#updating-to-a-new-version)). Your data was not changed. |
| "The database ... is busy" | Another program, such as a database browser, is using the file. Close it, wait a moment and try again. Nothing was saved. |
| "PennyTrack cannot save changes: the database ... is read-only" | In Finder, choose File > Get Info on the file and check that it is not Locked and that you can Read & Write. |
| "The disk is full, so nothing was saved" | Free some space on the Mac and try again. |
| "The database ... is missing" | The file was moved, renamed or deleted while PennyTrack ran. Put it back, or quit PennyTrack and open it again to start a new, empty database. |
| A warning that the automatic backup failed, on the dashboard | Go to Backups and press **Back up now**. If that fails too, the message says why. |
| "PennyTrack ran into an unexpected problem." | Go back and try again. The details are in the log file. If it keeps happening, report it (Help > Reporting a Problem). |
| "PennyTrack stopped because of an error." | Every change saved before the error is kept. Open PennyTrack again; the details are in the log file. |
| "This form has expired" | Reload the page (Cmd+R) and try again. |
| "Not this window" in a web browser | PennyTrack's pages only open in its own window. Open PennyTrack from the Dock or Applications. |

## For developers

Everything in this part needs Terminal and the project folder. It is not
needed for everyday use.

### Building, installing and updating the app

Instead of [downloading](#downloading) PennyTrack, you can build
PennyTrack.app on your Mac from this project; two scripts build it and
install it in Applications. [installing.md](installing.md) explains
building, installing, keeping it in the Dock, updating, going back to the
previous copy and removing it. In short, from the project folder:

```bash
source .venv/bin/activate
python -m pip install -r requirements-desktop.txt
zsh scripts/build_app.zsh
zsh scripts/install_app.zsh
```

To remove the app, quit it and drag it from Applications to the Bin. Your
data stays in `~/.pennytrack`, so installing it again brings everything back.

### Trying the app without your data

While working on the code, the app can run from `.venv` on a throwaway data
folder, so it never touches `~/.pennytrack`:

```bash
python scripts/make_demo_database.py /tmp/pennytrack-try/pennytrack.db
python -m pennytrack.desktop --data-folder /tmp/pennytrack-try
```

The first line needs the folder to exist (`mkdir -p /tmp/pennytrack-try`).
Quit the window with Cmd+Q. The built app accepts the same option:
`open /Applications/PennyTrack.app --args --data-folder /tmp/pennytrack-try`.

### Installing the project

You need Python 3.11 or newer.

```bash
git clone https://github.com/Kingsley-Htut/Pennytrack.git
cd Pennytrack
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -e .
```

The terminal menu, browser mode and the commands below work on macOS, Linux
and Windows. Only one PennyTrack can use a database at a time: the app, the
menu, `pennytrack serve`, `migrate-json` and `import-csv --apply` each take
the database's lock, and a second one stops with a message naming the first
(on Windows there is no lock).

### The terminal menu

```bash
python -m pennytrack
```

PennyTrack prints the database it is using, then the menu. It uses the same
database as the app, `~/.pennytrack/pennytrack.db`, so quit the app first. To
keep experiments away from your real data, point it at another file:

```bash
python -m pennytrack --data-file demo.db
```

| Option | What it does |
|---|---|
| 1 | Add an expense |
| 2 | View all expenses |
| 3 | View one expense by ID |
| 4 | Search, filter and sort |
| 5 | Edit an expense |
| 6 | Delete an expense |
| 7 | Reports |
| 8 | Export to CSV |
| 9 or `q` | Quit |

An unknown choice prints a message and shows the menu again. Ctrl+C also exits
cleanly. Press Enter to skip any question marked optional.

#### Adding an expense in the menu

You are asked for the date (`YYYY-MM-DD`; Enter for today), the amount, the
category and the description, with the same rules as the app's form. At the
category question, type a number from the list or a new name; a name that
matches an existing category ignoring case uses the existing spelling. If an
answer is invalid, only that question is asked again. Nothing is saved until
all four answers are accepted, and PennyTrack then prints the new ID such as
`Added EXP-0001.`

#### Viewing, searching, editing and deleting

- **View all** prints a table and a count, or `No expenses recorded yet.`
- **View by ID** asks for an ID such as `EXP-0001` and shows every field. IDs
  can be typed in lower case.
- **Search, filter and sort** asks the same questions as the app's fields, in
  order: search text, From and To dates, category, minimum and maximum
  amount, sort by `date` (default) or `amount`, and order `asc` (default) or
  `desc`. If nothing matches you see `No matching expenses.`
- **Edit** shows the current values; for each field press Enter to keep it
  or type a new one. If you change nothing, PennyTrack says
  `No changes made.`
- **Delete** shows the expense; type `yes` (or `y`) to confirm. Anything else
  cancels.

#### Reports in the menu

Option 7 asks for an optional From and To date, then prints the summary
(count, total, average, smallest and largest amount), totals by category
(largest first) and totals by month (oldest first). The total is exact; the
average is rounded half-up to two decimal places. If there are no expenses in
the range you see `No expenses to report.`

#### Exporting from the menu

Option 8 asks for an optional From and To date and a file name.

- Press Enter at the file name for `pennytrack-export.csv` in the folder you
  started PennyTrack from.
- The file name must end in `.csv`. A missing extension is added, and quotes
  pasted from Windows Explorer are removed.
- The folder must already exist; PennyTrack does not create folders.
- If the file exists, PennyTrack asks you to type `yes` to overwrite it. The
  old file is replaced only after the new one has been written in full.

The file is the same as the app's export: UTF-8 with a byte order mark, so
Excel shows accented characters correctly.

### Browser mode: `pennytrack serve`

The pages also run in a web browser, as in 2.0, for development and as a
fallback. Quit the app first, then:

```bash
pennytrack serve
```

`python -m pennytrack serve` does the same. PennyTrack checks the database,
then prints:

```text
PennyTrack 3.0.0 web app
Database: /Users/you/.pennytrack/pennytrack.db
Open http://127.0.0.1:8765/ in your browser.
Only this computer can reach it, and there is no login.
Press Ctrl+C to stop.
```

Open the address in your browser. In Terminal you can hold Command and
double-click it. Leave the Terminal window open while you use it, and press
Ctrl+C in it when you are done. PennyTrack then prints `PennyTrack stopped.`

- `--db-file demo.db` uses another database, as `--data-file` does for the
  menu.
- `--port 8766` uses another port, for example when 8765 is busy. Any port
  from 1024 to 65535 is allowed.

Browser mode has every page except Backups and the 1.0 import. It never
opens on the welcome page, Your data has no Finder buttons, and Export is a
download, as in 2.0. It listens only on 127.0.0.1 and only
answers addresses that start with `http://127.0.0.1:` or
`http://localhost:`, which stops other websites you have open from reading
your data. It has no login, and unlike the app it does not refuse other
programs on your Mac (see [SECURITY.md](../SECURITY.md)). If you restart it
while a page is open, the next form you send asks you to reload the page.

The JSON API under `/api/` offers the same features to scripts. See
[api.md](api.md).

### Moving 1.0 data from the terminal

`pennytrack migrate-json` does what the app's 1.0 import does. Without
options it reads `~/.pennytrack/expenses.json` and creates
`~/.pennytrack/pennytrack.db`; `--json-file` and `--db-file` choose other
files. To try it on the synthetic sample file:

```bash
cp examples/sample_expenses.json /tmp/sample_expenses.json
pennytrack migrate-json --json-file /tmp/sample_expenses.json --db-file /tmp/pennytrack-sample.db
```

```text
Migration complete. Your 1.0 JSON file was not changed.

  JSON file:    /tmp/sample_expenses.json
  JSON backup:  /tmp/sample_expenses.json.pre-sqlite.bak
  Database:     /tmp/pennytrack-sample.db
  Expenses:     13
  Total:        4020.04
  IDs:          EXP-0001 to EXP-0013

Verified: every expense was read back from the database and matched
the JSON file (ID, date, amount, category and description) before
the copy was committed.
```

The migration only runs into a new or empty database, so running it a second
time changes nothing and says so. New expenses get IDs after the highest 1.0
ID. The menu, `serve` and `import-csv` refuse to start while 1.0 data waits
to be moved, and say to run `pennytrack migrate-json`.

### Importing CSV from the terminal

```bash
pennytrack import-csv expenses.csv           # preview; saves nothing
pennytrack import-csv expenses.csv --apply   # save the import
```

The rules are the same as the app's import; see [csv-import.md](csv-import.md).

### Command-line messages

| Message | What to do |
|---|---|
| `Error: Found 1.0 data in ...` | Run `pennytrack migrate-json` once, then run the command again. |
| `Error: ... is not a SQLite database` | `--data-file` and `--db-file` must name a database, never a JSON file. |
| `Error: PennyTrack is already using ...` | Another PennyTrack, named in brackets, has this database open: quit it (the app with Cmd+Q, or Ctrl+C in its Terminal window), then try again. A PennyTrack that crashed does not block it. |
| `Error: port 8765 is already in use` | `pennytrack serve` may still be running in another Terminal window: press Ctrl+C there. Or use another port, such as `pennytrack serve --port 8766`. |
| `Error: --data-file only applies to the menu` | With `serve`, `import-csv` or `migrate-json`, name the database with `--db-file` after the command. |
| `Cannot export to ...` | Another program such as Excel probably has the file open. Close it and try again. |
| `Folder does not exist` | Create the folder first, or choose a file name in an existing folder. |
| `The file name must end in .csv` | Exports only write `.csv` files, so they can never overwrite your database. |
| Odd `?` characters on screen | Your console cannot show some characters. They are shown as `?` on screen only; stored data is not changed. |
| `Wrong address` in the browser | Open the address that `pennytrack serve` printed, such as `http://127.0.0.1:8765/`. |
| `command not found: pennytrack` | Activate the virtual environment, or run `python -m pip install -e .` once in the project folder. `python -m pennytrack` works either way. |
