# Sample data

`sample_expenses.json` contains **made-up sample expenses** in the PennyTrack
1.0 JSON format. None of it is real data. It is here so you can try
PennyTrack, and the move from 1.0, without entering your own expenses.

PennyTrack 2.0 keeps its data in a SQLite database, so copy the sample into a
new database first. Use a copy of the file outside the repository, because
the migration leaves a backup next to the JSON file it reads:

```bash
cp examples/sample_expenses.json /tmp/sample_expenses.json
pennytrack migrate-json --json-file /tmp/sample_expenses.json --db-file /tmp/pennytrack-sample.db
pennytrack --data-file /tmp/pennytrack-sample.db
```

The last command opens the menu. To open the web app on the same data:

```bash
pennytrack serve --db-file /tmp/pennytrack-sample.db
```

For a larger set of synthetic data that shows every state of every page, see
`scripts/make_demo_database.py` and `docs/manual-ui-checklist.md`.
