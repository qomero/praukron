- `install.sh --with-wayfinder` installs an opt-in extension: upstream's
  `wayfinder`, `grilling` and `research` skills, byte-identical at a pinned
  commit of `mattpocock/skills` (vendored in `vendor/wayfinder/` with
  upstream's MIT licence and an `UPSTREAM.md` record of source, hashes and
  dependencies), into `.agents/skills/`; Praukron's tracker document
  `.praukron/wayfinder/TRACKER.md`, which gives every Wayfinder tracker
  operation as an exact command and states the steps Praukron refuses; and an
  `## Agent skills` pointer in the Praukron block of `AGENTS.md`. Upgrades keep
  the extension and any edited copy of its files; `--without-wayfinder`
  removes it and leaves every map record in the chronicle. Without the flag
  the installation is unchanged.
