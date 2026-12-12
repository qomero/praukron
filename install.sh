#!/bin/sh
set -eu

mode=existing
target=.
target_set=0
link=1
ref=
allow_downgrade=${PRAUKRON_ALLOW_DOWNGRADE:-${PROKRON_ALLOW_DOWNGRADE:-0}}
# The Wayfinder extension is installed only on request: `with` adds it, `without`
# removes it, and an installation that has it keeps it on upgrade.
wayfinder=
upgraded=
staged=
own_skills=

# Everything Praukron installs lives in one directory (ADR-024). The only paths
# written outside it are the ones an agent host reads by fixed address, and the
# launcher described below, which goes on the reader's machine (ADR-027).
home=.praukron
chronicle="$home/chronicle"
commands="$home/commands"
runtime="$home/runtime"

# `existing` is the mode almost everyone wants, so installing takes no
# arguments. Both modes stay available, and either may name a target.
while [ $# -gt 0 ]; do
  case $1 in
    new|existing) mode=$1 ;;
    --no-link) link=0 ;;
    --allow-downgrade) allow_downgrade=1 ;;
    --with-wayfinder|--without-wayfinder)
      [ -z "$wayfinder" ] || [ "$wayfinder" = "${1#--}" ] || { echo "Choose one of --with-wayfinder and --without-wayfinder" >&2; exit 2; }
      wayfinder=${1#--}
      ;;
    --ref)
      [ $# -ge 2 ] && [ -n "$2" ] || { echo "--ref needs a tag or branch" >&2; exit 2; }
      ref=$2
      shift
      ;;
    --ref=*) ref=${1#--ref=} ;;
    -h|--help)
      echo "Usage: install.sh [new|existing] [target-directory] [--no-link] [--ref <tag|branch>] [--allow-downgrade] [--with-wayfinder|--without-wayfinder]"
      exit 0
      ;;
    -*)
      echo "Unknown option: $1" >&2
      echo "Usage: install.sh [new|existing] [target-directory] [--no-link] [--ref <tag|branch>] [--allow-downgrade] [--with-wayfinder|--without-wayfinder]" >&2
      exit 2
      ;;
    *)
      # One target, and it must be a directory. Anything else is a typo for a
      # mode, and silently installing somewhere unintended is the worst answer.
      if [ "$target_set" -eq 1 ]; then
        echo "Unexpected argument: $1" >&2
        echo "Usage: install.sh [new|existing] [target-directory] [--no-link] [--ref <tag|branch>] [--allow-downgrade] [--with-wayfinder|--without-wayfinder]" >&2
        exit 2
      fi
      target=$1
      target_set=1
      ;;
  esac
  shift
done

if [ ! -d "$target" ]; then
  echo "Target directory does not exist: $target" >&2
  exit 2
fi

target=$(CDPATH= cd "$target" && pwd)
source_dir=
temp_dir=

for file in AGENTS.md CLAUDE.md; do
  if [ -L "$target/$file" ] || { [ -e "$target/$file" ] && [ ! -f "$target/$file" ]; }; then
    echo "Cannot install: $target/$file is not a regular file" >&2
    exit 1
  fi
done

