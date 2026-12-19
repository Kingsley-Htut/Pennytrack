# Manual UI checklist

The automated tests check what the app sends. They cannot see how a page
looks, how it feels with only a keyboard, or what a screen reader says
(ADR 0020). This checklist covers those things, including the items in
section 10 of `docs/ui-design.md` that need a person.

Run it before each release and after any change to the templates, the CSS or
`app.js`. A full run takes about 45 minutes. It uses synthetic data only and
never touches `~/.pennytrack`. Record each run in the log at the end.

## 1. Set up

### Turn on keyboard access (once)

- [ ] macOS: System Settings > Keyboard, turn on **Keyboard navigation**.
- [ ] Safari: Safari > Settings > Advanced, turn on **Press Tab to highlight
      each item on a webpage** and **Show features for web developers**. The
      second one adds the Develop menu.

- [ ] Chrome: if Tab skips links, search Chrome's settings for "Tab" and
      turn on **Pressing Tab on a webpage highlights links, as well as form
      fields**.

### Build the demo database

In Terminal:

```bash
cd "$HOME/Developer/Pennytrack"
source .venv/bin/activate
python scripts/make_demo_database.py
```

- [ ] It ends with `Budgets this month: 2 OK, 2 Approaching, 1 Exceeded.`

The database is `/tmp/pennytrack-demo.db`: 98 made-up expenses over seven
months, dated up to today. If the script says the file already exists, an
earlier run of the script left it there, or an earlier try of the web app
with `--db-file /tmp/pennytrack-demo.db` made an empty one. To see which,
look without changing anything:

```bash
sqlite3 -readonly /tmp/pennytrack-demo.db "SELECT COUNT(1) FROM expenses;"
```

98 means it is the demo data, and you can use it as it is. Any other number
means it is a leftover: `rm /tmp/pennytrack-demo.db` removes only that file,
then run the script again. On a Mac, `/tmp` is a shortcut to `/private/tmp`,
so messages may show either name for the same file.

### Start the app

In a second Terminal tab (it keeps running):

```bash
cd "$HOME/Developer/Pennytrack"
source .venv/bin/activate
pennytrack serve --db-file /tmp/pennytrack-demo.db
```

Open <http://127.0.0.1:8765/> in Safari and in Chrome.

For the empty states in section 5, start a second, empty app in a third tab.
A database file that does not exist yet is created empty:

```bash
cd "$HOME/Developer/Pennytrack"
source .venv/bin/activate
pennytrack serve --db-file /tmp/pennytrack-empty.db --port 8766
```

Open <http://127.0.0.1:8766/>.

## 2. Look and layout

Check every page in four views, in Safari and in Chrome:

- **Desktop:** a window at least 1,024 pixels wide. The layout changes at
  1,024 and at 640 pixels.
- **Narrow:** 320 pixels wide. In Chrome: View > Developer > Developer Tools,
  then the device toolbar (Command-Shift-M), choose Responsive and type 320
  as the width. In Safari: Develop > Enter Responsive Design Mode, then pick
  an iPhone.
- **Dark:** System Settings > Appearance > Dark. Both browsers follow it.
  Switch back to Light afterwards.
- **Zoom 200%:** press Command-Plus until the browser shows 200%.
  Command-0 resets it.

The pages: Dashboard, Expenses (all 4 pages of the list), Add expense, Edit
expense, Delete expense, Budgets, Set budget, Stop budget, Reports,
Categories, Import / Export, Settings, and the error page at
<http://127.0.0.1:8765/no-such-page>.

On every page, in every view:

- [ ] Nothing overlaps, is cut off or runs off the screen.
- [ ] The page never scrolls sideways. Only a wide table may scroll, inside
      its own box.
- [ ] Text, amounts, borders and status shapes are easy to see in light and
      in dark mode. Nothing looks faint. (The colours' contrast ratios were
      calculated in `docs/ui-design.md`. Step 28 measures them again.)
- [ ] Amounts have thousands separators, like `$1,850.00`, and line up on
      the right in tables.
- [ ] The long description "Weekend market: fruit, vegetables, ..." wraps
      neatly on Expenses.
- [ ] Every budget status shows a word and a shape (OK, Approaching,
      Exceeded), never colour alone.
- [ ] The navigation marks the current page and is usable at 320 pixels.
- [ ] Buttons and links are large enough to tap at 320 pixels.
- [ ] Nothing moves or flashes.
- [ ] The browser tab shows PennyTrack's icon, a white coin on a teal
      square, in light and in dark mode.

On the Dashboard:

- [ ] The category chart shows five categories and a bar named
      "4 other categories".
- [ ] Each chart has a visible caption and a table with the same numbers.

## 3. Keyboard only

Do this in Safari and in Chrome, without the mouse or trackpad. Start with
the address bar selected on the Dashboard.

- [ ] The first Tab shows **Skip to main content**. Enter moves to the page
      content.
- [ ] Tab reaches every link, field and button in a sensible order, and
      Shift-Tab goes back.
- [ ] The item with focus always has a clear outline, in light and in dark
      mode.
- [ ] Focus never gets stuck: Tab always moves on.
- [ ] Add an expense with only the keyboard. Send the form empty first:
      focus jumps to the list of errors at the top, and each error links to
      its field.
- [ ] Choose a category and a sort order in the Expenses filters with the
      arrow keys.
- [ ] Delete an expense with only the keyboard. A confirmation page comes
      first, and going back from it changes nothing.

## 4. VoiceOver

Use Safari. Turn VoiceOver on and off with Command-F5, or hold Command and
press Touch ID three times. "VO" means Control-Option held together.

