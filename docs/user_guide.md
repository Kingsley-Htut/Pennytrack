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

If you have data from 1.0, PennyTrack asks you to run `pennytrack migrate-json`
first. This copies your expenses into the database and does not change your
JSON file.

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

Close PennyTrack, then copy `pennytrack.db` (the path is printed when it starts). PennyTrack
does not make backups for you.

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
