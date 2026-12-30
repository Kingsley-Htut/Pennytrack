# The complete export

One JSON file with everything PennyTrack keeps about a person (FR-54,
[ADR 0043](decisions/0043-complete-export-and-limits.md)). It is part of 4.0, which
is not released yet. "Download everything" on the Import / Export page makes it, in
the Mac app and online. Online, Settings has the button too.

The file is ordinary text and is not encrypted. Anyone who has it can read it.

For a spreadsheet, use the [CSV export](csv-import.md) instead. It has only expenses.

## Example

```json
{
  "format": "pennytrack-complete-export",
  "version": 1,
  "made_by": "PennyTrack 4.0.0 (web)",
  "made_at": "2026-12-30T10:25:00Z",
  "summary": {
    "expenses": 1,
    "total": "3.50",
    "budget_changes": 1,
    "custom_categories": 1
  },
  "settings": {
    "currency_symbol": "$",
    "time_zone": "Australia/Melbourne"
  },
  "custom_categories": ["Hobbies"],
  "budget_changes": [
    {"category": "Food", "from": "2026-12", "amount": "400.00"}
  ],
  "expenses": [
    {
      "id": "EXP-0001",
      "date": "2026-12-28",
      "amount": "3.50",
      "category": "Food",
      "description": "Made-up snack"
    }
  ],
  "account": {
    "email": "sam@example.com",
    "google_account_id": "1000000000000",
    "created_at": "2026-12-01T00:00:00Z",
    "sessions": [
      {
        "signed_in_at": "2026-12-30T10:00:00Z",
        "last_used_at": "2026-12-30T10:20:00Z",
        "ends_at": "2027-01-06T10:00:00Z"
      }
    ],
    "security_events": [
      {"event": "exported", "happened_at": "2026-12-30T10:25:00Z"},
      {"event": "signed_in", "happened_at": "2026-12-30T10:00:00Z"}
    ]
  }
}
```

## The parts

| Part | What it holds |
|---|---|
| `format`, `version` | Always `pennytrack-complete-export`, and the version of this format. It goes up when an older PennyTrack could misread a newer file. |
| `made_by`, `made_at` | Which PennyTrack made it, and when, in UTC |
| `summary` | How many items there are, and the total of all expenses, so that a reader can check that nothing is missing |
| `settings` | The currency symbol and, online, the time zone, or `null` if none was chosen |
| `custom_categories` | Your own categories, in the order you added them |
| `budget_changes` | A budget from a month onward. A category of `null` is the overall budget. An amount of `null` stops the budget. |
| `expenses` | Every expense, in the order of its number |
| `account` | Only online: who you are, when you signed in, and the security events of the last 90 days, newest first ([ADR 0047](decisions/0047-security-events.md)) |

- Amounts are text with two decimal places, because many programs would round a
  number.
- Text is UTF-8 and exactly as stored. Older data may hold invisible characters.

## Importing it

"Import everything" on the website's Import / Export page reads the file, from the Mac
app or from the website, shows a preview, and imports everything or nothing
([ADR 0044](decisions/0044-importing-a-complete-export.md)).

- The account must have no expenses, so that every expense keeps its number.
- A file that was changed by hand is refused, also if only the summary no longer fits.
- Descriptions can have 200 characters online, and category names 50. The page lists
  what is too long.
- The time zone of the account stays, and the `account` part is ignored.

The Mac app cannot import this file.

## What is not in it

- The secret codes that keep a browser signed in, and their fingerprints.
- A file that you previewed and did not import. It is your own file, and it is
  deleted soon after an hour.
- When you checked files or made exports in the last 24 hours. The website keeps only
  these times, for its daily limits.
- PennyTrack's own technical marks, such as how often an expense was changed, whether it
  is made-up data for looking around, and whether the Mac app's welcome page was finished.
