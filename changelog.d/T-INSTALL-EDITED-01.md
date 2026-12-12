- An upgrade no longer keeps unedited guidance as edited because of line
  endings. A release before 4.6.0 installed from a Windows checkout recorded
  checksums of CRLF text, which did not match the same files checked out with
  LF, so every guidance file was staged under `.praukron/upgrade/` and the old
  `praukron-<name>` workflows stayed. A change of line endings alone, in either
  direction, now counts as unedited. The block in `AGENTS.md` and `CLAUDE.md`
  keeps the line endings of its file.
- A staged version that a person accepts whole is unedited at the next upgrade.
  The installer now records what it stages; for releases up to 4.7.0, which did
  not, it compares the file with what the installed release shipped. A file a
  person edited is still kept byte for byte, with the new version beside it.
