# EPL FPL Recommendations

A Fantasy Premier League adviser for the 2026/27 season. It recommends only: it never logs in to
FPL and never changes the team.

**[See this week's team and advice](https://jayjoshi-labs.github.io/epl-fpl-recommendations/)**

**Status:** steps 1 to 4 of the build order in `.claude/CLAUDE.md` are built. Projections come from FPL and
a hand-filled CSV. `docs/source-terms.md` says what each outside site allows.

## Run it

Needs [uv](https://docs.astral.sh/uv/). Try it on made-up data, with no network:

```bash
uv run fpl-agent status --sample
```

For live data, copy `.env.example` to `.env`, set `FPL_TEAM_ID`, then:

```bash
uv run fpl-agent status
```

It shows the next deadlines, your squad at the last deadline and any injury or ban flags. If the
feed is missing, stale or malformed, it says so and exits with an error.

### Set your team

Put your FPL ID in `.env`, copy `samples/my_moves.example.yaml` to `inputs/my_moves.yaml`, then:

```bash
uv run fpl-agent team
```

Your squad, selling prices, bank, chips and free transfers are worked out from FPL's public
records. The file only adds moves made since the last deadline, which FPL does not show publicly.
Clear those moves once the deadline passes. Without an ID, fill in `inputs/my_team.yaml` instead.

To see the transfers you made for each gameweek:

```bash
uv run fpl-agent transfers
```

### Check a plan

Copy `samples/plan.yaml` to `inputs/`, fill it in, then:

```bash
uv run fpl-agent check
```

It tests the squad, budget at selling prices, transfers, points cost, lineup, captain and chip. If
anything fails it says to make no transfer and lists every reason. Points hits, chips, sales of
the players named in `config.yaml`, and injury doubts are flagged. Add `--sample` to try it on
made-up data.

Update `confirmed_at` before each check: a team confirmed more than 6 hours ago, or before the
last deadline, is refused. The engine also compares its rules with the ones FPL publishes and
refuses to pass a plan if they differ.

### Add projections

Copy `samples/manual_projections.csv` to `inputs/` and fill it in by hand, then:

```bash
uv run fpl-agent projections
```

- One row per source and player. `gw20` holds points and `gw20_mins` holds expected minutes, which
  is optional. Leave a cell empty if there is no number. Never type 0 for "unknown"
- `captured_at` is when you read the number, with a UTC offset
- FPL's own projection is added for you, for the next gameweek only
- A transfer needs two independent sources in every one of the next 5 gameweeks. Linked sources,
  such as Solio and Pras, share one vote. Those rules are in `config.yaml`
- Numbers more than 6 hours old, or from before the last deadline, are left out and listed

### Get the week's advice

```bash
uv run fpl-agent recommend --publish
```

It gives the transfers or a hold, the lineup, captain, bench and main risk. `--publish` also writes
the web page to `docs/index.html`. Commit and push that file to update the site. The page is not
written if a check fails. Edit `watchlist.yaml` to change the moves being watched.

Run the tests:

```bash
uv run pytest
```

## Files

| File | What it holds |
|---|---|
| `.claude/CLAUDE.md` | The spec: goal, rules, checks, data sources and build order |
| `config.yaml` | Every limit and threshold |
| `STATE.md` | Squad and plan as of 29 Dec 2026. Goes stale daily; live data always wins |
| `src/fpl_agent/` | The code. `client.py` fetches, `models.py` validates, `rules.py` checks plans, `projections.py` combines sources, `team.py` works out the team, `advice.py` decides, `site.py` writes the page |
| `samples/` | A made-up feed for tests and the demo. No real FPL data |
| `.env.example` | Settings template. Copy to `.env`, which is never committed |

`inputs/`, `logs/` and `state/` are ignored by git, so squad details and logs stay on the machine
that runs the agent.

## Next step

Step 5 of the build order: creator podcast notes. Still missing from step 4: win odds, clean sheet
odds and team goals as evidence for each pick, and the check against last week's plan that stops
flip-flopping, which needs the logs from step 6.
