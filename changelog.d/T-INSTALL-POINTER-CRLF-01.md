- Adding or removing the Wayfinder pointer in an edited block of `AGENTS.md`
  no longer rewrites a CRLF file with LF on Windows. Every byte around the
  pointer is copied as it is, the added pointer takes the line endings of the
  block, and `--without-wayfinder` also removes a pointer that differs from
  the shipped one only by CRLF endings.
