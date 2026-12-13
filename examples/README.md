# Sample data

`sample_expenses.json` contains **made-up sample expenses**. None of it is real
data. It is here so you can try PennyTrack without entering your own expenses.

Use a copy so the original stays unchanged:

```bash
cp examples/sample_expenses.json demo.json         # Windows: copy examples\sample_expenses.json demo.json
python -m pennytrack --data-file demo.json
```

`demo.json` is not ignored by git, so delete it when you are done or keep it
outside the repository.
