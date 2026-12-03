- `install.sh --with-wayfinder` also installs the `SKILL.md` of the
  `wayfinder`, `grilling` and `research` skills under `.claude/skills/`, where
  Claude Code reads skills, byte-identical to the copies under
  `.agents/skills/`, which hosts such as Codex read; `agents/openai.yaml`
  stays under `.agents/skills/` only. An installation that already has the
  extension gets them on its next install. They follow the extension's upgrade
  and removal rules: an edited copy is kept with the new version staged, and
  `--without-wayfinder` removes them or refuses when one was edited. A skill
  of the same name under `.claude/skills/` that the installer did not write is
  never overwritten or removed; the installer says so and stages its own copy
  under `.praukron/upgrade/`.
