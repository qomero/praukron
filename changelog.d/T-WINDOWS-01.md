- Windows is tested on every change: CI runs the unit suite and the installer
  suite on Windows with Python 3.13, with Git for Windows' default
  configuration. `.gitattributes` checks text out with LF on every system, so a
  Windows checkout holds the bytes the installer and the tests compare against;
  the tests that wrote fixtures in text mode, decoded `node` output with the
  locale's encoding, or looked for an extensionless command on `PATH` now do
  what they meant on Windows too. The README says which platforms and Python
  versions CI covers.
