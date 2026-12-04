- The slash commands are shorter. They are now `/pkr-init`, `/pkr-work`,
  `/pkr-decide`, `/pkr-checkpoint`, `/pkr-resume`, `/pkr-coordinate` and
  `/pkr-baseline`, installed as `.praukron/commands/pkr-<name>.md` with their
  Claude Code and OpenCode entries under the same names. After an upgrade the
  old names are gone: `/praukron-work` and the other six no longer exist, and
  there is no alias. The installer removes each `praukron-<name>.md` workflow
  file and host entry it installed that nobody edited since; one that someone
  edited is kept, with its replacement staged beside it in
  `.praukron/upgrade/`, as for any other edited guidance. Nothing else was
  renamed: the command-line tool is still `praukron`, the directory is still
  `.praukron/`, and Codex still runs `$praukron <workflow>`.