# Run as `sh E:\path\install.sh` from Windows, $0 holds backslashes only; read
# them as slashes so a checkout is still recognised instead of downloading.
script=$(printf '%s' "$0" | tr '\\' '/')
case $script in
  */*)
    candidate=$(CDPATH= cd "$(dirname "$script")" && pwd)
    if [ -f "$candidate/templates/chronicle/README.md" ]; then
      source_dir=$candidate
    fi
    ;;
esac

cleanup() {
  if [ -n "$temp_dir" ]; then
    rm -rf "$temp_dir"
  fi
}
trap cleanup EXIT HUP INT TERM

if [ -n "$source_dir" ] && [ -n "$ref" ]; then
  echo "--ref applies only when the installer downloads Praukron; this one runs from $source_dir" >&2
  exit 2
fi

# The default is the latest published release, not `main`, so two people who
# install on different days get the same runtime (ADR-040).
use_gh=0
if [ -z "$source_dir" ] && command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
  use_gh=1
fi
downloaded=0
if [ -z "$source_dir" ]; then
  temp_dir=$(mktemp -d "${TMPDIR:-/tmp}/praukron.XXXXXX")
  command -v tar >/dev/null 2>&1 || { echo "tar is required" >&2; exit 1; }
  if [ "$use_gh" -eq 0 ]; then
    command -v curl >/dev/null 2>&1 || { echo "curl is required" >&2; exit 1; }
  fi
  if [ -z "$ref" ]; then
    if [ "$use_gh" -eq 1 ]; then
      ref=$(gh api repos/qomero/praukron/releases/latest --jq .tag_name 2>/dev/null || true)
    else
      latest=$(curl -fsSLI -o /dev/null -w '%{url_effective}' \
        https://github.com/qomero/praukron/releases/latest 2>/dev/null || true)
      case $latest in */releases/tag/*) ref=${latest##*/} ;; esac
    fi
    if [ -z "$ref" ]; then
      echo "No published release was found; installing main." >&2
      ref=main
    fi
  fi
  if [ "$use_gh" -eq 1 ]; then
    gh api "repos/qomero/praukron/tarball/$ref" > "$temp_dir/praukron.tar.gz"
  else
    curl -fsSL "https://github.com/qomero/praukron/archive/$ref.tar.gz" \
      -o "$temp_dir/praukron.tar.gz"
  fi
  mkdir "$temp_dir/source"
  tar -xzf "$temp_dir/praukron.tar.gz" -C "$temp_dir/source"
  set -- "$temp_dir/source"/*
  source_dir=$1
  downloaded=1
fi

if [ ! -f "$source_dir/templates/chronicle/README.md" ]; then
  echo "Downloaded Praukron source is incomplete" >&2
  exit 1
fi
if [ ! -f "$source_dir/src/praukron/cli.py" ]; then
  echo "This revision predates the Praukron rename. Choose a Praukron revision with --ref; historical Prokron releases keep their original installer." >&2
  exit 1
fi

# An older runtime replacing a newer one silently loses whatever the newer one
# understood, so it takes an explicit flag (ADR-040).
version_older() {
  # True when $1 sorts strictly before $2 as a dotted version.
  [ "$1" != "$2" ] || return 1
  lowest=$(printf '%s\n%s\n' "$1" "$2" | sort -t. -k1,1n -k2,2n -k3,3n | head -n 1)
  [ "$lowest" = "$1" ]
}
incoming=$(cat "$source_dir/VERSION" 2>/dev/null || echo 0)
# Existing Prokron installations have one authority directory. Move it only
# after preflight, and retain an alias so edited guidance and old launchers work.
rename_install=0
if [ -L "$target/.prokron" ]; then
  # The alias is ours when it resolves to this installation: a relative symlink,
  # or on Windows a junction, whose link text is absolute.
  if [ ! -d "$target/.praukron" ] || [ -L "$target/.praukron" ] ||
    [ "$(CDPATH= cd "$target/.prokron" 2>/dev/null && pwd -P)" != "$(CDPATH= cd "$target/.praukron" && pwd -P)" ]; then
    echo "Cannot upgrade linked Prokron installation: $target/.prokron" >&2
    exit 1
  fi
elif [ -d "$target/.prokron/chronicle" ] || [ -d "$target/.prokron/runtime" ]; then
  if [ -e "$target/.praukron" ] || [ -L "$target/.praukron" ]; then
    echo "Cannot upgrade: both .prokron and .praukron exist; reconcile them first." >&2
    exit 1
  fi
  rename_install=1
fi
present=$(cat "$target/.praukron/runtime/VERSION" 2>/dev/null || true)
if [ "$rename_install" -eq 1 ]; then
  present=$(cat "$target/.prokron/runtime/VERSION" 2>/dev/null || true)
fi
if [ -n "$present" ] && version_older "$incoming" "$present" && [ "$allow_downgrade" != 1 ]; then
  echo "Refusing to install praukron $incoming over the newer $present already in $target." >&2
  echo "Pass --allow-downgrade if that is intended." >&2
  exit 1
fi

# A downloaded release installs itself, exactly as it shipped: its own
# installer knows its own files (ADR-040).
if [ "$downloaded" -eq 1 ]; then
  printf 'Installing praukron %s (%s)\n' "$incoming" "$ref"
  set -- "$mode" "$target"
  [ "$link" -eq 1 ] || set -- "$@" --no-link
  [ -z "$wayfinder" ] || set -- "$@" "--$wayfinder"
  status=0
  PRAUKRON_ALLOW_DOWNGRADE=$allow_downgrade sh "$source_dir/install.sh" "$@" || status=$?
  exit "$status"
fi

# Installing into the checkout the installer runs from makes some sources and
# targets the same file; copying a file onto itself fails, so skip that copy.
same_file() {
  [ -e "$1" ] && [ -e "$2" ] &&
    [ "$(CDPATH= cd "$(dirname "$1")" && pwd -P)/$(basename "$1")" = \
      "$(CDPATH= cd "$(dirname "$2")" && pwd -P)/$(basename "$2")" ]
}

copy_file() {
  same_file "$1" "$2" || cp "$1" "$2"
}

copy_new() {
  source_file=$1
  target_file=$2
  if [ -L "$target_file" ] || { [ -e "$target_file" ] && [ ! -f "$target_file" ]; }; then
    echo "Cannot install: $target_file is not a regular file" >&2
    exit 1
  elif [ ! -e "$target_file" ]; then
    mkdir -p "$(dirname "$target_file")"
    cp "$source_file" "$target_file"
  fi
}

# Guidance is what Praukron tells people and agents to do. The runtime is
# replaced on every install, so guidance must keep up with it — without ever
# overwriting what a person edited (ADR-040). The previous install recorded a
# checksum of each guidance file it wrote; a file that still matches was never
# touched and is replaced, and one that differs is kept and the new version is
# staged beside it for review.
#
# Git may check a file out with other line endings than the installer wrote:
# a Windows checkout of a release before 4.6.0 held CRLF, so its installer
# recorded CRLF text that other checkouts hold as LF. Line endings alone are
# therefore not an edit.
manifest="$target/$runtime/GUIDANCE"
previous=
previous_manifest=$manifest
if [ "$rename_install" -eq 1 ]; then
  previous_manifest="$target/.prokron/runtime/GUIDANCE"
fi
if [ -f "$previous_manifest" ] && [ ! -L "$previous_manifest" ]; then
  previous=$(tr -d '\r' < "$previous_manifest")
fi
recorded=
# What each release up to 4.7.0 installed, written by scripts/guidance_sums.py.
# Those releases kept the old checksum of a file whose staged version a person
# then accepted, so their record alone cannot show that it is unedited.
releases="$source_dir/templates/guidance-releases.txt"
present=$(printf '%s' "$present" | tr -d '\r')

digest() {
  cksum | awk '{ print $1 "-" $2 }'
}

sum_of() {
  digest < "$1"
}

to_crlf() {
  # Standard input with CRLF line endings. Its own CRs all end a line, and it
  # holds no \001.
  tr -d '\r' | LC_ALL=C awk '{ print $0 "\001" }' | tr '\001' '\r'
}

lf_sum() {
  # The checksum of $1 with LF line endings. Fails unless its CRs are all part
  # of a CRLF ending and it is text that awk copies exactly (no NUL, a newline
  # at the end): the two checksums then differ, and nothing is proven. awk gets
  # each CR as \001, because awk in Git for Windows drops a CR as it reads.
  as_lf=$(tr '\r' '\001' < "$1" | LC_ALL=C awk '{ sub(/\001$/, ""); print }' | digest)
  [ "$as_lf" = "$(tr -d '\r' < "$1" | digest)" ] && printf '%s' "$as_lf"
}

same_text() {
  # True when the two files are equal, or differ only by line endings.
  if cmp -s "$1" "$2"; then return 0; fi
  one=$(lf_sum "$1") && two=$(lf_sum "$2") && [ "$one" = "$two" ]
}

previous_sum() {
  # What the installer last wrote at this key. A line with a third field is a
  # version it only staged.
  old_key=$(printf '%s' "$1" | sed 's/praukron/prokron/g')
  printf '%s\n' "$previous" | awk -v key="$1" -v old="$old_key" \
    '($2 == key || $2 == old) && NF == 2 { print $1; exit }'
}

known_sums() {
  # Every text at this key that is Praukron's own: what the installer last
  # wrote, what it last staged, and what the installed release shipped. An
  # installation with no record proves nothing (ADR-040).
  [ -n "$previous" ] || return 0
  old_key=$(printf '%s' "$1" | sed 's/praukron/prokron/g')
  printf '%s\n' "$previous" | awk -v key="$1" -v old="$old_key" '$2 == key || $2 == old { print $1 }'
  if [ -n "$present" ] && [ -f "$releases" ]; then
    awk -v key="$1" -v old="$old_key" -v release="$present" '
      $2 == key || $2 == old { for (i = 3; i <= NF; i++) if ($i == release) print $1 }
    ' "$releases"
  fi
}

unedited() {
  # $1 file, $2 key: true only when the file is proven to be text Praukron
  # wrote, as it is or with other line endings.
  known=$(known_sums "$2")
  [ -n "$known" ] || return 1
  forms=$(sum_of "$1")
  if as_lf=$(lf_sum "$1"); then
    as_crlf=$(to_crlf < "$1" | digest)
    forms="$forms $as_lf $as_crlf"
  fi
  for sum in $known; do
    case " $forms " in *" $sum "*) return 0 ;; esac
  done
  return 1
}

record() {
  recorded="$recorded$1 $2
"
}

stage() {
  # $1 source, $2 file to keep, $3 key: the new version goes to the file's
  # path under upgrade/. Its checksum is recorded as staged, so a person who
  # accepts it whole has an unedited file at the next upgrade.
  mkdir -p "$(dirname "$target/$home/upgrade/$2")"
  cp "$1" "$target/$home/upgrade/$2"
  staged="$staged  $2
"
  was=$(previous_sum "$3")
  [ -z "$was" ] || record "$was" "$3"
  record "$(sum_of "$1")" "$3 staged"
}

install_guidance() {
  source_file=$1
  key=$2
  target_file="$target/$key"
  if [ -L "$target_file" ] || { [ -e "$target_file" ] && [ ! -f "$target_file" ]; }; then
    echo "Cannot install: $target_file is not a regular file" >&2
    exit 1
  elif [ ! -e "$target_file" ]; then
    mkdir -p "$(dirname "$target_file")"
    cp "$source_file" "$target_file"
    record "$(sum_of "$source_file")" "$key"
  elif same_text "$source_file" "$target_file"; then
    record "$(sum_of "$source_file")" "$key"
  elif unedited "$target_file" "$key"; then
    cp "$source_file" "$target_file"
    record "$(sum_of "$source_file")" "$key"
    upgraded="$upgraded  $key
"
  else
    stage "$source_file" "$key" "$key"
  fi
}

# The Wayfinder extension: three upstream skills, byte for byte, with
# Praukron's tracker document, upstream's licence and the record of the import.
# Each path is a guidance key, so an edited copy is kept on upgrade. Each
# SKILL.md is installed twice: under .agents/skills/ for hosts that read that
# directory, and under .claude/skills/, where Claude Code reads skills.
wayfinder_keys=".agents/skills/wayfinder/SKILL.md .agents/skills/wayfinder/agents/openai.yaml
.agents/skills/grilling/SKILL.md .agents/skills/grilling/agents/openai.yaml
.agents/skills/research/SKILL.md .agents/skills/research/agents/openai.yaml
.claude/skills/wayfinder/SKILL.md .claude/skills/grilling/SKILL.md .claude/skills/research/SKILL.md
$home/wayfinder/LICENSE $home/wayfinder/UPSTREAM.md $home/wayfinder/TRACKER.md"
wayfinder_dirs=".agents/skills/wayfinder/agents .agents/skills/wayfinder .agents/skills/grilling/agents
.agents/skills/grilling .agents/skills/research/agents .agents/skills/research
.claude/skills/wayfinder .claude/skills/grilling .claude/skills/research $home/wayfinder"
wayfinder_source() {
  case $1 in
    .agents/skills/wayfinder/*) printf '%s' "$source_dir/vendor/wayfinder/skills/engineering/wayfinder/${1#.agents/skills/wayfinder/}" ;;
    .agents/skills/grilling/*) printf '%s' "$source_dir/vendor/wayfinder/skills/productivity/grilling/${1#.agents/skills/grilling/}" ;;
    .agents/skills/research/*) printf '%s' "$source_dir/vendor/wayfinder/skills/engineering/research/${1#.agents/skills/research/}" ;;
    .claude/skills/wayfinder/*) printf '%s' "$source_dir/vendor/wayfinder/skills/engineering/wayfinder/${1#.claude/skills/wayfinder/}" ;;
    .claude/skills/grilling/*) printf '%s' "$source_dir/vendor/wayfinder/skills/productivity/grilling/${1#.claude/skills/grilling/}" ;;
    .claude/skills/research/*) printf '%s' "$source_dir/vendor/wayfinder/skills/engineering/research/${1#.claude/skills/research/}" ;;
    */TRACKER.md) printf '%s' "$source_dir/templates/wayfinder/TRACKER.md" ;;
    *) printf '%s' "$source_dir/vendor/wayfinder/${1##*/}" ;;
  esac
}
wayfinder_was=$(previous_sum "$home/wayfinder/TRACKER.md")
if [ -z "$wayfinder" ] && [ -n "$wayfinder_was" ]; then
  wayfinder=with-wayfinder
