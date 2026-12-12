#!/bin/sh
set -eu

root=$(CDPATH= cd "$(dirname "$0")/.." && pwd)
# Git Bash copies a link's target unless told to make a real Windows link, and
# a dangling one cannot be copied: the link checks below need real links.
case $(uname -s) in
  MINGW*|MSYS*) export MSYS=winsymlinks:nativestrict ;;
  CYGWIN*) export CYGWIN=winsymlinks:nativestrict ;;
esac
fixture=$(mktemp -d "${TMPDIR:-/tmp}/praukron-install.XXXXXX")
# A directory with no Praukron above it, for checking what happens outside a
# project. It cannot live under the fixture, which is itself an installation.
outside=$(mktemp -d "${TMPDIR:-/tmp}/praukron-outside.XXXXXX")
trap 'rm -rf "$fixture" "$outside"' EXIT HUP INT TERM

printf '# Keep agent rules\n' > "$fixture/AGENTS.md"
printf '# Keep Claude rules\n' > "$fixture/CLAUDE.md"
"$root/install.sh" existing "$fixture" --no-link > "$fixture/output"

for file in README THESIS PHASES MODULES TASKS ACCEPTANCE INTENT HANDOFF JOURNAL TRACE TECH_DEBT ASSUMPTIONS RESPONSES COORDINATION CODE AUTHORITY LAYERS; do
  test -f "$fixture/.praukron/chronicle/$file.md"
done
# Every installed surface describes the same hierarchy (ADR-035).
for surface in .praukron/chronicle/README.md .praukron/chronicle/PHASES.md \
    .praukron/chronicle/MODULES.md AGENTS.md .agents/skills/praukron/SKILL.md; do
  grep -qi 'module' "$fixture/$surface" || { echo "no module hierarchy in $surface" >&2; exit 1; }
done
test -f "$fixture/.praukron/chronicle/ADR/README.md"
# Authority never lands in the compiled directory.
for file in PHASES TASKS ACCEPTANCE INTENT HANDOFF JOURNAL DECISIONS; do
  test ! -e "$fixture/.praukron/compiled/$file.md"
done
test ! -e "$fixture/.praukron/chronicle/DECISIONS.md"
test -f "$fixture/.agents/skills/praukron/SKILL.md"

# Everything Praukron chooses for itself lives in one directory. What is left
# outside it is only what an agent host reads by fixed address.
installed=$(cd "$fixture" && ls -A | LC_ALL=C sort | tr '\n' ' ')
expected='.agents .claude .opencode .praukron AGENTS.md CLAUDE.md output '
test "$installed" = "$expected" || {
  echo "Install placed unexpected entries at the root: $installed" >&2
  exit 1
}

