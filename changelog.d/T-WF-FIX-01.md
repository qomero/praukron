- The installer can install into the checkout it runs from: a file that is
  its own source is no longer copied onto itself, and a repeated run adds the
  Agent skills pointer only once. An edited Praukron block in `AGENTS.md` is
  still kept, but now gains the Agent skills pointer with `--with-wayfinder`
  and loses it with `--without-wayfinder` when its lines are exactly the
  shipped ones.
