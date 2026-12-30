# epl-fpl-recomendations

A Fantasy Premier League adviser for the 2026/27 season. It recommends only: it never logs in to
FPL and never changes the team.

**Status:** no code yet. This repository holds the spec and the starting configuration.

| File | What it holds |
|---|---|
| `CLAUDE.md` | The spec: goal, rules, checks, data sources and build order |
| `config.yaml` | Every limit and threshold |
| `STATE.md` | Squad and plan as of 29 Dec 2026. Goes stale daily; live data always wins |
| `.env.example` | Settings template. Copy to `.env`, which is never committed |

`inputs/`, `logs/` and `state/` are ignored by git, so squad details and logs stay on the machine
that runs the agent.

## Next step

Step 1 of the build order in `CLAUDE.md`: a read-only FPL client with validation, tested on saved
sample data.