# The runtime ships with the chronicle and runs in the installed repository.
test -x "$fixture/.praukron/praukron"
test -f "$fixture/.praukron/runtime/praukron/cli.py"
# Every runtime module must be installed, or the tool breaks in the target repo.
for module in "$root"/src/praukron/*.py; do
  test -f "$fixture/.praukron/runtime/praukron/$(basename "$module")"
done
"$fixture/.praukron/praukron" --version | grep -Fq "praukron $(cat "$root/VERSION")"
# The entry chooses a working interpreter instead of trusting `python3`: on
# Windows that name is often a Microsoft Store placeholder that only fails.
real_python=$(for py in python3 python; do "$py" -c 'import sys; print(sys.executable)' 2>/dev/null && break; done)
mkdir -p "$fixture/pybin" "$fixture/nopy"
printf '#!/bin/sh\nexit 49\n' > "$fixture/pybin/python3"
cp "$fixture/pybin/python3" "$fixture/nopy/python3"
printf '#!/bin/sh\nexec "%s" "$@"\n' "$real_python" > "$fixture/pybin/python"
chmod +x "$fixture/pybin/python3" "$fixture/nopy/python3" "$fixture/pybin/python"
PATH="$fixture/pybin:/usr/bin:/bin" "$fixture/.praukron/praukron" --version \
  | grep -Fq "praukron $(cat "$root/VERSION")"
# With no usable Python it says so, rather than failing obscurely.
status=0
PATH="$fixture/nopy" "$fixture/.praukron/praukron" --version 2> "$fixture/nopy/err" || status=$?
test "$status" -eq 127
grep -Fq 'Python 3.9 or newer' "$fixture/nopy/err"
# PowerShell and cmd cannot run the POSIX entry; a batch file beside it, with
# the CRLF endings batch files need, kept so by the attribute block below.
test -f "$fixture/.praukron/praukron.cmd"
test "$(tr -d '\r' < "$fixture/.praukron/praukron.cmd" | wc -c)" -lt "$(wc -c < "$fixture/.praukron/praukron.cmd")"
grep -Fq '%~dp0praukron' "$fixture/.praukron/praukron.cmd"
# The runtime reports its own version, never the tracked project's.
printf '9.9.9\n' > "$fixture/VERSION"
"$fixture/.praukron/praukron" --version | grep -Fvq '9.9.9'
rm "$fixture/VERSION"
(cd "$fixture" && .praukron/praukron validate) | grep -Fq 'consistent'
(cd "$fixture" && .praukron/praukron compile) >/dev/null
test -f "$fixture/.praukron/compiled/project.json"
(cd "$fixture" && .praukron/praukron status) | grep -Fq 'tasks'
# Compiled state is disposable: deleting it loses nothing.
cp -R "$fixture/.praukron/compiled" "$fixture/first-compile"
rm -rf "$fixture/.praukron/compiled"
(cd "$fixture" && .praukron/praukron compile) >/dev/null
for file in project.json README.md STATE.md TASK_GRAPH.md; do
  cmp "$fixture/first-compile/$file" "$fixture/.praukron/compiled/$file"
done
rm -rf "$fixture/first-compile"

for command in init work decide checkpoint resume coordinate baseline dashboard help; do
  test -f "$fixture/.praukron/commands/pkr-$command.md"
  test -f "$fixture/.claude/commands/pkr-$command.md"
  test -f "$fixture/.opencode/commands/pkr-$command.md"
done
# The workflows are pkr-<name>: nothing is installed under the old names, and
# no installed guidance tells anyone to type or read one.
old_names='praukron-\(init\|work\|decide\|checkpoint\|resume\|coordinate\|baseline\)'
for dir in .praukron/commands .claude/commands .opencode/commands; do
  if ls "$fixture/$dir" | grep -q "^$old_names\.md\$"; then
    echo "a workflow was installed under its old name in $dir" >&2
    exit 1
  fi
done
if grep -rn "$old_names" "$fixture/AGENTS.md" "$fixture/CLAUDE.md" "$fixture/.praukron/commands" \
    "$fixture/.claude" "$fixture/.opencode" "$fixture/.agents" "$fixture/.praukron/chronicle" \
    "$fixture/output"; then
  echo "installed guidance still names a workflow by its old name" >&2
  exit 1
fi
for command in init work decide checkpoint resume coordinate baseline dashboard help; do
  grep -Fq "\`/pkr-$command" "$fixture/AGENTS.md"
done
grep -Fq '`/pkr-resume`' "$fixture/CLAUDE.md"
grep -Fq '.praukron/commands/pkr-<argument>.md' "$fixture/.agents/skills/praukron/SKILL.md"
# Initialization records nothing about the past on its own; the baseline is a
# separate workflow the owner has to ask for (ADR-037).
if ls "$fixture/.praukron/chronicle/ADR/"ADR-*.md >/dev/null 2>&1; then
  echo "a fresh install must contain no ADR" >&2
  exit 1
fi
grep -Fq 'only when the project owner explicitly asks' \
  "$fixture/.praukron/commands/pkr-baseline.md"
grep -Fq 'initialization never runs it' "$fixture/.praukron/commands/pkr-init.md"
grep -Fq '/pkr-baseline' "$fixture/AGENTS.md"
grep -Fq 'baseline' "$fixture/.agents/skills/praukron/SKILL.md"
grep -Fq '.praukron/commands/pkr-baseline.md' "$fixture/.claude/commands/pkr-baseline.md"
grep -Fq 'Origin: RECONSTRUCTED' "$fixture/.praukron/chronicle/ADR/README.md"
# A host command file must name a document that was actually installed.
grep -Fq '.praukron/commands/pkr-work.md' "$fixture/.claude/commands/pkr-work.md"
grep -Fq '# Keep agent rules' "$fixture/AGENTS.md"
grep -Fq '# Keep Claude rules' "$fixture/CLAUDE.md"
# Both entry files make the index the first project-context read (ADR-047).
grep -Fq '1. Read `.praukron/chronicle/INDEX.md`.' "$fixture/AGENTS.md"
grep -Fq 'Read `.praukron/chronicle/INDEX.md` before anything else' "$fixture/CLAUDE.md"
grep -Fxq '@AGENTS.md' "$fixture/CLAUDE.md"
test "$(grep -Fc '<!-- project-praukron-claude:start -->' "$fixture/CLAUDE.md")" -eq 1
grep -Fq 'do not wait for a Praukron command' "$fixture/AGENTS.md"
grep -Fq 'context, token, time, session, rate, or quota limit' "$fixture/AGENTS.md"
grep -Fq 'Record every new work request as a task before implementation' \
  "$fixture/.praukron/chronicle/README.md"
grep -Fq 'Append an ADR as soon as a material choice is made' \
  "$fixture/.praukron/chronicle/README.md"
grep -Fq 'Do not edit' "$fixture/.praukron/compiled/README.md"
grep -Fq 'Given <precondition>' "$fixture/.praukron/chronicle/ACCEPTANCE.md"
grep -Fq 'ACCEPTANCE_FAILURE' "$fixture/.praukron/chronicle/ACCEPTANCE.md"
grep -Fq 'Exit authority' "$fixture/.praukron/chronicle/PHASES.md"
# A project can name itself; the field ships present and empty so the next
# project is shown it exists without being made to fill it (ADR-030).
grep -Eq '^Project:' "$fixture/.praukron/chronicle/PHASES.md"
grep -Fq '$praukron init existing' "$fixture/output"
grep -Fq '/pkr-init existing' "$fixture/output"
grep -Fq '.praukron/commands/pkr-init.md in existing mode' "$fixture/output"

grep -Fq '$ARGUMENTS' "$fixture/.opencode/commands/pkr-decide.md"

# Both entry modes must preserve every record and customized instruction.
for file in README PHASES TASKS ACCEPTANCE INTENT HANDOFF JOURNAL; do
  printf '\nKEEP %s\n' "$file" >> "$fixture/.praukron/chronicle/$file.md"
done
printf '\nKEEP ADR\n' >> "$fixture/.praukron/chronicle/ADR/README.md"
printf '\nCUSTOM\n' >> "$fixture/.praukron/commands/pkr-work.md"
cp -R "$fixture/.praukron/chronicle" "$fixture/saved"
cp "$fixture/.praukron/commands/pkr-work.md" "$fixture/saved-work"
cp "$fixture/AGENTS.md" "$fixture/saved-agents"
cp "$fixture/CLAUDE.md" "$fixture/saved-claude"
for mode in existing new; do
  "$root/install.sh" "$mode" "$fixture" --no-link > "$fixture/output"
  for file in README PHASES TASKS ACCEPTANCE INTENT HANDOFF JOURNAL; do
    cmp "$fixture/saved/$file.md" "$fixture/.praukron/chronicle/$file.md"
  done
  cmp "$fixture/saved/ADR/README.md" "$fixture/.praukron/chronicle/ADR/README.md"
  cmp "$fixture/saved-work" "$fixture/.praukron/commands/pkr-work.md"
  cmp "$fixture/saved-agents" "$fixture/AGENTS.md"
  cmp "$fixture/saved-claude" "$fixture/CLAUDE.md"
  grep -Fq 'Guidance kept because it was edited' "$fixture/output"
  grep -Fq '.praukron/commands/pkr-work.md' "$fixture/output"
  test -f "$fixture/.praukron/upgrade/.praukron/commands/pkr-work.md"
  grep -Fq '$praukron resume' "$fixture/output"
done
test "$(grep -Fc '<!-- project-praukron:start -->' "$fixture/AGENTS.md")" -eq 1
test "$(grep -Fxc '@AGENTS.md' "$fixture/CLAUDE.md")" -eq 1

# Guidance keeps up with the runtime (ADR-040). A release that changes its
# guidance replaces what nobody edited and stages what somebody did.
make_source() {
  # $1: a copy of this source whose guidance says something new.
  mkdir -p "$1"
  (cd "$root" && tar -cf - --exclude ./.git .) | (cd "$1" && tar -xf -)
  for file in "$1"/.praukron/commands/pkr-*.md "$1"/.claude/commands/pkr-*.md \
    "$1"/.opencode/commands/pkr-*.md "$1/.agents/skills/praukron/SKILL.md" \
    "$1/templates/chronicle/README.md"; do
    printf '\nNEW GUIDANCE %s\n' "$2" >> "$file"
  done
  awk -v tag="$2" '/<!-- project-praukron:end -->/ { print "NEW BLOCK " tag } { print }' \
    "$1/AGENTS.md" > "$1/AGENTS.tmp" && mv "$1/AGENTS.tmp" "$1/AGENTS.md"
  awk -v tag="$2" '/<!-- project-praukron-claude:end -->/ { print "NEW CLAUDE " tag } { print }' \
    "$1/templates/claude/CLAUDE.md" > "$1/CLAUDE.tmp" && mv "$1/CLAUDE.tmp" "$1/templates/claude/CLAUDE.md"
}
outside_block() {
  awk '/<!-- project-praukron:start -->/ { on = 1 } !on { print } /<!-- project-praukron:end -->/ { on = 0 }' "$1"
}
records_of() {
  for file in PHASES TASKS ACCEPTANCE INTENT HANDOFF JOURNAL; do
    cksum < "$1/.praukron/chronicle/$file.md"
  done
  cksum < "$1/.praukron/chronicle/ADR/README.md"
}
guide="$fixture/guidance"
mkdir -p "$guide"
printf '# Before\n' > "$guide/AGENTS.md"
"$root/install.sh" "$guide" --no-link >/dev/null
test -f "$guide/.praukron/runtime/GUIDANCE"
printf '\n# After\n' >> "$guide/AGENTS.md"
printf '\n## T-001: Real work\n- Status: TODO\n- Phase: P-NONE\n- Validation: UNTESTED\n- Dependencies: none\n- AC: AC-T-001\n- Evidence:\n- Governed by: none\n' >> "$guide/.praukron/chronicle/TASKS.md"
printf '\nCUSTOM WORK\n' >> "$guide/.praukron/commands/pkr-work.md"
cp "$guide/.praukron/commands/pkr-work.md" "$fixture/custom-work"
outside_block "$guide/AGENTS.md" > "$fixture/outside-before"
records_of "$guide" > "$fixture/records-before"
make_source "$fixture/source-two" two
"$fixture/source-two/install.sh" "$guide" --no-link > "$guide/output"
# Unedited guidance is replaced, and named.
for command in init decide checkpoint resume coordinate baseline dashboard help; do
  cmp "$fixture/source-two/.praukron/commands/pkr-$command.md" "$guide/.praukron/commands/pkr-$command.md"
done
for command in init work decide checkpoint resume coordinate baseline dashboard help; do
  cmp "$fixture/source-two/.claude/commands/pkr-$command.md" "$guide/.claude/commands/pkr-$command.md"
  cmp "$fixture/source-two/.opencode/commands/pkr-$command.md" "$guide/.opencode/commands/pkr-$command.md"
done
cmp "$fixture/source-two/.agents/skills/praukron/SKILL.md" "$guide/.agents/skills/praukron/SKILL.md"
cmp "$fixture/source-two/templates/chronicle/README.md" "$guide/.praukron/chronicle/README.md"
grep -Fq 'NEW BLOCK two' "$guide/AGENTS.md"
grep -Fq 'NEW CLAUDE two' "$guide/CLAUDE.md"
grep -Fq 'CLAUDE.md (Praukron block)' "$guide/output"
test "$(grep -Fc '<!-- project-praukron:start -->' "$guide/AGENTS.md")" -eq 1
grep -Fq 'Guidance upgraded' "$guide/output"
grep -Fq '.claude/commands/pkr-init.md' "$guide/output"
grep -Fq 'AGENTS.md (Praukron block)' "$guide/output"
# Only the block moved; the project's own rules around it did not.
outside_block "$guide/AGENTS.md" | cmp "$fixture/outside-before" -
# Edited guidance stays exactly as it was, with the new version beside it.
cmp "$fixture/custom-work" "$guide/.praukron/commands/pkr-work.md"
cmp "$fixture/source-two/.praukron/commands/pkr-work.md" \
  "$guide/.praukron/upgrade/.praukron/commands/pkr-work.md"
grep -Fq 'Guidance kept because it was edited' "$guide/output"
records_of "$guide" | cmp "$fixture/records-before" -

# An edited Praukron block is kept and staged like any other edited guidance.
awk '/<!-- project-praukron:end -->/ { print "MY OWN RULE" } { print }' "$guide/AGENTS.md" > "$guide/AGENTS.tmp"
mv "$guide/AGENTS.tmp" "$guide/AGENTS.md"
cp "$guide/AGENTS.md" "$fixture/custom-agents"
# So is an edited chronicle guide.
printf '\nMY OWN CHRONICLE RULE\n' >> "$guide/.praukron/chronicle/README.md"
cp "$guide/.praukron/chronicle/README.md" "$fixture/custom-chronicle-guide"
make_source "$fixture/source-three" three
"$fixture/source-three/install.sh" "$guide" --no-link > "$guide/output"
cmp "$fixture/custom-agents" "$guide/AGENTS.md"
cmp "$fixture/source-three/AGENTS.md" "$guide/.praukron/upgrade/AGENTS.md"
cmp "$fixture/custom-chronicle-guide" "$guide/.praukron/chronicle/README.md"
cmp "$fixture/source-three/templates/chronicle/README.md" \
  "$guide/.praukron/upgrade/.praukron/chronicle/README.md"
grep -Fxq '  .praukron/chronicle/README.md' "$guide/output"
grep -Fq 'NEW GUIDANCE three' "$guide/.praukron/commands/pkr-init.md"
records_of "$guide" | cmp "$fixture/records-before" -

# A person who accepts the staged version whole has an unedited file again, and
# a later release replaces it.
cp "$guide/.praukron/upgrade/.praukron/chronicle/README.md" "$guide/.praukron/chronicle/README.md"
make_source "$fixture/source-accepted" accepted
"$fixture/source-accepted/install.sh" "$guide" --no-link > "$guide/output"
cmp "$fixture/source-accepted/templates/chronicle/README.md" "$guide/.praukron/chronicle/README.md"
cmp "$fixture/custom-agents" "$guide/AGENTS.md"
cmp "$fixture/custom-work" "$guide/.praukron/commands/pkr-work.md"

# With no record of what was installed, a difference can only mean an edit.
rm "$guide/.praukron/runtime/GUIDANCE"
cp "$guide/.praukron/commands/pkr-init.md" "$fixture/unrecorded-init"
make_source "$fixture/source-four" four
"$fixture/source-four/install.sh" "$guide" --no-link > "$guide/output"
cmp "$fixture/unrecorded-init" "$guide/.praukron/commands/pkr-init.md"
cmp "$fixture/source-four/.praukron/commands/pkr-init.md" \
  "$guide/.praukron/upgrade/.praukron/commands/pkr-init.md"
records_of "$guide" | cmp "$fixture/records-before" -

# An older runtime does not replace a newer one unless asked to.
printf '999.0.0\n' > "$guide/.praukron/runtime/VERSION"
snapshot() { (cd "$1" && find . -type f ! -name output -exec cksum {} + | LC_ALL=C sort); }
snapshot "$guide" > "$fixture/before-downgrade"
if "$root/install.sh" "$guide" --no-link > "$guide/output" 2>&1; then
  echo "an older runtime replaced a newer one" >&2
  exit 1
fi
grep -Fq 'Refusing to install' "$guide/output"
snapshot "$guide" | cmp "$fixture/before-downgrade" -
"$root/install.sh" "$guide" --no-link --allow-downgrade >/dev/null
cmp "$root/VERSION" "$guide/.praukron/runtime/VERSION"
records_of "$guide" | cmp "$fixture/records-before" -
# `--ref` names what to download; it means nothing to a local source.
if "$root/install.sh" "$guide" --no-link --ref v0.4.6 >/dev/null 2>&1; then
  exit 1
fi

# A Git repository gets one marked .gitattributes block, and parallel appends
# to the journal and the ADR index merge without conflict (ADR-041).
test ! -e "$fixture/.gitattributes"
repo="$fixture/gitrepo"
mkdir -p "$repo"
( cd "$repo" && git init -q -b main )
printf '*.png binary\n' > "$repo/.gitattributes"
"$root/install.sh" "$repo" --no-link >/dev/null
"$root/install.sh" "$repo" --no-link >/dev/null
test "$(grep -c '^# praukron:start' "$repo/.gitattributes")" -eq 1
grep -Fxq '*.png binary' "$repo/.gitattributes"
grep -Fxq '.praukron/chronicle/JOURNAL.md merge=union' "$repo/.gitattributes"
grep -Fxq '.praukron/chronicle/ADR/README.md merge=union' "$repo/.gitattributes"
grep -Fxq '.praukron/compiled/** linguist-generated=true' "$repo/.gitattributes"
grep -Fxq '.praukron/praukron.cmd -text' "$repo/.gitattributes"
g() { git -C "$repo" -c user.name=test -c user.email=test@example.com "$@"; }
g add -A && g commit -qm base
g checkout -qb one
printf '\n## 2026-01-01 — T-ONE\n\n- Did: one.\n' >> "$repo/.praukron/chronicle/JOURNAL.md"
printf -- '- [ADR-001](ADR-001.md) — One (ACCEPTED)\n' >> "$repo/.praukron/chronicle/ADR/README.md"
g commit -qam one
g checkout -q main
g checkout -qb two
printf '\n## 2026-01-01 — T-TWO\n\n- Did: two.\n' >> "$repo/.praukron/chronicle/JOURNAL.md"
printf -- '- [ADR-002](ADR-002.md) — Two (ACCEPTED)\n' >> "$repo/.praukron/chronicle/ADR/README.md"
g commit -qam two
g merge -q --no-edit one
grep -Fq 'T-ONE' "$repo/.praukron/chronicle/JOURNAL.md"
grep -Fq 'T-TWO' "$repo/.praukron/chronicle/JOURNAL.md"
grep -Fq 'ADR-001' "$repo/.praukron/chronicle/ADR/README.md"
grep -Fq 'ADR-002' "$repo/.praukron/chronicle/ADR/README.md"
if grep -q '^<<<<<<<' "$repo/.praukron/chronicle/JOURNAL.md" "$repo/.praukron/chronicle/ADR/README.md"; then
  exit 1
fi

mkdir "$fixture/new project"
"$root/install.sh" new "$fixture/new project" --no-link > "$fixture/output-new"
grep -Fq '$praukron init new' "$fixture/output-new"

# An interrupted installation can be repaired without resetting existing tasks.
mkdir -p "$fixture/partial/.praukron/chronicle"
cp "$fixture/saved/TASKS.md" "$fixture/partial/.praukron/chronicle/TASKS.md"
"$root/install.sh" existing "$fixture/partial" --no-link >/dev/null
cmp "$fixture/saved/TASKS.md" "$fixture/partial/.praukron/chronicle/TASKS.md"
for file in README PHASES ACCEPTANCE INTENT HANDOFF JOURNAL; do
  cmp "$root/templates/chronicle/$file.md" "$fixture/partial/.praukron/chronicle/$file.md"
done
cmp "$root/templates/chronicle/ADR/README.md" \
  "$fixture/partial/.praukron/chronicle/ADR/README.md"
# compiled state appears only after compiling
test ! -d "$fixture/partial/.praukron/compiled"

# Upgrading over existing generated views must refresh them. Every other case
# in this suite installs into a directory that has none, which is exactly why
# this defect shipped: the upgrade path had never been exercised (ADR-031).
upgrade="$fixture/upgrade"
mkdir -p "$upgrade"
"$root/install.sh" "$upgrade" --no-link >/dev/null
printf '\n## T-001: Real work\n- Status: DONE\n- Phase: P-NONE\n- Validation: SYNTHETIC\n- Dependencies: none\n- AC: AC-T-001\n- Evidence: recorded\n- Governed by: none\n' >> "$upgrade/.praukron/chronicle/TASKS.md"
printf '\n## AC-T-001 — Real work\n\n- `AC-T-001-01` — It exists. `INSPECTION` · `PASS`\n  - Evidence: it does.\n' >> "$upgrade/.praukron/chronicle/ACCEPTANCE.md"
( cd "$upgrade" && .praukron/praukron compile >/dev/null && .praukron/praukron dashboard >/dev/null )
# Stand in for output written by an older release.
printf 'STALE\n' > "$upgrade/.praukron/compiled/dashboard.html"
printf 'STALE\n' > "$upgrade/.praukron/compiled/STATE.md"
# A chronicle from before COORDINATION.md gains the template; one that has the
# file keeps the coordinator's records (ADR-075).
printf '# Coordination\n\n## CV-01: Kept\n- Status: ACTIVE\n' > "$upgrade/coordination"
cp "$upgrade/coordination" "$upgrade/.praukron/chronicle/COORDINATION.md"
# Likewise CODE.md: installed when absent, never replaced (SPEC 2.9).
rm "$upgrade/.praukron/chronicle/CODE.md"
"$root/install.sh" "$upgrade" --no-link >/dev/null
cmp "$root/templates/chronicle/CODE.md" "$upgrade/.praukron/chronicle/CODE.md"
printf '# Code references\n\nKept.\n' > "$upgrade/code"
cp "$upgrade/code" "$upgrade/.praukron/chronicle/CODE.md"
"$root/install.sh" "$upgrade" --no-link > "$upgrade/output"
cmp "$upgrade/coordination" "$upgrade/.praukron/chronicle/COORDINATION.md"
cmp "$upgrade/code" "$upgrade/.praukron/chronicle/CODE.md"
# AUTHORITY.md: installed when absent, never replaced; the owner's grants stay.
rm "$upgrade/.praukron/chronicle/AUTHORITY.md"
"$root/install.sh" "$upgrade" --no-link >/dev/null
cmp "$root/templates/chronicle/AUTHORITY.md" "$upgrade/.praukron/chronicle/AUTHORITY.md"
printf '# Agent authority\n\nKept.\n' > "$upgrade/authority"
cp "$upgrade/authority" "$upgrade/.praukron/chronicle/AUTHORITY.md"
# A handoff of several sections stays as it is: only `handoff set` moves its
# older sections, never an upgrade.
printf '# Handoff\n\n## CHECKPOINT 2026-12-04 10:00: two\n\nNewer.\n\n## CHECKPOINT 2026-12-03 10:00: one\n\nOlder.\n' > "$upgrade/handoff"
cp "$upgrade/handoff" "$upgrade/.praukron/chronicle/HANDOFF.md"
"$root/install.sh" "$upgrade" --no-link > "$upgrade/output"
cmp "$upgrade/authority" "$upgrade/.praukron/chronicle/AUTHORITY.md"
cmp "$upgrade/handoff" "$upgrade/.praukron/chronicle/HANDOFF.md"
test ! -e "$upgrade/.praukron/chronicle/archive"
grep -Fq 'Generated views were refreshed' "$upgrade/output"
grep -Fvq 'STALE' "$upgrade/.praukron/compiled/dashboard.html"
grep -Fvq 'STALE' "$upgrade/.praukron/compiled/STATE.md"
grep -Fq 'generatorVersion' "$upgrade/.praukron/compiled/project.json"
# The refreshed views must come from the version that just installed.
grep -Fq "\"generatorVersion\": \"$(cat "$root/VERSION")\"" "$upgrade/.praukron/compiled/project.json"

# Authority that does not validate must not fail the installation, and must
# not leave the reader guessing what to do.
printf '\n## T-BROKEN: Bad\n- Status: DONE\n- Phase: P-NONE\n- Validation: SYNTHETIC\n- Dependencies: T-GHOST\n- AC: AC-T-NOPE\n- Evidence: x\n- Governed by: none\n' >> "$upgrade/.praukron/chronicle/TASKS.md"
"$root/install.sh" "$upgrade" --no-link > "$upgrade/output-broken"
grep -Fq 'could not be refreshed' "$upgrade/output-broken"
grep -Fq 'praukron compile' "$upgrade/output-broken"
grep -Fq 'T-BROKEN' "$upgrade/.praukron/chronicle/TASKS.md"
grep -Fq 'Fix what `.praukron/praukron validate`' "$upgrade/output-broken"

# A downgrade over views a newer release wrote names that cause and gives a
# command that succeeds; validate has nothing to report, so it is not sent there.
newer="$fixture/source-newer"
make_source "$newer" newer
printf '999.0.0\n' > "$newer/VERSION"
down="$fixture/downgrade"
mkdir -p "$down"
"$newer/install.sh" "$down" --no-link >/dev/null
printf '\n## T-001: Real work\n- Status: DONE\n- Phase: P-NONE\n- Validation: SYNTHETIC\n- Dependencies: none\n- AC: AC-T-001\n- Evidence: recorded\n- Governed by: none\n' >> "$down/.praukron/chronicle/TASKS.md"
printf '\n## AC-T-001 — Real work\n\n- `AC-T-001-01` — It exists. `INSPECTION` · `PASS`\n  - Evidence: it does.\n' >> "$down/.praukron/chronicle/ACCEPTANCE.md"
( cd "$down" && .praukron/praukron compile >/dev/null && .praukron/praukron graph >/dev/null \
  && .praukron/praukron dashboard >/dev/null )
grep -Fq '"generatorVersion": "999.0.0"' "$down/.praukron/compiled/project.json"
"$root/install.sh" "$down" --no-link --allow-downgrade > "$down/output"
grep -Fq 'a newer release of Praukron wrote' "$down/output"
grep -Fq '.praukron/praukron compile --force && .praukron/praukron graph --force && .praukron/praukron dashboard --force' \
  "$down/output"
if grep -Fq 'Fix what' "$down/output"; then
  echo "a downgrade sent the reader to validate, which reports nothing" >&2
  exit 1
fi
( cd "$down" && .praukron/praukron validate --quiet >/dev/null )
( cd "$down" && .praukron/praukron compile --force >/dev/null && .praukron/praukron graph --force >/dev/null \
  && .praukron/praukron dashboard --force >/dev/null )
grep -Fq "\"generatorVersion\": \"$(cat "$root/VERSION")\"" "$down/.praukron/compiled/project.json"

# A stale installation is visible to someone who never reinstalls.
stale="$fixture/stale"
mkdir -p "$stale"
"$root/install.sh" "$stale" --no-link >/dev/null
printf '\n## T-001: Real work\n- Status: DONE\n- Phase: P-NONE\n- Validation: SYNTHETIC\n- Dependencies: none\n- AC: AC-T-001\n- Evidence: recorded\n- Governed by: none\n' >> "$stale/.praukron/chronicle/TASKS.md"
printf '\n## AC-T-001 — Real work\n\n- `AC-T-001-01` — It exists. `INSPECTION` · `PASS`\n  - Evidence: it does.\n' >> "$stale/.praukron/chronicle/ACCEPTANCE.md"
( cd "$stale" && .praukron/praukron compile >/dev/null )
sed 's/"generatorVersion": "[^"]*"/"generatorVersion": "0.0.1"/' \
  "$stale/.praukron/compiled/project.json" > "$stale/patched.json"
mv "$stale/patched.json" "$stale/.praukron/compiled/project.json"
( cd "$stale" && .praukron/praukron status ) | grep -Fq 'written by praukron 0.0.1'

# Upgrading a v0.2 project must relocate its chronicle without rewriting it.
legacy2="$fixture/v02"
mkdir -p "$legacy2/prokron/ADR" "$legacy2/.prokron" "$legacy2/commands" "$legacy2/bin"
mkdir -p "$legacy2/.prokron-runtime/prokron" "$legacy2/.claude/commands"
cp "$root"/templates/chronicle/*.md "$legacy2/prokron/"
cp "$root/templates/chronicle/ADR/README.md" "$legacy2/prokron/ADR/README.md"
printf '\n## T-V02-01: Carry a record across the move\n- Status: TODO\n- Phase: P-NONE\n- Validation: UNTESTED\n- Dependencies: none\n- AC: AC-T-V02-01\n- Evidence: —\n- Governed by: ADR-001\n' >> "$legacy2/prokron/TASKS.md"
printf '\n## AC-T-V02-01 — Carry a record across the move\n\n- `AC-T-V02-01-01` — It survived. `INSPECTION` · `NOT_RUN`\n  - Evidence: —\n' >> "$legacy2/prokron/ACCEPTANCE.md"
printf '# ADR-001: Keep it\n- Date: 2026-01-01\n- Status: ACCEPTED\n- Decision: Keep it.\n' > "$legacy2/prokron/ADR/ADR-001.md"
printf 'stale\n' > "$legacy2/.prokron/STATE.md"
printf 'stale\n' > "$legacy2/.prokron/task-graph.mmd"
printf 'Follow `commands/prokron-work.md`.\n' > "$legacy2/.claude/commands/prokron-work.md"
printf 'CUSTOM WORK\n' > "$legacy2/commands/prokron-work.md"
printf 'old\n' > "$legacy2/.prokron-runtime/prokron/cli.py"
printf 'old\n' > "$legacy2/bin/prokron"
cp "$legacy2/prokron/TASKS.md" "$fixture/saved-v02-tasks"
"$root/install.sh" existing "$legacy2" --no-link > "$legacy2/output"
grep -Fq 'A v0.2 chronicle was found' "$legacy2/output"
( cd "$legacy2" && .praukron/praukron status ) | grep -Fq 'Run `praukron migrate`'
( cd "$legacy2" && .praukron/praukron migrate ) | grep -Fq 'Nothing was changed'
test -f "$legacy2/prokron/TASKS.md"
( cd "$legacy2" && .praukron/praukron migrate --apply ) | grep -Fq 'Relocated'
# A relocation moves records; it never rewrites them.
cmp "$fixture/saved-v02-tasks" "$legacy2/.praukron/chronicle/TASKS.md"
test -f "$legacy2/.praukron/chronicle/ADR/ADR-001.md"
grep -Fq 'CUSTOM WORK' "$legacy2/.praukron/commands/pkr-work.md"
grep -Fq '.praukron/commands/pkr-work.md' "$legacy2/.claude/commands/prokron-work.md"
test ! -e "$legacy2/prokron"
test ! -e "$legacy2/commands"
test ! -e "$legacy2/bin"
test ! -e "$legacy2/.prokron-runtime"
test ! -e "$legacy2/.prokron/STATE.md"
test ! -e "$legacy2/.prokron/task-graph.mmd"
( cd "$legacy2" && .praukron/praukron validate ) | grep -Fq 'consistent'
( cd "$legacy2" && .praukron/praukron explain T-V02-01 ) | grep -Fq 'Carry a record'

# Upgrading a v0.1 project must not strand its chronicle.
legacy="$fixture/legacy"
mkdir -p "$legacy/.prokron"
( cd "$legacy" && git init -q )
printf '# Tasks\n\n## T-OLD-01: Ship it\n- Status: DONE\n- Validation: SYNTHETIC\n- Dependencies: none\n- Acceptance: It ships.\n- Evidence: It shipped.\n- Governed by: ADR-001\n' > "$legacy/.prokron/TASKS.md"
printf '# Decisions\n\n## ADR-001: Do it\n- Date: 2026-01-01\n- Status: ACCEPTED\n- Decision: Do it.\n' > "$legacy/.prokron/DECISIONS.md"
printf '# State\n\n## Next\n- Call the vendor.\n' > "$legacy/.prokron/STATE.md"
"$root/install.sh" existing "$legacy" --no-link > "$legacy/output"
grep -Fq 'praukron migrate' "$legacy/output"
( cd "$legacy" && .praukron/praukron status ) | grep -Fq 'praukron migrate'
( cd "$legacy" && .praukron/praukron migrate ) | grep -Fq 'Nothing was changed'
test -f "$legacy/.prokron/TASKS.md"
( cd "$legacy" && .praukron/praukron migrate --apply ) | grep -Fq 'Authority validates'
grep -Fq 'T-OLD-01' "$legacy/.praukron/chronicle/TASKS.md"
grep -Fq 'It ships.' "$legacy/.praukron/chronicle/ACCEPTANCE.md"
grep -Fq 'Call the vendor' "$legacy/.praukron/chronicle/HANDOFF.md"
test -f "$legacy/.praukron/chronicle/ADR/ADR-001.md"
ls -a "$legacy" | grep -q '^\.prokron-v0\.1-backup-'
( cd "$legacy" && .praukron/praukron validate ) | grep -Fq 'consistent'

# Do not follow links into other projects, including dangling links.
for path in AGENTS.md CLAUDE.md .praukron .agents .claude .opencode; do
  mkdir "$fixture/link-test"
  ln -s "$fixture/missing" "$fixture/link-test/$path"
  if "$root/install.sh" existing "$fixture/link-test" --no-link >/dev/null 2>&1; then
    echo "Unexpected success for symlink: $path" >&2
    exit 1
  fi
  test ! -e "$fixture/missing"
  rm "$fixture/link-test/$path"
  rmdir "$fixture/link-test"
done

# A misspelled mode is not silently accepted as a target directory.
if "$root/install.sh" invalid "$fixture" --no-link >/dev/null 2>&1; then
  exit 1
fi
if "$root/install.sh" invalid --no-link >/dev/null 2>&1; then
  exit 1
fi
if "$root/install.sh" existing "$fixture/nonexistent" --no-link >/dev/null 2>&1; then
  exit 1
fi
if "$root/install.sh" --nonsense "$fixture" >/dev/null 2>&1; then
  exit 1
fi

# Installing takes no arguments: the mode almost everyone wants is the default.
plain="$fixture/plain"
mkdir "$plain"
( cd "$plain" && "$root/install.sh" --no-link > output )
grep -Fq '$praukron init existing' "$plain/output"
test -f "$plain/.praukron/chronicle/TASKS.md"
test -x "$plain/.praukron/praukron"

# The command goes on PATH, in a directory that already exists and is already
# on it. Nothing is created, and no shell configuration is touched.
machine="$fixture/machine"
mkdir -p "$machine/.local/bin" "$machine/fake" "$machine/project/nested/deeper"
printf 'KEEP\n' > "$machine/.zshrc"
# The machine is not Windows, whatever runs this suite.
printf '#!/bin/sh\necho Linux\n' > "$machine/fake/uname"
chmod +x "$machine/fake/uname"
(
  export HOME="$machine"
  export PATH="$machine/fake:$machine/.local/bin:/usr/bin:/bin"
  "$root/install.sh" "$machine/project" > "$machine/output"
)
grep -Fq 'The command is `praukron`' "$machine/output"
test -x "$machine/.local/bin/praukron"
grep -Fq 'praukron-launcher' "$machine/.local/bin/praukron"
cmp "$machine/.zshrc" - <<'RC'
KEEP
RC
# Off Windows there is no batch launcher to leave behind.
test ! -e "$machine/.local/bin/praukron.cmd"
# It runs from anywhere inside the project, not only its root.
(
  export PATH="$machine/.local/bin:$PATH"
  cd "$machine/project/nested/deeper" && praukron validate
) | grep -Fq 'consistent'
# And it runs that project's own runtime, not a global copy.
# With a #! line: Git Bash reads a file as executable only by its content.
printf '#!/bin/sh\necho PROJECT-COPY\n' > "$machine/project/.praukron/praukron"
chmod +x "$machine/project/.praukron/praukron"
(
  export PATH="$machine/.local/bin:$PATH"
  cd "$machine/project/nested" && praukron anything
) | grep -Fq 'PROJECT-COPY'
# Outside any project it explains itself rather than failing obscurely.
(
  export PATH="$machine/.local/bin:$PATH"
  cd "$outside" && praukron status 2>&1 || true
) | grep -Fq 'No .praukron/'
# A `praukron` someone else put on PATH is never replaced, and with nowhere
# else to link, the installer says how to run it instead.
other="$fixture/other"
mkdir -p "$other/.local/bin" "$other/project"
printf '#!/bin/sh\necho NOT OURS\n' > "$other/.local/bin/praukron"
chmod +x "$other/.local/bin/praukron"
(
  export HOME="$other"
  export PATH="$other/.local/bin:/usr/bin:/bin"
  "$root/install.sh" "$other/project" > "$other/output"
)
grep -Fq 'NOT OURS' "$other/.local/bin/praukron"
grep -Fq 'alias praukron=' "$other/output"
# On Windows (Git Bash, MSYS, Cygwin) PowerShell and cmd need a batch launcher
# beside the POSIX one, and one somebody else wrote is never replaced.
win="$fixture/win"
mkdir -p "$win/.local/bin" "$win/fake" "$win/project" "$win/taken/.local/bin"
printf '#!/bin/sh\necho MINGW64_NT-10.0-26200\n' > "$win/fake/uname"
chmod +x "$win/fake/uname"
(
  export HOME="$win"
  export PATH="$win/fake:$win/.local/bin:/usr/bin:/bin"
  "$root/install.sh" "$win/project" > "$win/output"
)
grep -Fq 'praukron-launcher' "$win/.local/bin/praukron"
grep -Fq 'praukron-launcher' "$win/.local/bin/praukron.cmd"
grep -Fq 'praukron.cmd' "$win/.local/bin/praukron.cmd"
test "$(tr -d '\r' < "$win/.local/bin/praukron.cmd" | wc -c)" -lt "$(wc -c < "$win/.local/bin/praukron.cmd")"
grep -Fq 'Windows user PATH' "$win/output"
printf '@echo NOT OURS\r\n' > "$win/taken/.local/bin/praukron.cmd"
(
  export HOME="$win/taken"
  export PATH="$win/fake:$win/taken/.local/bin:/usr/bin:/bin"
  "$root/install.sh" "$win/project" > "$win/taken/output"
)
grep -Fq 'NOT OURS' "$win/taken/.local/bin/praukron.cmd"
test ! -e "$win/taken/.local/bin/praukron"
grep -Fq 'alias praukron=' "$win/taken/output"
# --no-link leaves the machine alone entirely.
optout="$fixture/optout"
mkdir -p "$optout/.local/bin" "$optout/project"
(
  export HOME="$optout"
  export PATH="$optout/.local/bin:/usr/bin:/bin"
  "$root/install.sh" "$optout/project" --no-link > "$optout/output"
)
test ! -e "$optout/.local/bin/praukron"
grep -Fq '.praukron/praukron' "$optout/output"

# A project installed before the guidance on a task's files and symbols
# (AC-T-CIL-MAP-05-03): upgrading replaces what nobody edited, stages what
# somebody did, and a task with no references stays valid.
older="$fixture/before-refs"
mkdir -p "$older"
(cd "$root" && tar -cf - --exclude ./.git .) | (cd "$older" && tar -xf -)
awk '/^Files and symbols: on create/ { skip = 1 } skip && /^$/ { skip = 0; next } !skip' \
  "$root/AGENTS.md" > "$older/AGENTS.md"
for file in .praukron/commands/pkr-work.md .praukron/commands/pkr-checkpoint.md \
    .agents/skills/praukron/SKILL.md templates/chronicle/README.md; do
  grep -Ev 'ref add|ref set|refs|symbolsUnresolved|scope capture|capture`|Python symbols' \
    "$root/$file" > "$older/$file"
done
cmp "$root/install.sh" "$older/install.sh"
refs="$fixture/refs-project"
mkdir -p "$refs"
"$older/install.sh" "$refs" --no-link >/dev/null
if grep -Fq 'ref add' "$refs/AGENTS.md" "$refs/.praukron/commands/pkr-work.md"; then
  echo "the earlier guidance already names ref add" >&2
  exit 1
fi
printf '\n## T-001: Real work\n- Status: DONE\n- Phase: P-NONE\n- Validation: SYNTHETIC\n- Dependencies: none\n- AC: AC-T-001\n- Evidence: recorded\n- Governed by: none\n' >> "$refs/.praukron/chronicle/TASKS.md"
printf '\n## AC-T-001 — Real work\n\n- `AC-T-001-01` — It exists. `INSPECTION` · `PASS`\n  - Evidence: it does.\n' >> "$refs/.praukron/chronicle/ACCEPTANCE.md"
printf '\nMY OWN CHECKPOINT RULE\n' >> "$refs/.praukron/commands/pkr-checkpoint.md"
cp "$refs/.praukron/commands/pkr-checkpoint.md" "$fixture/custom-checkpoint"
"$root/install.sh" "$refs" --no-link > "$refs/output"
for file in .praukron/commands/pkr-work.md .agents/skills/praukron/SKILL.md; do
  cmp "$root/$file" "$refs/$file"
done
cmp "$root/templates/chronicle/README.md" "$refs/.praukron/chronicle/README.md"
awk '/<!-- project-praukron:start -->/,/<!-- project-praukron:end -->/' "$root/AGENTS.md" > "$fixture/block-new"
awk '/<!-- project-praukron:start -->/,/<!-- project-praukron:end -->/' "$refs/AGENTS.md" | cmp "$fixture/block-new" -
cmp "$fixture/custom-checkpoint" "$refs/.praukron/commands/pkr-checkpoint.md"
cmp "$root/.praukron/commands/pkr-checkpoint.md" \
  "$refs/.praukron/upgrade/.praukron/commands/pkr-checkpoint.md"
grep -Fq 'Guidance kept because it was edited' "$refs/output"
(cd "$refs" && .praukron/praukron validate >/dev/null && .praukron/praukron refs T-001 > "$refs/refs-output")
grep -Fq '0 references' "$refs/refs-output"

# Installing into the checkout the installer runs from: some sources are their
# own targets, and the Agent skills pointer must not be added twice.
self="$fixture/self"
mkdir -p "$self"
(cd "$root" && tar -cf - --exclude ./.git .) | (cd "$self" && tar -xf -)
rm -rf "$self/.praukron/chronicle" "$self/.praukron/compiled" "$self/.praukron/runtime" \
  "$self/.praukron/upgrade" "$self/.praukron/recovery" "$self/.praukron/backup"
(cd "$self" && sh ./install.sh existing "$self" --no-link --with-wayfinder > "$self/output" 2>&1) || {
  cat "$self/output" >&2; echo "installing into its own checkout failed" >&2; exit 1; }
test -s "$self/.praukron/runtime/GUIDANCE"
test -f "$self/.praukron/wayfinder/TRACKER.md"
snapshot "$self" > "$fixture/self-first"
(cd "$self" && sh ./install.sh existing "$self" --no-link --with-wayfinder > "$self/output" 2>&1) || {
  cat "$self/output" >&2; echo "a second install into its own checkout failed" >&2; exit 1; }
snapshot "$self" | cmp "$fixture/self-first" - || {
  echo "a second install into its own checkout changed files" >&2; exit 1; }
agent_skills_in_block() {
  awk '/<!-- project-praukron:start -->/,/<!-- project-praukron:end -->/' "$1" | grep -Fxc '## Agent skills' || true
}
test "$(agent_skills_in_block "$self/AGENTS.md")" -eq 1 || {
  echo "the Agent skills pointer is not in its own checkout's block exactly once" >&2; exit 1; }

# An edited block is kept, yet gains or loses the Agent skills pointer with the
# extension; every other line stays as the project wrote it.
pointer="$root/templates/wayfinder/agent-skills.md"
kept="$fixture/kept-block"
mkdir -p "$kept"
printf '# Before\n' > "$kept/AGENTS.md"
"$root/install.sh" existing "$kept" --no-link >/dev/null
awk '/<!-- project-praukron:end -->/ { print "MY OWN RULE" } { print }' "$kept/AGENTS.md" > "$kept/AGENTS.tmp"
printf '\n# After, with no final newline' >> "$kept/AGENTS.tmp"
mv "$kept/AGENTS.tmp" "$kept/AGENTS.md"
cp "$kept/AGENTS.md" "$fixture/kept-before"
"$root/install.sh" existing "$kept" --no-link --with-wayfinder > "$kept/output"
test "$(agent_skills_in_block "$kept/AGENTS.md")" -eq 1 || {
  echo "an edited block did not gain the Agent skills pointer once" >&2; exit 1; }
awk '/<!-- project-praukron:end -->/ { while ((getline line < src) > 0) print line } { print }' \
  src="$pointer" "$fixture/kept-before" > "$fixture/kept-expected"
printf '%s' "$(cat "$fixture/kept-expected")" > "$fixture/kept-expected.tmp"
mv "$fixture/kept-expected.tmp" "$fixture/kept-expected"
cmp "$fixture/kept-expected" "$kept/AGENTS.md" || {
  echo "the kept AGENTS.md changed beyond the pointer" >&2; exit 1; }
awk '/<!-- project-praukron:end -->/ { while ((getline line < src) > 0) print line } { print }' \
  src="$pointer" "$root/AGENTS.md" | cmp - "$kept/.praukron/upgrade/AGENTS.md"
grep -Fq 'Guidance kept because it was edited' "$kept/output"
snapshot "$kept" > "$fixture/kept-first"
"$root/install.sh" existing "$kept" --no-link --with-wayfinder > "$kept/output"
snapshot "$kept" | cmp "$fixture/kept-first" - || {
  echo "a second install changed the kept block" >&2; exit 1; }
# Without the extension, exactly the shipped pointer's lines go.
"$root/install.sh" existing "$kept" --no-link --without-wayfinder > "$kept/output"
cmp "$fixture/kept-before" "$kept/AGENTS.md" || {
  echo "removing the extension did not remove exactly the pointer" >&2; exit 1; }
# A pointer that was itself edited is the project's: it stays.
"$root/install.sh" existing "$kept" --no-link --with-wayfinder > "$kept/output"
sed 's/^Upstream text yields to this file\.$/Upstream text yields to this file, mostly./' \
  "$kept/AGENTS.md" > "$kept/AGENTS.tmp"
mv "$kept/AGENTS.tmp" "$kept/AGENTS.md"
grep -Fq 'yields to this file, mostly.' "$kept/AGENTS.md"
cp "$kept/AGENTS.md" "$fixture/kept-own-pointer"
"$root/install.sh" existing "$kept" --no-link --without-wayfinder > "$kept/output"
cmp "$fixture/kept-own-pointer" "$kept/AGENTS.md" || {
  echo "removing the extension changed an edited pointer" >&2; exit 1; }

# A project installed from 4.3.0 has its workflows under their old names,
# praukron-<name>. Installing this head over it replaces each one nobody edited
# with its pkr-<name> file, keeps an edited one with the new version staged
# beside it, leaves the chronicle byte for byte as it was, and a second run
# changes nothing.
if [ -e "$root/.git" ]; then
  git -C "$root" rev-parse -q --verify 'v4.3.0^{commit}' >/dev/null || {
    echo "tag v4.3.0 is missing; fetch the tags (git fetch --tags) to test the upgrade from it" >&2
    exit 1
  }
  release="$fixture/release-4.3.0"
  git -C "$root" worktree add -q --detach "$release" v4.3.0
  upgrade="$fixture/from-4.3.0"
  mkdir -p "$upgrade"
  "$release/install.sh" existing "$upgrade" --no-link >/dev/null
  git -C "$root" worktree remove --force "$release"
  for command in init work decide checkpoint resume coordinate baseline; do
    test -f "$upgrade/.praukron/commands/praukron-$command.md"
    test -f "$upgrade/.claude/commands/praukron-$command.md"
    test -f "$upgrade/.opencode/commands/praukron-$command.md"
  done
  printf '\n## T-001: Real work\n- Status: DONE\n- Phase: P-NONE\n- Validation: SYNTHETIC\n- Dependencies: none\n- AC: AC-T-001\n- Evidence: recorded\n- Governed by: none\n' >> "$upgrade/.praukron/chronicle/TASKS.md"
  printf '\n## AC-T-001 — Real work\n\n- `AC-T-001-01` — It exists. `INSPECTION` · `PASS`\n  - Evidence: it does.\n' >> "$upgrade/.praukron/chronicle/ACCEPTANCE.md"
  cp "$upgrade/.praukron/commands/praukron-work.md" "$fixture/pristine-work"
  printf '\nMY OWN WORK RULE\n' >> "$upgrade/.praukron/commands/praukron-work.md"
  printf '\nMY OWN DECIDE ENTRY\n' >> "$upgrade/.claude/commands/praukron-decide.md"
  cp "$upgrade/.praukron/commands/praukron-work.md" "$fixture/old-work"
  cp "$upgrade/.claude/commands/praukron-decide.md" "$fixture/old-decide"
  # Every record of the project; the guide README.md is guidance, upgraded below.
  chronicle_of() { (cd "$1/.praukron/chronicle" && find . -type f ! -path ./README.md -exec cksum {} + | LC_ALL=C sort); }
  validation_of() { (cd "$1" && .praukron/praukron validate 2>&1 | grep -E '^ *(ERROR|error)' | LC_ALL=C sort) || true; }
  chronicle_of "$upgrade" > "$fixture/upgrade-chronicle"
  validation_of "$upgrade" > "$fixture/upgrade-errors-before"
  "$root/install.sh" existing "$upgrade" --no-link > "$upgrade/output"
  for command in init work decide checkpoint resume coordinate baseline dashboard help; do
    cmp "$root/.praukron/commands/pkr-$command.md" "$upgrade/.praukron/commands/pkr-$command.md"
    cmp "$root/.claude/commands/pkr-$command.md" "$upgrade/.claude/commands/pkr-$command.md"
    cmp "$root/.opencode/commands/pkr-$command.md" "$upgrade/.opencode/commands/pkr-$command.md"
    test ! -e "$upgrade/.opencode/commands/praukron-$command.md"
    [ "$command" = decide ] || test ! -e "$upgrade/.claude/commands/praukron-$command.md"
    [ "$command" = work ] || test ! -e "$upgrade/.praukron/commands/praukron-$command.md"
  done
  grep -Fq 'Guidance upgraded, unedited since the last install' "$upgrade/output"
  grep -Fq '.claude/commands/praukron-init.md, replaced by .claude/commands/pkr-init.md' "$upgrade/output"
  # An edited old file is the project's: kept as it was, the new one beside it.
  cmp "$fixture/old-work" "$upgrade/.praukron/commands/praukron-work.md"
  cmp "$fixture/old-decide" "$upgrade/.claude/commands/praukron-decide.md"
  cmp "$root/.praukron/commands/pkr-work.md" "$upgrade/.praukron/upgrade/.praukron/commands/praukron-work.md"
  cmp "$root/.claude/commands/pkr-decide.md" "$upgrade/.praukron/upgrade/.claude/commands/praukron-decide.md"
  grep -Fq 'Guidance kept because it was edited' "$upgrade/output"
  grep -Fxq '  .praukron/commands/praukron-work.md' "$upgrade/output"
  grep -Fxq '  .claude/commands/praukron-decide.md' "$upgrade/output"
  grep -Fq '/pkr-resume' "$upgrade/output"
  chronicle_of "$upgrade" | cmp "$fixture/upgrade-chronicle" - || {
    echo "upgrading from 4.3.0 changed the chronicle" >&2; exit 1; }
  # The unedited guide is the new template, and the output names it.
  cmp "$root/templates/chronicle/README.md" "$upgrade/.praukron/chronicle/README.md"
  grep -Fxq '  .praukron/chronicle/README.md' "$upgrade/output"
  test ! -e "$upgrade/.praukron/upgrade/.praukron/chronicle/README.md"
  validation_of "$upgrade" | cmp "$fixture/upgrade-errors-before" - || {
    echo "upgrading from 4.3.0 added a validation error" >&2; exit 1; }
  (cd "$upgrade" && .praukron/praukron validate >/dev/null)
  snapshot "$upgrade" > "$fixture/upgrade-first"
  cp "$upgrade/output" "$fixture/upgrade-first-output"
  "$root/install.sh" existing "$upgrade" --no-link > "$upgrade/output"
  snapshot "$upgrade" | cmp "$fixture/upgrade-first" - || {
    echo "a second install after the 4.3.0 upgrade changed files" >&2; exit 1; }
  grep -Fq 'Guidance upgraded' "$upgrade/output" && {
    echo "a second install upgraded guidance again" >&2; exit 1; }
  grep -Fxq '  .praukron/commands/praukron-work.md' "$upgrade/output"
  # Once the edited file is restored to what 4.3.0 installed, it goes too.
  cp "$fixture/pristine-work" "$upgrade/.praukron/commands/praukron-work.md"
  "$root/install.sh" existing "$upgrade" --no-link > "$upgrade/output"
  test ! -e "$upgrade/.praukron/commands/praukron-work.md"
  grep -Fq '.praukron/commands/praukron-work.md, replaced by .praukron/commands/pkr-work.md' "$upgrade/output"

  # Upgrades from older releases (T-INSTALL-EDITED-01). A release before 4.6.0
  # had CRLF text in a Windows checkout, so its installer recorded checksums of
  # CRLF text, while Git gives other checkouts of the project LF.
  endings() {
    # $1 lf|crlf, then files: rewrite each with those line endings.
    "$real_python" - "$@" <<'PY'
import sys
from pathlib import Path
for name in sys.argv[2:]:
    data = Path(name).read_bytes().replace(b"\r\n", b"\n")
    Path(name).write_bytes(data.replace(b"\n", b"\r\n") if sys.argv[1] == "crlf" else data)
PY
  }
  guidance_files() {
    # The files of $1, a release or a project, that hold guidance.
    find "$1/AGENTS.md" "$1/CLAUDE.md" "$1/templates/claude/CLAUDE.md" "$1/templates/chronicle/README.md" \
      "$1/.praukron/chronicle/README.md" "$1/.praukron/commands" "$1/.claude" "$1/.opencode" "$1/.agents" \
      -type f 2>/dev/null || true
  }
  each_guidance_file() {
    # $1 lf|crlf, $2 a release or a project. The paths hold no newline.
    guidance_files "$2" | (
      endings_to=$1
      set --
      while IFS= read -r file; do set -- "$@" "$file"; done
      endings "$endings_to" "$@"
    )
  }
  release_source() {
    # $1 release, $2 lf|crlf: its source at $fixture/release-$1-$2.
    git -C "$root" rev-parse -q --verify "v$1^{commit}" >/dev/null || {
      echo "tag v$1 is missing; fetch the tags (git fetch --tags) to test the upgrade from it" >&2
      exit 1
    }
    mkdir "$fixture/release-$1-$2"
    git -C "$root" -c core.autocrlf=false archive "v$1" | tar -xf - -C "$fixture/release-$1-$2"
    each_guidance_file "$2" "$fixture/release-$1-$2"
  }
  staged_by() {
    # The files the installer said it kept as edited, from its output.
    awk '/^Guidance kept because it was edited/ { on = 1; next } /^Merge what you want/ { on = 0 } on' "$1"
  }
  nothing_staged() {
    # $1 project, $2 what was upgraded.
    test ! -e "$1/.praukron/upgrade" && test -z "$(staged_by "$1/output")" || {
      echo "unedited guidance was staged as edited: $2" >&2
      staged_by "$1/output" >&2
      exit 1
    }
    test -z "$(find "$1" -name 'praukron-*.md' -not -path '*/runtime/*')" || {
      echo "an unedited workflow kept its old name: $2" >&2; exit 1; }
    cmp "$root/templates/chronicle/README.md" "$1/.praukron/chronicle/README.md"
    cmp "$root/.agents/skills/praukron/SKILL.md" "$1/.agents/skills/praukron/SKILL.md"
    cmp "$root/AGENTS.md" "$1/AGENTS.md"
    test "$(tr -d '\r' < "$1/CLAUDE.md" | grep -Fxc '@AGENTS.md')" -eq 1
  }
  for release in 1.2.2 2.3.0; do
    release_source "$release" crlf
    upgrade="$fixture/windows-$release"
    mkdir "$upgrade"
    sh "$fixture/release-$release-crlf/install.sh" new "$upgrade" --no-link >/dev/null
    each_guidance_file lf "$upgrade"
    cp -R "$upgrade" "$upgrade-edited"
    "$root/install.sh" existing "$upgrade" --no-link > "$upgrade/output"
    nothing_staged "$upgrade" "$release, recorded as CRLF, checked out as LF"

    # Beside it, the same project with files a person edited: one with LF, one
    # with CRLF, one with its last newline gone, one with a CR that is no line
    # ending, and the AGENTS.md block. Each is kept byte for byte.
    upgrade="$upgrade-edited"
    printf 'MY OWN RULE\n' >> "$upgrade/.praukron/commands/praukron-work.md"
    printf 'MY OWN RULE\n' >> "$upgrade/.agents/skills/praukron/SKILL.md"
    endings crlf "$upgrade/.agents/skills/praukron/SKILL.md"
    "$real_python" - "$upgrade" <<'PY'
import sys
from pathlib import Path
root = Path(sys.argv[1])
path = root / ".praukron/commands/praukron-init.md"
path.write_bytes(path.read_bytes().rstrip(b"\n"))
path = root / ".praukron/commands/praukron-decide.md"
path.write_bytes(path.read_bytes().replace(b" ", b" \r", 1))
path = root / "AGENTS.md"
path.write_bytes(path.read_bytes().replace(b"<!-- project-praukron:end", b"MY OWN RULE\n<!-- project-praukron:end"))
PY
    mkdir "$fixture/edited-$release"
    edited_files='.praukron/commands/praukron-init.md .praukron/commands/praukron-work.md
.praukron/commands/praukron-decide.md .agents/skills/praukron/SKILL.md AGENTS.md'
    for file in $edited_files; do cp "$upgrade/$file" "$fixture/edited-$release/$(basename "$file")"; done
    # A second run decides the same.
    for run in first second; do
      "$root/install.sh" existing "$upgrade" --no-link > "$upgrade/output"
      for file in $edited_files; do
        cmp "$fixture/edited-$release/$(basename "$file")" "$upgrade/$file"
        test -f "$upgrade/.praukron/upgrade/$file"
        staged_by "$upgrade/output" | grep -Fxq "  $file"
      done
      test "$(staged_by "$upgrade/output" | grep -c .)" -eq 5 || {
        echo "the $run upgrade from $release staged other files than the edited ones" >&2
        staged_by "$upgrade/output" >&2
        exit 1
      }
    done
  done

  # The other way round: recorded as LF, and the whole project, its record
  # included, checked out as CRLF.
  release_source 2.3.0 lf
  upgrade="$fixture/checked-out-crlf"
  mkdir "$upgrade"
  sh "$fixture/release-2.3.0-lf/install.sh" new "$upgrade" --no-link >/dev/null
  printf '# My rules\n' >> "$upgrade/AGENTS.md"
  each_guidance_file crlf "$upgrade"
  endings crlf "$upgrade/.praukron/runtime/GUIDANCE" "$upgrade/.praukron/runtime/VERSION"
  cp -R "$upgrade" "$upgrade-awk"
  "$root/install.sh" existing "$upgrade" --no-link > "$upgrade/output"
  # The block in AGENTS.md keeps the line endings of its file.
  { cat "$root/AGENTS.md"; printf '# My rules\n'; } > "$fixture/expected-agents"
  endings crlf "$fixture/expected-agents"
  cmp "$fixture/expected-agents" "$upgrade/AGENTS.md"
  cp "$root/AGENTS.md" "$upgrade/AGENTS.md"
  nothing_staged "$upgrade" "2.3.0, recorded as LF, checked out as CRLF"
  # The same with an awk that drops every CR it reads, as in Git for Windows,
  # and with a CR inside a line, which such an awk must not hide.
  upgrade="$upgrade-awk"
  mkdir "$fixture/awk-bin"
  cat > "$fixture/awk-bin/awk" <<SH
#!/bin/sh
for last; do :; done
if [ \$# -gt 1 ] && [ -f "\$last" ]; then
  tr -d '\\r' < "\$last" > "$fixture/awk-input.\$\$"
  n=\$#
  while [ "\$n" -gt 1 ]; do set -- "\$@" "\$1"; shift; n=\$((n - 1)); done
  shift
  "$(command -v awk)" "\$@" "$fixture/awk-input.\$\$"
else
  tr -d '\\r' | "$(command -v awk)" "\$@"
fi
SH
  chmod +x "$fixture/awk-bin/awk"
  test "$(printf 'a\r\n' | PATH="$fixture/awk-bin:$PATH" awk '{ print length($0) }')" = 1
  printf 'one\rtwo\r\n' >> "$upgrade/.praukron/commands/praukron-work.md"
  cp "$upgrade/.praukron/commands/praukron-work.md" "$fixture/inner-cr"
  printf '# No newline at the end' >> "$upgrade/AGENTS.md"
  printf '# No newline at the end' >> "$fixture/expected-agents"
  PATH="$fixture/awk-bin:$PATH" "$root/install.sh" existing "$upgrade" --no-link > "$upgrade/output"
  cmp "$fixture/expected-agents" "$upgrade/AGENTS.md"
  cmp "$fixture/inner-cr" "$upgrade/.praukron/commands/praukron-work.md"
  test "$(staged_by "$upgrade/output")" = '  .praukron/commands/praukron-work.md'

  # The Agent skills pointer in an edited block of a CRLF AGENTS.md
  # (T-INSTALL-POINTER-CRLF-01). Adding or removing it leaves every other byte
  # as it was, with either awk, with and without a last newline. The pointer
  # takes the line endings of the block.
  pointer_files() {
    # $1 project, $2 newline|none: edit its block, give AGENTS.md CRLF endings
    # and text around the block, and write beside it what each step must give.
    "$real_python" - "$1" "$2" "$pointer" <<'PY'
import sys
from pathlib import Path
project, ending, pointer = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]).read_bytes()
end = b"<!-- project-praukron:end -->"
text = (project / "AGENTS.md").read_bytes()
assert text.count(end) == 1 and b"\r" not in text and b"\r" not in pointer
text = text.replace(end, b"MY OWN RULE\n" + end) + b"\n# After\n"
before = text.replace(b"\n", b"\r\n")
if ending == "none":
    before = before[:-2]
crlf = pointer.replace(b"\n", b"\r\n")
(project / "AGENTS.md").write_bytes(before)
for name, block in (
    ("before", b""),
    ("with", crlf),
    # A pointer with LF endings, as an awk that keeps CRs wrote it before.
    ("lf", pointer),
    # A pointer a person changed by one CR that ends no line: it is theirs.
    ("own", crlf.replace(b"Upstream text", b"Upstream\r text")),
):
    Path(f"{project}-{name}").write_bytes(before.replace(end, block + end))
assert crlf.count(b"Upstream text") == 1
PY
  }
  pointer_case=0
  for awk_path in "$PATH" "$fixture/awk-bin:$PATH"; do
    for ending in newline none; do
      pointer_case=$((pointer_case + 1))
      upgrade="$fixture/pointer-$pointer_case"
      mkdir "$upgrade"
      printf '# Before\n' > "$upgrade/AGENTS.md"
      "$root/install.sh" existing "$upgrade" --no-link >/dev/null
      pointer_files "$upgrade" "$ending"
      for run in first second; do
        PATH="$awk_path" "$root/install.sh" existing "$upgrade" --no-link --with-wayfinder > "$upgrade/output"
        cmp "$upgrade-with" "$upgrade/AGENTS.md" || {
          echo "adding the pointer changed other bytes of a CRLF AGENTS.md (case $pointer_case, $run run)" >&2; exit 1; }
      done
      PATH="$awk_path" "$root/install.sh" existing "$upgrade" --no-link --without-wayfinder > "$upgrade/output"
      cmp "$upgrade-before" "$upgrade/AGENTS.md" || {
        echo "removing the pointer changed other bytes of a CRLF AGENTS.md (case $pointer_case)" >&2; exit 1; }
      # A block that already holds a pointer gains no second one, and the
      # extension must be installed for its removal to look for the pointer.
      cp "$upgrade-lf" "$upgrade/AGENTS.md"
      PATH="$awk_path" "$root/install.sh" existing "$upgrade" --no-link --with-wayfinder > "$upgrade/output"
      cmp "$upgrade-lf" "$upgrade/AGENTS.md" || {
        echo "a CRLF block with an LF pointer changed when the extension was added (case $pointer_case)" >&2; exit 1; }
      PATH="$awk_path" "$root/install.sh" existing "$upgrade" --no-link --without-wayfinder > "$upgrade/output"
      cmp "$upgrade-before" "$upgrade/AGENTS.md" || {
        echo "a pointer with LF endings stayed in a CRLF AGENTS.md (case $pointer_case)" >&2; exit 1; }
      cp "$upgrade-own" "$upgrade/AGENTS.md"
      for flag in --with-wayfinder --without-wayfinder; do
        PATH="$awk_path" "$root/install.sh" existing "$upgrade" --no-link "$flag" > "$upgrade/output"
        cmp "$upgrade-own" "$upgrade/AGENTS.md" || {
          echo "$flag changed a pointer edited by one CR (case $pointer_case)" >&2; exit 1; }
      done
    done
    # A CRLF block with no record that lacks only the pointer becomes the new
    # block, and nothing is staged.
    upgrade="$fixture/pointer-only-$pointer_case"
    mkdir "$upgrade"
    { cat "$root/AGENTS.md"; printf '# My rules\n'; } > "$upgrade/AGENTS.md"
    endings crlf "$upgrade/AGENTS.md"
    PATH="$awk_path" "$root/install.sh" existing "$upgrade" --no-link --with-wayfinder > "$upgrade/output"
    { awk '/<!-- project-praukron:end -->/ { while ((getline line < src) > 0) print line } { print }' \
      src="$pointer" "$root/AGENTS.md"; printf '# My rules\n'; } > "$upgrade-expected"
    endings crlf "$upgrade-expected"
    cmp "$upgrade-expected" "$upgrade/AGENTS.md" || {
      echo "a CRLF block that lacked only the pointer did not become the new block" >&2; exit 1; }
    test ! -e "$upgrade/.praukron/upgrade/AGENTS.md" || {
      echo "a CRLF block that lacked only the pointer was staged as edited" >&2; exit 1; }
  done

  # A file whose record is out of date. Upgrading the CRLF project from 2.2.4 to
  # 2.3.0 staged what had changed and kept the old checksum; the person then
  # accepted the staged text, so the files are exactly what 2.3.0 ships.
  release_source 2.2.4 crlf
  upgrade="$fixture/accepted"
  mkdir "$upgrade"
  sh "$fixture/release-2.2.4-crlf/install.sh" new "$upgrade" --no-link >/dev/null
  each_guidance_file lf "$upgrade"
  sh "$fixture/release-2.3.0-lf/install.sh" existing "$upgrade" --no-link > "$upgrade/output"
  staged_by "$upgrade/output" | grep -Fq 'AGENTS.md'
  (cd "$upgrade/.praukron/upgrade" && tar -cf - .) | (cd "$upgrade" && tar -xf -)
  rm -r "$upgrade/.praukron/upgrade"
  cmp "$fixture/release-2.3.0-lf/AGENTS.md" "$upgrade/AGENTS.md"
  cp -R "$upgrade" "$upgrade-older"
  "$root/install.sh" existing "$upgrade" --no-link > "$upgrade/output"
  nothing_staged "$upgrade" "2.3.0, accepted from the staged files"
  # The text of a release that is not the installed one is a person's choice.
  upgrade="$upgrade-older"
  cp "$fixture/release-2.2.4-crlf/templates/chronicle/README.md" "$upgrade/.praukron/chronicle/README.md"
  cp "$fixture/release-1.2.2-crlf/AGENTS.md" "$upgrade/AGENTS.md"
  "$root/install.sh" existing "$upgrade" --no-link > "$upgrade/output"
  cmp "$fixture/release-1.2.2-crlf/AGENTS.md" "$upgrade/AGENTS.md"
  cmp "$root/AGENTS.md" "$upgrade/.praukron/upgrade/AGENTS.md"

  # The table of what older releases installed is the one their tags produce.
  # It is the same on every system, and Windows starts processes slowly.
  if [ "${OS:-}" != Windows_NT ]; then
    "$real_python" "$root/scripts/guidance_sums.py" check
  fi
else
  echo 'installer smoke: no Git checkout, the upgrade from older releases was not tested' >&2
fi

echo 'installer smoke: pass'
