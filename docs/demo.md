# PennyTrack demo

This transcript was produced by running PennyTrack's own `Cli` class with
scripted answers against a temporary copy of
[examples/sample_expenses.json](../examples/sample_expenses.json), so it shows
real program output and the sample file is unchanged. All data is synthetic.

The text after each prompt is what was typed. The menu is shown in full once
and abbreviated as `[menu]` afterwards. The session views all expenses,
searches for "groceries" sorted by largest amount, filters November, shows a
report, adds an expense (with one invalid amount to show re-prompting) and
looks it up with a lower-case ID.

To regenerate this file, run the documentation script again.

```text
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
