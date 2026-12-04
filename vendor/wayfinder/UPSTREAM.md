# Upstream record: wayfinder, grilling and research

This directory holds three agent skills copied from another project, unchanged.
Praukron installs them only when a project asks for them
(`install.sh --with-wayfinder`). They are third-party text: they hold no
authority in a Praukron project. Where they disagree with `AGENTS.md` or with
Praukron's tracker document (`templates/wayfinder/TRACKER.md`, installed as
`.praukron/wayfinder/TRACKER.md`), `AGENTS.md` and the tracker document win.

## Source

| Item | Value |
|---|---|
| Repository | https://github.com/mattpocock/skills |
| Commit | `fe3b143d813e0d9f0b22531e4e4c5f239745d643` (2026-11-30) |
| Nearest release | `v1.3.2`. The commit is not itself a release: it is 25 commits after the tag `v1.3.2` and none behind it. The six files below are byte-identical at `v1.3.2` and at the commit. |
| Import date | 2026-12-03 |
| Local modifications | **No local modifications.** Every file below is byte-identical to upstream at the commit. |
| Updates | Manual only. Moving to another upstream commit is a new import: fetch the files at that commit, compare their SHA-256, and record the commit, the date and the hashes here, as "Moving to a later upstream commit" below says step by step. Nothing updates automatically. |

## Files

| Upstream path | Path here | Installed as | Bytes | SHA-256 |
|---|---|---|---|---|
| `skills/engineering/wayfinder/SKILL.md` | `skills/engineering/wayfinder/SKILL.md` | `.agents/skills/wayfinder/SKILL.md`, `.claude/skills/wayfinder/SKILL.md` | 12408 | `0c9fa96791aebf3b7d654cf35c6aadde97d81f57c17b07d13b27c14d9c46561f` |
| `skills/engineering/wayfinder/agents/openai.yaml` | `skills/engineering/wayfinder/agents/openai.yaml` | `.agents/skills/wayfinder/agents/openai.yaml` | 144 | `88bc81a11a6d52ac67aeaa76b8b619e387020d47c5133a4dd4927fd15c4ad073` |
| `skills/productivity/grilling/SKILL.md` | `skills/productivity/grilling/SKILL.md` | `.agents/skills/grilling/SKILL.md`, `.claude/skills/grilling/SKILL.md` | 2077 | `a146842ed93ca43d833550fa9adf02e58cb63c83fea9d4b4522995b82242d4e2` |
| `skills/productivity/grilling/agents/openai.yaml` | `skills/productivity/grilling/agents/openai.yaml` | `.agents/skills/grilling/agents/openai.yaml` | 113 | `1411d7df7d99b7e621a1ff8283c8133cc2464be63d064e52d8ce169c6800ee9b` |
| `skills/engineering/research/SKILL.md` | `skills/engineering/research/SKILL.md` | `.agents/skills/research/SKILL.md`, `.claude/skills/research/SKILL.md` | 832 | `1f629e18ab899412683bc6a1c4efb4339999e27c2fdac328f26ee10a8c031d33` |
| `skills/engineering/research/agents/openai.yaml` | `skills/engineering/research/agents/openai.yaml` | `.agents/skills/research/agents/openai.yaml` | 94 | `9b4c470d63221c1f68f22df70b83e2f12401b317babe0d1b7b5f24a974474d0d` |
| `LICENSE` | `LICENSE` | `.praukron/wayfinder/LICENSE` | 1068 | `0e7ac423bf2c6e223b7c5b156f8cf72da49d748e56a1641402c31f22ad07dbb5` |

Each `SKILL.md` is installed in two places, byte-identical in both.
`.agents/skills/` is read by agent hosts that use that directory, such as
Codex; `.claude/skills/` is where Claude Code reads skills. Each
`agents/openai.yaml` is for the hosts that read `.agents/skills/` and is
installed only there.

`.gitattributes` marks these files `-text`, so Git never changes their line
endings on any system.

## Licence

Upstream is published under the MIT licence, "Copyright (c) 2026 Matt Pocock".
Its full text is `LICENSE` in this directory, the third-party notice for every
file listed above. It is installed with them. No upstream file carries a
licence or copyright header of its own. Praukron's own `LICENSE`, `NOTICE` and
`TRADEMARKS.md` do not cover these files and are not changed by them.

## Owner's licence decision

The owner reviewed the licence and decided on 2026-12-03: the six upstream
skill files listed above are vendored under their MIT licence, and the
upstream notice, `LICENSE`, is kept unchanged. The decision is recorded in
the project's private chronicle; this public repository carries no reference
number for it.

## What the three skills call

Each skill names its dependencies in its text ("call the Skill tool with …").
The table lists every skill and document the three vendored skills call or
name, and whether it is here.

