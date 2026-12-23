# Agent instructions

## Agent skills

### Issue tracker

Issues and specs live as GitHub issues in `zhentong98/cogpu`, managed with the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default roles: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Verification

Drive the real CLI with `.claude/skills/verify-cogpu/SKILL.md` before claiming that install, chat, waiting or shutdown behavior works. It never contacts Google or requests a GPU.