elif [ "$wayfinder" = without-wayfinder ] && [ -z "$wayfinder_was" ]; then
  wayfinder=
fi
if [ "$wayfinder" = without-wayfinder ]; then
  # Remove only what this installer wrote and nobody changed since; refuse
  # before writing anything when a copy was edited.
  edited=
  for key in $wayfinder_keys; do
    was=$(previous_sum "$key")
    if [ -n "$was" ] && { [ -L "$target/$key" ] || { [ -e "$target/$key" ] && { [ ! -f "$target/$key" ] || ! unedited "$target/$key" "$key"; }; }; }; then
      edited="$edited  $key
"
    fi
  done
  if [ -n "$edited" ]; then
    printf 'Cannot remove the Wayfinder extension; these files were edited:\n%s' "$edited" >&2
    printf 'Delete or restore them, then run the installer again. Nothing was changed.\n' >&2
    exit 1
  fi
elif [ "$wayfinder" = with-wayfinder ]; then
  for path in .claude/skills $wayfinder_dirs; do
    if [ -L "$target/$path" ] || { [ -e "$target/$path" ] && [ ! -d "$target/$path" ]; }; then
      echo "Cannot install into linked or non-directory path: $target/$path" >&2
      exit 1
    fi
  done
fi

for path in "$home" "$chronicle" "$chronicle/ADR" "$commands" "$runtime" \
  "$runtime/praukron" .claude .claude/commands .opencode .opencode/commands \
  .agents .agents/skills .agents/skills/praukron; do
  if [ -L "$target/$path" ] || { [ -e "$target/$path" ] && [ ! -d "$target/$path" ]; }; then
    echo "Cannot install into linked or non-directory path: $target/$path" >&2
    exit 1
  fi
