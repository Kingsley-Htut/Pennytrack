# PennyTrack demo

This is a real session of PennyTrack 2.0's terminal menu, using the synthetic
sample file [examples/sample_expenses.json](../examples/sample_expenses.json).
All data is made up. It first moves the 1.0 sample file into a new database
with `pennytrack migrate-json`, then opens the menu on that database. The
menu session views all expenses, searches for "groceries" sorted by largest
amount, filters November, shows a report, adds an expense (with one invalid
amount to show the question being asked again) and looks it up with a
lower-case ID.

To run it yourself, start in the project folder with the virtual environment
active. Everything happens in a folder in `/tmp`, so the sample file in the
repository and your own data are not touched:

```bash
mkdir -p /tmp/pennytrack-demo-run
cp examples/sample_expenses.json /tmp/pennytrack-demo-run/expenses.json
cd /tmp/pennytrack-demo-run
pennytrack migrate-json --json-file expenses.json --db-file demo.db
pennytrack --data-file demo.db
```

The migration prints:

```text
Migration complete. Your 1.0 JSON file was not changed.

  JSON file:    expenses.json
  JSON backup:  expenses.json.pre-sqlite.bak
  Database:     demo.db
  Expenses:     13
  Total:        4020.04
  IDs:          EXP-0001 to EXP-0013

Verified: every expense was read back from the database and matched
the JSON file (ID, date, amount, category and description) before
the copy was committed.
```

The menu session follows. The text after each prompt is what was typed. The
menu is shown in full once and as `[menu]` afterwards. The figures in the
report are checked by `tests/test_journey_upgrade.py`.

```text
Database: demo.db
PennyTrack - personal expense tracker

Menu
  1. Add expense
  2. View all expenses
  3. View expense by ID
  4. Search, filter and sort
  5. Edit expense
  6. Delete expense
  7. Reports
  8. Export to CSV
  9. Quit (or q)
Choose an option: 2
ID        Date         Amount  Category       Description
--------  ----------  -------  -------------  ---------------------
EXP-0001  2026-10-03    45.90  Food           Weekly groceries
EXP-0002  2026-10-05    12.50  Transport      Tram top-up
EXP-0003  2026-10-12  1200.00  Housing        October rent
EXP-0004  2026-10-18    68.40  Utilities      Electricity bill
EXP-0005  2026-10-22    24.00  Entertainment  Cinema tickets
EXP-0006  2026-11-02    52.15  Food           Weekly groceries
EXP-0007  2026-11-09  1200.00  Housing        November rent
EXP-0008  2026-11-14    18.75  Health         Pharmacy
EXP-0009  2026-11-21    89.99  Shopping       Running shoes
EXP-0010  2026-11-28     9.80  Food           Cafe lunch
EXP-0011  2026-12-01  1200.00  Housing        December rent
EXP-0012  2026-12-06    37.20  Transport      Train fare to airport
EXP-0013  2026-12-10    61.35  Food           Weekly groceries
13 expenses.

[menu]
Choose an option: 4
Search, filter and sort (press Enter to skip a question)
Search text (ID, description or category): groceries
From date (YYYY-MM-DD): 
To date (YYYY-MM-DD): 
Category: 
Minimum amount: 
Maximum amount: 
Sort by (date or amount, Enter for date): amount
Order (asc or desc, Enter for asc): desc
ID        Date        Amount  Category  Description
--------  ----------  ------  --------  ----------------
EXP-0013  2026-12-10   61.35  Food      Weekly groceries
EXP-0006  2026-11-02   52.15  Food      Weekly groceries
EXP-0001  2026-10-03   45.90  Food      Weekly groceries
3 matching expenses.

[menu]
Choose an option: 4
Search, filter and sort (press Enter to skip a question)
Search text (ID, description or category): 
From date (YYYY-MM-DD): 2026-11-01
To date (YYYY-MM-DD): 2026-11-30
Category: 
Minimum amount: 
Maximum amount: 
Sort by (date or amount, Enter for date): 
Order (asc or desc, Enter for asc): 
ID        Date         Amount  Category  Description
--------  ----------  -------  --------  ----------------
EXP-0006  2026-11-02    52.15  Food      Weekly groceries
EXP-0007  2026-11-09  1200.00  Housing   November rent
EXP-0008  2026-11-14    18.75  Health    Pharmacy
EXP-0009  2026-11-21    89.99  Shopping  Running shoes
EXP-0010  2026-11-28     9.80  Food      Cafe lunch
5 matching expenses.

[menu]
Choose an option: 7
Report (press Enter to skip a question)
From date (YYYY-MM-DD): 
To date (YYYY-MM-DD): 
Expenses: 13
Total:    4020.04
Average:  309.23
Smallest: 9.80
Largest:  1200.00

By category
Category       Count    Total
-------------  -----  -------
Housing            3  3600.00
Food               4   169.20
Shopping           1    89.99
Utilities          1    68.40
Transport          2    49.70
Entertainment      1    24.00
Health             1    18.75

By month
Month    Count    Total
-------  -----  -------
2026-10      5  1350.80
2026-11      5  1370.69
2026-12      3  1298.55

[menu]
Choose an option: 1
Add a new expense
Date (YYYY-MM-DD, Enter for today): 2026-12-12
Amount: 12.345
Invalid input: Amount cannot have more than 2 decimal places.
Amount: 15.50
Categories:
  1. Entertainment
  2. Food
  3. Health
  4. Housing
  5. Other
  6. Shopping
  7. Transport
  8. Utilities
Category (number or new name): 2
Description: Coffee beans
Added EXP-0014.

[menu]
Choose an option: 3
Expense ID: exp-0014
ID:          EXP-0014
Date:        2026-12-12
Amount:      15.50
Category:    Food
Description: Coffee beans

[menu]
Choose an option: q
Goodbye.
```

The same expenses can be seen in the web app with
`pennytrack serve --db-file demo.db`. To try again from the start, delete the
`/tmp/pennytrack-demo-run` folder; `migrate-json` only copies into a new or
empty database.
