# PennyTrack user guide

## Installation

You need Python 3.11 or newer.

```bash
git clone https://github.com/Kingsley-Htut/Pennytrack.git
cd Pennytrack
python -m venv .venv
.venv\Scripts\activate           # macOS / Linux: source .venv/bin/activate
python -m pip install -e .
```

## Starting PennyTrack

```bash
python -m pennytrack
```

PennyTrack prints the database it is using, then the menu. To keep
experiments away from your real data, point it at another file:

```bash
python -m pennytrack --data-file demo.db
```

Your expenses are stored in `~/.pennytrack/pennytrack.db` by default. The
database and its folder are created when PennyTrack first starts.

Each time it starts, PennyTrack checks the database for damage. If the file
disappears while PennyTrack is running, PennyTrack says so and does not make
a new, empty one in its place.

If you have data from 1.0, PennyTrack asks you to run `pennytrack migrate-json`
first. This copies your expenses into the database and does not change your
JSON file.

## Using the web app

The web app has everything the menu has, plus a dashboard with charts,
budgets and alerts, CSV import and settings. Start it in Terminal:

```bash
pennytrack serve
```

`python -m pennytrack serve` does the same. PennyTrack checks the database,
then prints:

```text
PennyTrack 1.0.0 web app
Database: /Users/you/.pennytrack/pennytrack.db
Open http://127.0.0.1:8765/ in your browser.
Only this computer can reach it, and there is no login.
Press Ctrl+C to stop.
```

Open the address in your browser. In Terminal you can hold Command and
double-click it. Leave the Terminal window open while you use the web app,
and press Ctrl+C in it when you are done. PennyTrack then prints
`PennyTrack stopped.`

- `--db-file demo.db` uses another database, as `--data-file` does for the
  menu.
- `--port 8766` uses another port, for example when 8765 is busy. Any port
  from 1024 to 65535 is allowed.

The web app and the menu use the same database, so you see the same expenses
in both. The web app listens only on 127.0.0.1, which means other computers
cannot reach it. It has no login: anyone using your computer account can open
it while it runs.

The web app only answers addresses that start with `http://127.0.0.1:` or
`http://localhost:`. This stops other websites you have open from reading your
data. Each port has its own session, so two web apps on different ports can be
used side by side.

If you restart PennyTrack while a page is open, the next form you send asks
you to reload the page. Reload it and try again.

## The menu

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

## Adding an expense

You are asked for four things:

1. **Date** as `YYYY-MM-DD`. Press Enter for today.
2. **Amount**, for example `45.9` or `45.90`. It must be greater than zero, can
   have at most two decimal places and cannot exceed 999,999,999.99.
3. **Category.** A numbered list is shown. Type a number to pick one, or type a
   new name to create a category. A name that matches an existing category
   ignoring case uses the existing spelling.
4. **Description**, which cannot be empty.

If an answer is invalid, only that question is asked again. Nothing is saved
until all four answers are accepted, and PennyTrack then prints the new ID
such as `Added EXP-0001.`

The default categories are Food, Transport, Housing, Utilities, Health,
Entertainment, Shopping and Other. A custom category appears in the list only
while at least one expense uses it.

## Viewing expenses

- **View all** prints a table and a count, or `No expenses recorded yet.`
- **View by ID** asks for an ID such as `EXP-0001` and shows every field. IDs
  can be typed in lower case.

## Search, filter and sort

Option 4 asks these questions in order. All of them are optional.

| Question | Behaviour |
|---|---|
| Search text | Matches expenses whose ID, description or category contains the text, ignoring case. |
| From date / To date | Inclusive date range. `To` cannot be before `From`. |
| Category | Must match a category exactly, ignoring case. |
| Minimum / Maximum amount | Inclusive amount range. The maximum cannot be below the minimum. |
| Sort by | `date` (default) or `amount`. |
| Order | `asc` (default) or `desc`. |

All the criteria you give must match. Expenses with the same date or amount
are always listed by ID number, lowest first, even in descending order, so the
output is predictable. Nothing here changes your stored data. If nothing
matches you see `No matching expenses.`

## Editing an expense

Enter the ID and the current values are shown. For each field press Enter to
keep the current value or type a new one. The category question works like
the one when adding. If you change nothing, PennyTrack says `No changes made.`
The expense keeps its ID and its position in the list.