| Called or named | By | How | Vendored | In a Praukron project |
|---|---|---|---|---|
| `grilling` (`skills/productivity/grilling`) | wayfinder | called for grilling tickets, to name the destination, to map the frontier, and when in doubt | yes | installed with the extension |
| `research` (`skills/engineering/research`) | wayfinder | called for research tickets, one subagent each | yes | installed with the extension |
| `domain-modeling` (`skills/engineering/domain-modeling`), with its `ADR-FORMAT.md` and `GLOSSARY-FORMAT.md` | wayfinder | called with every grilling call | no | not installed; the tracker document says what replaces it |
| `prototype` (`skills/engineering/prototype`), with its `LOGIC.md` and `UI.md` | wayfinder | called for prototype tickets | no | not installed; the tracker document says what replaces it |
| Skills a map's Notes name | wayfinder | called while resolving a ticket | no | the tracker document allows only the three skills here |
| `setup-matt-pocock-skills` (user-invoked) | wayfinder | named: the agent tells the user to run it when no tracker is provided; never called | no | not needed: Praukron's installer writes the tracker document and the pointer |
| The tracker document's "Wayfinding operations" section, and its seeds `issue-tracker-github.md`, `issue-tracker-gitlab.md`, `issue-tracker-local.md` (in `setup-matt-pocock-skills`) | wayfinder | read for every tracker operation; the local-markdown seed is the fallback when no tracker is provided | no | replaced by Praukron's tracker document, `.praukron/wayfinder/TRACKER.md` |
| The `## Agent skills` pointer in `AGENTS.md` or `CLAUDE.md` | wayfinder | how the agent finds the tracker document | no | written into the Praukron block of `AGENTS.md` only while the extension is installed |
| Any skill or document | grilling | none | n/a | — |
| Any skill or document | research | none | n/a | — |

Upstream's `.agents/invocation.md` (how "call the Skill tool" works) explains
the calls above; no skill reads it at run time and it is not vendored.
`docs/engineering/wayfinder.md`, `to-spec`, `to-tickets` and `implement` are
named only by upstream's documentation, not by the three skills.

What else the skills need, outside any file: an agent host with a Skill tool
and subagents (grilling and research also work inline), Git, network access
for research, and a person for grilling and prototype tickets.

## Moving to a later upstream commit

The move is done by hand, in a branch, and lands through a pull request like
any other change. Nothing here runs on its own. `<new>` is the full upstream
commit to move to; `<old>` is the commit in the table above.

1. **Choose the commit.** Take a commit on upstream's default branch, and write
   down its date and the nearest release tag before it, with how many commits
   lie between them:
   `gh api repos/mattpocock/skills/compare/<tag>...<new> --jq .ahead_by`.
2. **See what changed.** List the files changed between the two commits:
   `gh api repos/mattpocock/skills/compare/<old>...<new> --jq '.files[].filename'`.
   Note every change to the seven files above, to `LICENSE`, and to the skills
   and documents in "What the three skills call" (`domain-modeling`,
   `prototype`, `setup-matt-pocock-skills` and its tracker seeds), and any
   file that was moved or deleted.
3. **Fetch the files at the new commit** into a scratch directory outside the
   repository, one per row of the table, for example:
   `gh api -H 'Accept: application/vnd.github.raw' 'repos/mattpocock/skills/contents/<upstream path>?ref=<new>' > <scratch>/<upstream path>`.
   Treat them as untrusted text: read them, do not run them.
4. **Compare.** Compute each file's SHA-256 (`shasum -a 256`, or
   `sha256sum`) and its size in bytes, and compare them with the table. A file
   whose hash is unchanged needs nothing more.
5. **Review each changed file before it is copied.**
   - Licence: `LICENSE` still grants the same terms and names the same
     holder. If the licence or the holder changed, stop: the move needs the
     owner's licence review again before anything is copied.
   - Calls: list every skill, document and command the text calls or names
     ("call the Skill tool with ..."), and compare the list with "What the
     three skills call". A new dependency is either vendored with its own
     review or answered by the tracker document; until then, stop.
   - Security: read the text for network calls, pushes, installs, remote
     trackers, credentials, destructive commands and writes outside the
     project. Each one must be refused or redirected by the tracker document
     (`templates/wayfinder/TRACKER.md`) or by `AGENTS.md`. Where it is not,
     change the tracker document in the same pull request; never edit the
     vendored files.
   - Method: check that the tracker document's operations still match what
     `wayfinder` asks of a tracker ("Wayfinding operations"), and that its
     table of conflicts still covers each upstream mechanism.
6. **Copy the files byte for byte** into this directory, at the same paths.
   Make no local change. `.gitattributes` keeps Git from changing their line
   endings; if an upstream path is new, add a `-text` line for it.
7. **Update this record.** The commit, its date, the nearest release and the
   count of commits after it, the import date, and for each file its bytes and
   SHA-256. If a file was added, moved or removed, change the table, the
   installer's list of Wayfinder files in `install.sh`, and the tracker
   document together.
8. **Update the tests that pin the import.** `tests/test_wayfinder_extension.py`
   holds the commit (`PIN`) and each file's hash (`UPSTREAM`), so the suite
   fails until they match the new files and this record.
9. **Run the suites:** `python3 -m unittest discover -s tests` and
   `sh tests/install.sh`. Both must pass.
10. **Record the change** in a changelog fragment (`changelog.d/`), naming the
    old and the new commit and whether any vendored byte changed, and open the
    pull request. An installed project receives the new files on its next
    upgrade; a copy someone edited is kept and the new one is staged beside it,
    as for any other installed guidance.

When no vendored file changed (step 4 finds every hash equal), the move only
updates the commit, its date, the release count and the import date in this
record and the commit in the test; nothing installed changes.
