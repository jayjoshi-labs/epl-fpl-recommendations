# epl-fpl-recomendations

A Fantasy Premier League adviser for the 2026/27 season. It recommends only: it never logs in to
FPL and never changes the team.

**Status:** steps 1 and 2 of the build order in `CLAUDE.md` are done: the read-only FPL client and
the rules engine. It can tell whether a plan is legal, but does not recommend anything yet.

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

### Check a plan

Copy `samples/my_team.yaml` and `samples/plan.yaml` to `inputs/`, fill them in, then:

```bash
uv run fpl-agent check
```

It tests the squad, budget at selling prices, transfers, points cost, lineup, captain and chip. If
anything fails it says to make no transfer and lists every reason. Points hits, chips, sales of
the players named in `config.yaml`, and injury doubts are flagged. Add `--sample` to try it on
made-up data.

Re-confirm `my_team.yaml` before each check: a team confirmed more than 6 hours ago, or before the
last deadline, is refused. The engine also compares its rules with the ones FPL publishes and
refuses to pass a plan if they differ.

Run the tests:

```bash
uv run pytest
```

## Files

| File | What it holds |
|---|---|
| `CLAUDE.md` | The spec: goal, rules, checks, data sources and build order |
| `config.yaml` | Every limit and threshold |
| `STATE.md` | Squad and plan as of 29 Dec 2026. Goes stale daily; live data always wins |
| `src/fpl_agent/` | The code. `client.py` fetches, `models.py` validates, `rules.py` checks plans |
| `samples/` | A made-up feed for tests and the demo. No real FPL data |
| `.env.example` | Settings template. Copy to `.env`, which is never committed |

`inputs/`, `logs/` and `state/` are ignored by git, so squad details and logs stay on the machine
that runs the agent.

## Next step

Step 3 of the build order: projection inputs, starting with the manual CSV.