## Deleting an expense

Enter the ID and the expense is shown. Type `yes` (or `y`) to confirm.
Anything else cancels and nothing is deleted.

## Reports

Option 7 asks for an optional From and To date, then prints:

- **Summary:** number of expenses, total, average, smallest and largest amount.
  The total is exact; the average is rounded half-up to two decimal places.
- **By category:** count and total per category, largest total first. Categories
  that differ only in capital letters are counted together.
- **By month:** count and total per calendar month (`YYYY-MM`), oldest first.

If there are no expenses in the range you see `No expenses to report.`

## Exporting to CSV

Option 8 asks for an optional From and To date and a file name.

- Press Enter at the file name for `pennytrack-export.csv` in the folder you
  started PennyTrack from.
- The file name must end in `.csv`. A missing extension is added, and quotes
  pasted from Windows Explorer are removed.
- The folder must already exist; PennyTrack does not create folders.
- If the file exists, PennyTrack asks you to type `yes` to overwrite it. The
  old file is replaced only after the new one has been written in full.

The columns are `id`, `date`, `amount`, `category` and `description`, ordered
by date and then ID. The file is UTF-8 with a byte order mark, so Excel shows
accented characters correctly. Amounts keep two decimal places. Category and
description text that starts with `=`, `+`, `-` or `@` gets a leading
apostrophe so a spreadsheet does not run it as a formula.

Exports are plain, unencrypted text. Do not commit them.

## Backing up your data

Quit the menu and stop the web app with Ctrl+C, then copy `pennytrack.db`
(the path is printed when it starts). PennyTrack saves a copy next to the
database before each import and each upgrade, with `.bak` at the end of the
name, but it does not make regular backups for you.

## Troubleshooting

| Problem | What to do |
|---|---|
| `Error: Found 1.0 data in ...` at startup | Run `pennytrack migrate-json` once, then start PennyTrack again. |
| `Error: ... is not a SQLite database` | `--data-file` must name a database. To copy a 1.0 JSON file into one, run the command shown in the message. |
| `Cannot export to ...` | Another program such as Excel probably has the file open. Close it and try again. |
| `Folder does not exist` | Create the folder first, or choose a file name in an existing folder. |
| `The file name must end in .csv` | Exports only write `.csv` files, so they can never overwrite your JSON data. |
| `Amount cannot have more than 2 decimal places` | Amounts are never rounded for you. Enter two decimal places at most. |
| `Date must be in YYYY-MM-DD format` | Use four-digit year, two-digit month and day, for example `2026-12-10`. |
| Odd `?` characters on screen | Your console cannot show some characters. They are shown as `?` on screen only; stored data is not changed. |
| `Error: port 8765 is already in use` | PennyTrack may still be running in another Terminal window: press Ctrl+C there. Or start it on another port, such as `pennytrack serve --port 8766`. |
| `Error: --data-file only applies to the menu` | With `serve`, name the database with `--db-file`, as the message shows. |
| `This form has expired` in the browser | PennyTrack was restarted after the page was opened. Reload the page and try again. |
| `The database ... is damaged and cannot be used` | The file is no longer a readable database. PennyTrack has not changed it. Put a backup copy in its place. Before each import and each upgrade, PennyTrack saves a copy next to it, with `.bak` at the end of the name. |
| `The database ... is busy` | Another program, such as a database browser or a second PennyTrack command, is using the file. Close it, wait a moment and try again. |
| `PennyTrack cannot save changes: the database ... is read-only` | The file or its folder cannot be written to. In Finder, choose File > Get Info on the file and check that it is not Locked and that you can Read & Write. |
| `The database ... is missing` | The file was moved, renamed or deleted, or its folder is gone, while PennyTrack was running. Put it back. To start with a new, empty database instead, stop PennyTrack and start it again. |
| `Wrong address` in the browser | Open the address that `pennytrack serve` printed, such as `http://127.0.0.1:8765/`. PennyTrack only answers 127.0.0.1 and localhost. |
| `command not found: pennytrack` | Activate the virtual environment, or run `python -m pip install -e .` once in the project folder. `python -m pennytrack` works either way. |