- VO-U opens the rotor. Left and Right Arrow switch between its lists
  (headings, links, landmarks, form controls). Escape closes it.
- VO-A reads from the current place. Control stops the speech.

Check at least Expenses and Budgets, and every page if there is time:

- [ ] The page title is read when the page opens, like "Expenses -
      PennyTrack", and each page's title is different.
- [ ] Rotor > Headings: one level-1 heading, then headings in order.
- [ ] Rotor > Landmarks: banner, navigation "Main", main and content
      information.
- [ ] Moving through a table reads each cell with its column heading.
- [ ] A budget card reads its category, its status word and its amounts, for
      example "$510.00 of $600.00 (85%), $90.00 left".
- [ ] Each form field reads its label. After a failed submit, the errors are
      read, and each field reads its own error.
- [ ] After a change, the success message is near the top and easy to
      reach. Note whether VoiceOver reads it by itself or only when you move
      to it.
- [ ] Charts: the caption and the table are read. The bars themselves are
      skipped.

## 5. Messages and states

- [ ] On the empty app (port 8766), Dashboard, Expenses, Budgets and Reports
      each show a short message instead of an empty table, for example "No
      expenses yet. Add your first expense to get started." Import / Export
      says the file would hold only the column names.
- [ ] Add expense with the amount `abc` and the date `2026-02-30`: an error
      list at the top, a message by each field, and what was typed is kept.
- [ ] A green success message appears after adding, editing and deleting an
      expense, setting a budget, adding a category and changing a setting.
- [ ] <http://127.0.0.1:8765/no-such-page> shows "Page not found" and
      <http://127.0.0.1:8765/expenses/EXP-9999/edit> shows "Expense not
      found", each with links under "Where to go next".
- [ ] Open Add expense. In the server's Terminal tab, press Ctrl+C and start
      it again with the same command. Send the form: the message begins
      "This form has expired or could not be checked." Reload the page, and
      the form then works.
- [ ] While the app runs, run the same `pennytrack serve` command in another
      tab. It stops with "Error: PennyTrack is already using ... (pennytrack
      serve, process ...). Quit it first, then try again."
- [ ] While the app runs, run `pennytrack serve --db-file demo.db` in another
      tab. It stops with "Error: port 8765 is already in use" and suggests
      `--port 8766`.
- [ ] Opening a Delete expense page or the Stop budget form and then leaving
      without confirming changes nothing.
- [ ] Two apps side by side: open Add expense on 8765, then open any page of
      the empty app on 8766 in another tab. Back on 8765, send the form: the
      expense is saved, with no "This form has expired" message.

## 6. Import and export

- [ ] Import / Export: download the CSV file for all dates. Open it in
      TextEdit. The first line is `id,date,amount,category,description`, and
      amounts are plain numbers without a currency symbol.
- [ ] Preview that same file. Every row is a duplicate, and the only Import
      button is "Import 98 duplicates anyway". Do not press it.
- [ ] Make a file with one bad row, then preview it. The row's error is
      listed and there is no Import button:

```bash
printf 'date,amount,category,description\n2026-12-01,abc,Food,Bad amount\n' > /tmp/pennytrack-bad.csv
```

- [ ] While a file is checked, its button reads "Checking file...". While an
      import runs, the button reads "Importing..." and every Import button
      is disabled. With small files this may flash by.
- [ ] After an import, press the browser's Back button. The Import buttons
      work again and are not stuck on "Importing...".

## 7. Colours, printing and offline use

- [ ] Chrome: open Developer Tools, press Command-Shift-P, type Rendering
      and choose Show Rendering. Set "Emulate CSS media feature
      forced-colors" to active. Budget bars, chart bars, status shapes,
      borders and focus outlines are still visible.
- [ ] In the same panel, "Emulate CSS media feature prefers-color-scheme"
      switches between light and dark without changing System Settings.
- [ ] File > Print on Reports: the preview shows the report without the
      header, navigation, footer or forms.
- [ ] Turn Wi-Fi off and reload every page. Everything works and looks the
      same, because nothing comes from the internet.
- [ ] Safari: Develop > Show Web Inspector > Network, then reload. Every
      request goes to `127.0.0.1`.
- [ ] Safari's Web Inspector > Console and Chrome's Developer Tools >
      Console, with each page open in turn: no message starts with
      "Refused to". Such a message means the Content Security Policy
      (ADR 0022) blocked something the page needs.

## 8. Currency symbol

- [ ] Settings: change the symbol to `AUD`. Dashboard, Expenses, Budgets
      and Reports show amounts like `AUD 1,850.00`.
- [ ] The Edit expense form still shows a plain amount, like `1850.00`.
- [ ] A new CSV download still has plain amounts.
- [ ] Change the symbol back to `$`.

## 9. Finish

- [ ] Press Ctrl+C in each server tab. Each prints `PennyTrack stopped.`
- [ ] Remove the demo files. This removes only these files in `/tmp`, which
      macOS also clears when the Mac restarts:

```bash
rm -f /tmp/pennytrack-demo.db /tmp/pennytrack-empty.db /tmp/pennytrack-bad.csv
```

- [ ] Add a row to the run log below, with any problems found.

## Run log

One row per run, newest last. The first full run was part of the Step 28
security, accessibility and hardening pass.

| Date | Commit | Browsers | Result | Problems found |
|---|---|---|---|---|
| 2026-12-19 | `4b37aff` | Safari 26.3.1 and Chrome 159 on macOS 26.3.1 | Passed: every section, by the project owner and team | None. VoiceOver read the success message by itself after a change. |
