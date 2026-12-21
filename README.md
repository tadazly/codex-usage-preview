# CodexUsage

[简体中文](README.zh-CN.md) · [Downloads](../../releases/latest) · [Builds](../../actions/workflows/build.yml)

CodexUsage is a local desktop tool for reviewing Codex token usage. Launch it to see today's activity in your default browser. It reads local records and estimates costs without an OpenAI Admin Key or a billing API connection.

## Get started

| Computer | Download | Launch |
| --- | --- | --- |
| Windows on Intel or AMD 64-bit processors | [CodexUsage.exe](../../releases/latest/download/CodexUsage.exe) | Double-click the file. |
| Mac with Apple silicon (M-series) | [CodexUsage-macOS-arm64.zip](../../releases/latest/download/CodexUsage-macOS-arm64.zip) | Extract the archive and open CodexUsage.app. |

These are preview builds without a publisher certificate or Apple notarization. Your OS may warn or block launch. Each release provides SHA-256 checksums. Python is only needed to run from source.

Run CodexUsage on the computer where you use Codex. The app looks in `CODEX_HOME`, falling back to `~/.codex`. It opens a temporary local address on `127.0.0.1` and refreshes the dashboard every 10 seconds. The service exits after about two minutes without queries. Close the dashboard tab when you finish.

**Language.** On first launch, a Chinese OS interface selects Simplified Chinese. All other system languages select English. Use the header menu to select English, 简体中文 or System. Your selection is saved locally and applies to the interface and Excel reports.

## Explore usage

- Choose a preset or enter start and end times in the local time zone. Both endpoints include the full second.
- Group by session, date or model. A collapsed session includes all descendants. Expand it to see each session's own usage. Hover over a session for its full ID, provider, reasoning effort and available speed labels.
- Review cached reads, cache writes, other input and output. The cache hit rate divides cached reads by total input across the displayed group.
- Filter by account or provider. **Assign usage** applies a local alias to a filtered snapshot or one session. Undo changes in the same dialog. These edits leave Codex login and future requests unchanged.
- **Export Excel** saves an overview and filterable details, including parent sessions, reasoning effort, speed and attribution. Each detail row contains direct usage only.

## How to interpret the numbers

CodexUsage indexes completed `token_usage_record` responses in active and archived sessions. It deduplicates response IDs and excludes inherited records from the wrong thread. Older logs with only cumulative `token_count` events are excluded. Missing or rotated metadata can leave some labels unknown.

Cost estimates use the bundled [OpenAI Standard rates](https://developers.openai.com/api/docs/pricing) in `usage.py`. The selected cache duration, long-context rules and a configurable USD/CNY exchange rate affect the estimate. Fast and Ultrafast labels are informational. Subscription fees, provider markups, tool charges, discounts and taxes are outside the estimate. Unknown models still contribute tokens. See your provider's billing dashboard for actual charges.

## Privacy and local storage

- The dashboard has no remote backend or telemetry. It reads local Codex configuration, session metadata, diagnostic tags and usage events. Optional MVP Agent bindings help identify dispatcher and worker sessions.
- For file-based login, the app reads the login type and derives a local digest of an API key when present. For a supported encrypted credential store it can check `codex login status`. No raw API key is saved in the usage index. Never paste credentials into the alias field.
- Login timestamps provide approximate account attribution. A provider label alone cannot identify an account. Earlier activity and concurrent logins may be unassigned or misattributed.
- Settings and the incremental SQLite index live under `%LOCALAPPDATA%\CodexUsage` on Windows and `~/Library/Application Support/CodexUsage` on macOS. The index retains history after a source log disappears. Removing it also removes local aliases and assignment history.
- Keep the local dashboard URL private. Excel and JSON exports can contain session titles, identifiers, provider names and aliases. Review these files before sharing them.

## Run from source

Use Python 3.11 or later. The app itself uses the standard library.

```bash
python .
python . --cli --key all
python . --from 2026-01-01 --to 2026-01-07 --key all --export week.xlsx
python . --help
```

Use `python3` where required on macOS. The command line defaults to the current login. The dashboard defaults to all records. The JSON fields `fee` and `fee_*` use units of 0.0000001 USD.

## Build and test

Run these commands in a virtual environment on a supported native host.

```bash
python -m unittest -v
python -m pip install -r requirements-build.txt
python build.py
```

The build checks the executable architecture and tests both Excel languages with synthetic logs. Outputs are in `dist/`. GitHub Actions builds both platforms for main and pull requests. A version tag matching `v*` publishes both assets, checksums and the English notes in [RELEASE_NOTES.md](RELEASE_NOTES.md) after both builds pass.

This independent project is not affiliated with OpenAI.
