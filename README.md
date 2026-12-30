# epl-fpl-recomendations

A Fantasy Premier League adviser for the 2026/27 season. It recommends only: it never logs in to
FPL and never changes the team.

**Status:** step 1 of the build order in `CLAUDE.md`, the read-only FPL client. It does not
recommend anything yet.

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
| `src/fpl_agent/` | The code. `client.py` fetches, `models.py` validates |
| `samples/` | A made-up feed for tests and the demo. No real FPL data |
| `.env.example` | Settings template. Copy to `.env`, which is never committed |

`inputs/`, `logs/` and `state/` are ignored by git, so squad details and logs stay on the machine
that runs the agent.

## Next step

Step 2 of the build order: the rules engine, with a test for every check in `CLAUDE.md`.