done
if [ -L "$target/.prokron" ] && { [ -L "$target/$home/prokron" ] || { [ -e "$target/$home/prokron" ] && [ ! -f "$target/$home/prokron" ]; }; }; then
  echo "Cannot upgrade non-regular compatibility entry point." >&2
  exit 1
fi
if [ "$rename_install" -eq 1 ]; then
  # Check the source before moving it, including dangling links, and refuse
  # anything the ordinary installation preflight would refuse.
  for path in .prokron .prokron/chronicle .prokron/chronicle/ADR \
    .prokron/commands .prokron/runtime .prokron/runtime/praukron; do
    if [ -L "$target/$path" ] || { [ -e "$target/$path" ] && [ ! -d "$target/$path" ]; }; then
      echo "Cannot upgrade linked or non-directory path: $target/$path" >&2
      exit 1
    fi
  done
  for file in THESIS PHASES MODULES TASKS ACCEPTANCE INTENT HANDOFF JOURNAL TRACE COORDINATION TECH_DEBT ASSUMPTIONS RESPONSES README; do
    path="$target/.prokron/chronicle/$file.md"
    if [ -L "$path" ] || { [ -e "$path" ] && [ ! -f "$path" ]; }; then
      echo "Cannot upgrade non-regular record: $path" >&2
      exit 1
    fi
  done
  if [ -L "$target/.prokron/prokron" ] || { [ -e "$target/.prokron/prokron" ] && [ ! -f "$target/.prokron/prokron" ]; }; then
    echo "Cannot upgrade non-regular entry point." >&2
    exit 1
  fi
  mv "$target/.prokron" "$target/.praukron"
  # Without the symlink privilege, Git Bash's `ln -s` copies the directory,
  # which would leave two chronicles. Make it fail instead, and fall back to a
  # junction, which Windows allows without privilege.
  if ! MSYS=winsymlinks:nativestrict ln -s .praukron "$target/.prokron" 2>/dev/null; then
    if ! { command -v cmd >/dev/null 2>&1 &&
      (CDPATH= cd "$target" && cmd //c "mklink /J .prokron .praukron" >/dev/null 2>&1); }; then
      echo "Could not create the .prokron alias; paths under .prokron/ no longer resolve." >&2
    fi
  fi
  printf 'Moved the Prokron installation to .praukron; historical paths remain available through an alias.\n'
fi
had_chronicle=0
[ ! -d "$target/$chronicle" ] || had_chronicle=1
# Records are the project's own: a template is only ever a starting point.
for file in THESIS PHASES MODULES TASKS ACCEPTANCE INTENT HANDOFF JOURNAL TRACE COORDINATION CODE TECH_DEBT ASSUMPTIONS RESPONSES; do
  copy_new "$source_dir/templates/chronicle/$file.md" "$target/$chronicle/$file.md"
done
# What the owner grants agents: installed when absent, never replaced.
copy_new "$source_dir/templates/chronicle/AUTHORITY.md" "$target/$chronicle/AUTHORITY.md"
# The project's own architecture layers, optional: a new chronicle gets the
# template, which records no layer; an upgrade never adds or replaces it.
if [ "$had_chronicle" -eq 0 ]; then
  copy_new "$source_dir/templates/chronicle/LAYERS.md" "$target/$chronicle/LAYERS.md"
fi
copy_new "$source_dir/templates/chronicle/ADR/README.md" "$target/$chronicle/ADR/README.md"
install_guidance "$source_dir/templates/chronicle/README.md" "$chronicle/README.md"

# A workflow installed under a name it no longer has. The old file goes when
# the previous install recorded it and nobody edited it since; otherwise it is
# kept, and the file that replaces it is staged beside it like any other
# edited guidance.
retire_guidance() {
  # $1 source of the replacing file, $2 the old key, $3 the new key.
  key=$2
  target_file="$target/$key"
  [ -e "$target_file" ] || [ -L "$target_file" ] || return 0
  if [ -f "$target_file" ] && [ ! -L "$target_file" ] && unedited "$target_file" "$key"; then
    rm -f "$target_file"
    upgraded="$upgraded  $key, replaced by $3
"
  else
    stage "$1" "$key" "$key"
  fi
}

# The workflows are named pkr-<name>; releases up to 4.3.0 installed them as
# praukron-<name>.
for command in init work decide checkpoint resume coordinate baseline dashboard help; do
  install_guidance "$source_dir/.praukron/commands/pkr-$command.md" \
    "$commands/pkr-$command.md"
  install_guidance "$source_dir/.claude/commands/pkr-$command.md" \
    ".claude/commands/pkr-$command.md"
  install_guidance "$source_dir/.opencode/commands/pkr-$command.md" \
    ".opencode/commands/pkr-$command.md"
  for dir in "$commands" .claude/commands .opencode/commands; do
    retire_guidance "$source_dir/$dir/pkr-$command.md" "$dir/praukron-$command.md" \
      "$dir/pkr-$command.md"
  done
done
install_guidance "$source_dir/.agents/skills/praukron/SKILL.md" \
  ".agents/skills/praukron/SKILL.md"
if [ "$wayfinder" = with-wayfinder ]; then
  for key in $wayfinder_keys; do
    case $key in
      .claude/skills/*)
        # A skill of the same name that this installer never wrote is the
        # project's own: keep it, stage the extension's copy, and say so.
        if [ -f "$target/$key" ] && [ ! -L "$target/$key" ] && [ -z "$(previous_sum "$key")" ] &&
          ! cmp -s "$(wayfinder_source "$key")" "$target/$key"; then
          mkdir -p "$(dirname "$target/$home/upgrade/$key")"
          cp "$(wayfinder_source "$key")" "$target/$home/upgrade/$key"
          own_skills="$own_skills  $key
"
          continue
        fi
        ;;
    esac
    install_guidance "$(wayfinder_source "$key")" "$key"
  done
elif [ "$wayfinder" = without-wayfinder ]; then
  for key in $wayfinder_keys; do
    [ -z "$(previous_sum "$key")" ] || [ ! -f "$target/$key" ] || rm -f "$target/$key"
  done
  for path in $wayfinder_dirs; do
    rmdir "$target/$path" 2>/dev/null || true
  done
fi

# The runtime is code, not a record: replace it on every install so a repository
# never runs a stale compiler against a current chronicle.
mkdir -p "$target/$runtime/praukron"
for module in __init__ layout model parse domain freeze layers validate analytics views index chronicle_index compile snapshot migrate \
  mermaid drawings mission review i18n view3d shell dashboard retrieve recall refs codegraph engine codemap search sources impact codepack overlap why preflight authority respond mutate journal task symbols scope scope_compare task_update module_update contract criterion acr ref batch archive archive_recovery handoff serve cli; do
  copy_file "$source_dir/src/praukron/$module.py" "$target/$runtime/praukron/$module.py"
done
copy_file "$source_dir/VERSION" "$target/$runtime/VERSION"
copy_file "$source_dir/.praukron/praukron" "$target/$home/praukron"
chmod +x "$target/$home/praukron"
# Windows cannot run the POSIX entry above; PowerShell and cmd find this one
# beside it. It ships on every platform, so a repository shared between
# systems works on each.
copy_file "$source_dir/.praukron/praukron.cmd" "$target/$home/praukron.cmd"
if [ -L "$target/.prokron" ]; then
  # Compatibility entry: old launchers run the current runtime on the same
  # records, rather than continuing to run an obsolete copy.
  cat > "$target/$home/prokron" <<'COMPAT'
#!/bin/sh
exec "$(dirname "$0")/praukron" "$@"
COMPAT
  chmod +x "$target/$home/prokron"
fi

# A path is not a command. The launcher below goes on the reader's PATH so the
# command is `praukron`; it holds no logic of its own, walking up to the nearest
# project and running that project's runtime, so two repositories on different
# releases each keep their own (ADR-027).
#
# It creates no directory, edits no shell configuration, and never replaces a
# `praukron` it did not write. On Windows (Git Bash, MSYS, Cygwin) a
# `praukron.cmd` goes beside it, because PowerShell and cmd cannot run a POSIX
# script and pick the .cmd file instead.
windows=0
case $(uname -s 2>/dev/null || true) in MINGW*|MSYS*|CYGWIN*) windows=1 ;; esac
linked=
if [ "$link" -eq 1 ]; then
  for dir in "${HOME:-}/.local/bin" "${HOME:-}/bin" /usr/local/bin; do
    [ -n "$dir" ] && [ -d "$dir" ] && [ -w "$dir" ] || continue
    case ":${PATH:-}:" in *":$dir:"*) ;; *) continue ;; esac
    if [ -e "$dir/praukron" ] && ! grep -q 'praukron-launcher' "$dir/praukron" 2>/dev/null; then
      continue
    fi
    if [ "$windows" -eq 1 ] && [ -e "$dir/praukron.cmd" ] \
        && ! grep -q 'praukron-launcher' "$dir/praukron.cmd" 2>/dev/null; then
      continue
    fi
    cat > "$dir/praukron" <<'LAUNCHER'
#!/bin/sh
# praukron-launcher: run the nearest project's own copy of Praukron.
set -eu
dir=$(pwd -P)
while :; do
  if [ -x "$dir/.praukron/praukron" ]; then
    exec "$dir/.praukron/praukron" "$@"
  fi
  [ "$dir" != "/" ] || break
  dir=$(dirname "$dir")
done
echo "No .praukron/ in $(pwd) or any parent directory." >&2
echo "Install Praukron in this project with:" >&2
echo "  curl -fsSL https://raw.githubusercontent.com/qomero/praukron/main/install.sh | sh" >&2
exit 2
LAUNCHER
    chmod +x "$dir/praukron"
    if [ "$windows" -eq 1 ]; then
      # Batch files want CRLF line endings.
      awk '{ printf "%s\r\n", $0 }' > "$dir/praukron.cmd" <<'LAUNCHER'
@echo off
rem praukron-launcher: run the nearest project's own copy of Praukron.
setlocal
set "dir=%CD%"
:up
if exist "%dir%\.praukron\praukron.cmd" goto project
if exist "%dir%\.praukron\praukron" goto python
for %%D in ("%dir%\..") do set "parent=%%~fD"
if /i "%parent%"=="%dir%" goto none
set "dir=%parent%"
goto up
:project
call "%dir%\.praukron\praukron.cmd" %*
exit /b %errorlevel%
:python
rem Installations before 1.2.2 have no Windows entry of their own.
for %%P in ("py -3" python3 python) do (
  %%~P -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1 && (
    set "python=%%~P"
    goto run
  )
)
>&2 echo Praukron needs Python 3.9 or newer on PATH as py, python3 or python.
exit /b 127
:run
%python% "%dir%\.praukron\praukron" %*
exit /b %errorlevel%
:none
>&2 echo No .praukron\ in %CD% or any parent directory.
>&2 echo Install Praukron in this project from Git Bash with:
>&2 echo   curl -fsSL https://raw.githubusercontent.com/qomero/praukron/main/install.sh ^| sh
exit /b 2
LAUNCHER
    fi
    linked=$dir
    break
  done
fi

# Generated views are neither records nor guidance: they are reproducible from
# the chronicle, so an upgrade refreshes them rather than leaving a current
# runtime beside a page the previous release wrote (ADR-031). Only when the
# installation already has views and the chronicle holds work — never on a
# fresh install, where compiled state still appears only after compiling.
refreshed=
if [ -d "$target/$home/compiled" ] && grep -q '^## T-' "$target/$chronicle/TASKS.md" 2>/dev/null; then
  if refresh_errors=$(
    cd "$target" \
      && "$home/praukron" compile 2>&1 >/dev/null \
      && "$home/praukron" graph 2>&1 >/dev/null \
      && "$home/praukron" dashboard 2>&1 >/dev/null
  ); then
    refreshed=done
  else
    # A downgrade leaves views a newer release wrote; this runtime refuses to
    # overwrite them without --force, and validate has nothing to report.
    case $refresh_errors in
      *"Refusing to overwrite views written by praukron"*) refreshed=newer ;;
      *) refreshed=failed ;;
    esac
  fi
fi

# A Praukron block shares a file with the project's own rules: AGENTS.md for
# every agent, CLAUDE.md for Claude Code. Only the text between the markers is
# ever compared or replaced; everything around it is left exactly as it was.
block_lines() {
  # $1 file, $2 start marker, $3 end marker: the numbers of the first and last
  # line of the first block; status 3 when it has no end marker.
  awk -v s="$2" -v e="$3" '
    index($0, s) && !start { start = NR }
    start && !end && index($0, e) { end = NR }
    END { if (!end) exit 3; print start, end }
  ' "$1"
}

extract_block() {
  # $1 file, $2 start marker, $3 end marker: the first block, markers included
  # and ended by a newline; status 3 when it has no end marker. awk only finds
  # the lines: in Git for Windows it would drop the CRs it copies.
  lines=$(block_lines "$1" "$2" "$3") || return 3
  tail -n "+${lines% *}" "$1" | head -n $((${lines#* } - ${lines% *} + 1))
  if [ "$(wc -l < "$1")" -lt "${lines#* }" ]; then printf '\n'; fi
}

as_block() {
  # $1 file, $2 the first line of its block: standard input, in the line
  # endings of that line.
  if [ "$(tail -n "+$2" "$1" | head -n 1 | tr -dc '\r' | wc -c)" -gt 0 ]; then
    to_crlf
  else
    tr -d '\r'
  fi
}

replace_block() {
  # $1 file, $2 start marker, $3 end marker, $4 new block: the file with the
  # new block, in the line endings of the old one, in place of its first block.
  # Every byte around the block is copied as it is.
  lines=$(block_lines "$1" "$2" "$3") || return 3
  first=${lines% *}
  last=${lines#* }
  if [ "$first" -gt 1 ]; then head -n $((first - 1)) "$1"; fi
  as_block "$1" "$first" < "$4"
  tail -n "+$((last + 1))" "$1"
}

# The Agent skills pointer of the Wayfinder extension. In a kept, edited block,
# `insert` adds it, in the line endings of the block, just before the end
# marker when the block has no `## Agent skills` line, and `remove` deletes its
# lines only when they equal the shipped pointer byte for byte, with LF or with
# CRLF endings. Status 0 only when the file changed.
pointer="$source_dir/templates/wayfinder/agent-skills.md"
pointer_action=
edit_pointer() {
  # $1 file, $2 start marker, $3 end marker. As in replace_block, awk only
  # finds the lines, and every byte around the pointer is copied as it is.
  [ -n "$pointer_action" ] && [ -s "$pointer" ] || return 1
  lines=$(block_lines "$1" "$2" "$3") || return 1
  first=${lines% *}
  last=${lines#* }
  if [ "$pointer_action" = insert ]; then
    awk -v first="$first" -v last="$last" '
      NR >= first && NR < last && ($0 == "## Agent skills" || $0 == "## Agent skills\r") { exit 1 }
    ' "$1" || return 1
    {
      if [ "$last" -gt 1 ]; then head -n $((last - 1)) "$1"; fi
      as_block "$1" "$first" < "$pointer"
      tail -n "+$last" "$1"
    } > "$1.praukron-new"
  else
    # awk names the places where the lines of the pointer stand, whatever
    # their CRs; cmp then decides on the bytes.
    count=$(awk 'END { print NR }' "$pointer")
    at=
    for line in $(awk -v first="$first" -v last="$last" -v src="$pointer" '
      BEGIN { while ((getline text < src) > 0) { gsub(/\r/, "", text); p[++n] = text } }
      NR > first && NR < last { gsub(/\r/, ""); l[NR] = $0 }
      END {
        for (i = first + 1; i + n <= last; i++) {
          same = 1
          for (j = 1; j <= n && same; j++) if (l[i + j - 1] != p[j]) same = 0
          if (same) print i
        }
      }
    ' "$1"); do
      tail -n "+$line" "$1" | head -n "$count" > "$1.praukron-new"
      if tr -d '\r' < "$pointer" | cmp -s - "$1.praukron-new" ||
        to_crlf < "$pointer" | cmp -s - "$1.praukron-new"; then
        at=$line
        break
      fi
    done
    [ -n "$at" ] || { rm -f "$1.praukron-new"; return 1; }
    { head -n $((at - 1)) "$1"; tail -n "+$((at + count))" "$1"; } > "$1.praukron-new"
  fi
  cat "$1.praukron-new" > "$1"
  rm -f "$1.praukron-new"
}

install_block() {
  # $1 file (relative), $2 source block, $3 start marker, $4 end marker,
  # $5 manifest key, $6 label for the output.
  file="$target/$1"
  # Retain the legacy marker and manifest key when upgrading an existing
  # block. Unmodified blocks can be replaced. An edited block is kept and the
  # new one staged; only the Agent skills pointer ($pointer, $pointer_action)
  # is added to or removed from it, and every other line stays byte-exact.
  start_marker=$3
  end_marker=$4
  old_start=$(printf '%s' "$3" | sed 's/praukron/prokron/g')
  if [ -f "$file" ] && ! grep -Fq "$3" "$file" && grep -Fq "$old_start" "$file"; then
    start_marker=$old_start
    end_marker=$(printf '%s' "$4" | sed 's/praukron/prokron/g')
  fi
  set -- "$1" "$2" "$start_marker" "$end_marker" "$5" "$6"
  if [ ! -f "$file" ]; then
    cp "$2" "$file"
    record "$(sum_of "$2")" "$5"
  elif ! grep -Fq "$3" "$file"; then
    printf '\n' >> "$file"
    cat "$2" >> "$file"
    record "$(sum_of "$2")" "$5"
  else
    block="$target/$runtime/block.tmp"
    extract_block "$file" "$3" "$4" > "$block" && complete=1 || complete=0
    if [ "$complete" -eq 1 ] && same_text "$2" "$block"; then
      record "$(sum_of "$2")" "$5"
    else
      if [ "$complete" -eq 1 ] && unedited "$block" "$5"; then
        replace_block "$file" "$3" "$4" "$2" > "$file.praukron-new"
        cat "$file.praukron-new" > "$file"
        rm -f "$file.praukron-new"
        record "$(sum_of "$2")" "$5"
        upgraded="$upgraded  $6
"
      else
        if [ "$complete" -eq 1 ] && edit_pointer "$file" "$3" "$4" &&
          extract_block "$file" "$3" "$4" > "$block" && same_text "$2" "$block"; then
          # The pointer was all that differed: the kept block is now the new one.
          record "$(sum_of "$2")" "$5"
        else
          stage "$2" "$1" "$5"
        fi
      fi
    fi
    rm -f "$block"
  fi
}
if [ "$wayfinder" = with-wayfinder ]; then
  # With the extension, the block also points Wayfinder at its tracker document,
  # unless it already does (installing into the checkout the installer runs from).
  agents_block="$target/$runtime/agents-block.tmp"
  awk -v s='<!-- project-praukron:start -->' -v e='<!-- project-praukron:end -->' \
    -v src="$source_dir/templates/wayfinder/agent-skills.md" '
    index($0, s) { on = 1 }
    on && ($0 == "## Agent skills" || $0 == "## Agent skills\r") { done = 1 }
    index($0, e) && !done { while ((getline line < src) > 0) print line; done = 1 }
    { print }
  ' "$source_dir/AGENTS.md" > "$agents_block"
  pointer_action=insert
  install_block AGENTS.md "$agents_block" '<!-- project-praukron:start -->' \
    '<!-- project-praukron:end -->' 'AGENTS.md#praukron' 'AGENTS.md (Praukron block)'
  rm -f "$agents_block"
else
  [ "$wayfinder" != without-wayfinder ] || pointer_action=remove
  install_block AGENTS.md "$source_dir/AGENTS.md" '<!-- project-praukron:start -->' \
    '<!-- project-praukron:end -->' 'AGENTS.md#praukron' 'AGENTS.md (Praukron block)'
fi
pointer_action=

# Claude Code reads CLAUDE.md, which imports AGENTS.md and carries the
# Claude-specific entry order (ADR-047).
if [ ! -f "$target/CLAUDE.md" ]; then
  printf '@AGENTS.md\n' > "$target/CLAUDE.md"
elif ! tr -d '\r' < "$target/CLAUDE.md" | grep -Fxq '@AGENTS.md'; then
  printf '\n@AGENTS.md\n' >> "$target/CLAUDE.md"
fi
if [ -f "$source_dir/templates/claude/CLAUDE.md" ]; then
  install_block CLAUDE.md "$source_dir/templates/claude/CLAUDE.md" \
    '<!-- project-praukron-claude:start -->' '<!-- project-praukron-claude:end -->' \
    'CLAUDE.md#praukron' 'CLAUDE.md (Praukron block)'
fi
printf '%s' "$recorded" > "$manifest"

# In a Git repository, append-only records merge by union, so two branches
# that each add a journal entry or an ADR do not conflict, and compiled output
# is marked generated (ADR-041). The block is Praukron's; the rest of the file
# is the project's and is left as it was.
if [ -e "$target/.git" ]; then
  attributes="$target/.gitattributes"
  if [ -L "$attributes" ] || { [ -e "$attributes" ] && [ ! -f "$attributes" ]; }; then
    echo "Cannot install: $attributes is not a regular file" >&2
    exit 1
  fi
  block_file="$target/$runtime/gitattributes.tmp"
  cat > "$block_file" <<'ATTRIBUTES'
# praukron:start — maintained by the Praukron installer (ADR-041)
.praukron/chronicle/JOURNAL.md merge=union
.praukron/chronicle/ADR/README.md merge=union
.praukron/compiled/** linguist-generated=true
.praukron/chronicle/INDEX.md linguist-generated=true
.praukron/praukron.cmd -text
# praukron:end
ATTRIBUTES
  if [ ! -f "$attributes" ]; then
    cp "$block_file" "$attributes"
  elif ! grep -Fq '# praukron:start' "$attributes" && ! grep -Fq '# prokron:start' "$attributes"; then
    [ ! -s "$attributes" ] || [ -z "$(tail -c 1 "$attributes")" ] || printf '\n' >> "$attributes"
    cat "$block_file" >> "$attributes"
  else
    awk -v src="$block_file" '
      /^# (praukron|prokron):start/ && !done { while ((getline line < src) > 0) print line; skip = 1; done = 1; next }
      skip { if (/^# (praukron|prokron):end/) skip = 0; next }
      { print }
    ' "$attributes" > "$attributes.praukron-new"
    cat "$attributes.praukron-new" > "$attributes"
    rm -f "$attributes.praukron-new"
  fi
  rm -f "$block_file"
fi


printf 'Praukron installed in %s\n' "$target"
if [ "$wayfinder" = with-wayfinder ]; then
  printf 'Wayfinder extension installed; its tracker document is %s/wayfinder/TRACKER.md\n' "$home"
elif [ "$wayfinder" = without-wayfinder ]; then
  printf 'Wayfinder extension removed; map records stay in the chronicle.\n'
fi
if [ -n "$linked" ]; then
  printf 'The command is `praukron`, linked in %s\n' "$linked"
  if [ "$windows" -eq 1 ]; then
    printf 'PowerShell and cmd run %s\praukron.cmd; if they cannot find it,\n' \
      "$(cygpath -w "$linked" 2>/dev/null || printf '%s' "$linked")"
    printf 'add that folder to your Windows user PATH.\n'
  fi
  printf '\n'
elif [ "$link" -eq 1 ]; then
  printf 'Run it as `%s/praukron`, or put it on your PATH:\n' "$home"
  printf '  alias praukron="%s/praukron"\n\n' "$home"
else
  printf 'Run it as `%s/praukron`.\n\n' "$home"
fi
if grep -q '^## T-' "$target/prokron/TASKS.md" 2>/dev/null; then
  printf 'A v0.2 chronicle was found at prokron/ and the new layout reads %s/.\n' "$chronicle"
  printf 'Your records are intact. Move them with:\n'
  printf '  %s/praukron migrate           # shows what it would do\n' "$home"
  printf '  %s/praukron migrate --apply   # performs it\n\n' "$home"
elif grep -q '^## T-' "$target/.prokron/TASKS.md" 2>/dev/null; then
  printf 'A v0.1 chronicle was found in .prokron/ and the new layout cannot read it.\n'
  printf 'Your records are intact. Move them with:\n'
  printf '  %s/praukron migrate           # shows what it would do\n' "$home"
  printf '  %s/praukron migrate --apply   # performs it, archiving the originals\n\n' "$home"
fi
if [ "$had_chronicle" -eq 1 ]; then
  # Upgrades can introduce validation requirements even without compiled views.
  # Surface every finding (including the owner action for pre-VERIFY tasks),
  # without rewriting records or manufacturing verification on their behalf.
  if validation_output=$(cd "$target" && "$home/praukron" validate --quiet 2>&1); then
    :
  else
    printf 'Upgrade installed; the existing chronicle needs attention:\n%s\n\n' "$validation_output"
  fi
fi
if [ "$refreshed" = done ]; then
  printf 'Generated views were refreshed by the new runtime.\n\n'
elif [ "$refreshed" = failed ]; then
  printf 'Generated views could not be refreshed and are still the previous\n'
  printf 'version'"'"'s. Your records are untouched. Fix what `%s/praukron validate`\n' "$home"
  printf 'reports, then run:\n'
  printf '  %s/praukron compile && %s/praukron graph && %s/praukron dashboard\n\n' "$home" "$home" "$home"
elif [ "$refreshed" = newer ]; then
  printf 'Generated views were not refreshed: a newer release of Praukron wrote\n'
  printf 'them, and this older one does not overwrite them unless forced. Your\n'
  printf 'records are untouched. To rewrite the views with this release, run:\n'
  printf '  %s/praukron compile --force && %s/praukron graph --force && %s/praukron dashboard --force\n\n' "$home" "$home" "$home"
fi
if [ -n "$upgraded" ]; then
  printf 'Guidance upgraded, unedited since the last install:\n%s\n' "$upgraded"
fi
if [ -n "$own_skills" ]; then
  printf 'Skills kept because this installer did not write them; the Wayfinder version is beside each in %s/upgrade/:\n%s\n' "$home" "$own_skills"
fi
if [ -n "$staged" ]; then
  printf 'Guidance kept because it was edited; the new version is beside it in %s/upgrade/:\n%s' "$home" "$staged"
  printf 'Merge what you want, then delete %s/upgrade/.\n\n' "$home"
fi
if [ "$had_chronicle" -eq 1 ]; then
  printf 'Existing chronicle preserved. Resume in your agent chat:\n'
  printf '  Codex:       $praukron resume\n'
  printf '  Claude Code / OpenCode: /pkr-resume\n'
  printf '  Other:       Read AGENTS.md, then follow %s/pkr-resume.md.\n' "$commands"
  exit 0
fi
printf 'Start in your agent chat:\n'
printf '  Codex:       $praukron init %s\n' "$mode"
printf '  Claude Code: /pkr-init %s\n' "$mode"
printf '  OpenCode:    /pkr-init %s\n' "$mode"
printf '  Other:       Read AGENTS.md, then follow %s/pkr-init.md in %s mode.\n' \
  "$commands" "$mode"
