- Marking a dashboard out of date after a write no longer shifts its
  translations. The notice used to be inserted near the top of the page, so the
  page script paired every later text node with the source text of a node three
  places earlier and wrote the wrong label everywhere (tabs, headings, the side
  panel). The notice now goes at the end of `<body>`, after every recorded text
  node, so pages rendered by 4.4.0 and 4.5.0 stay aligned too. CSS still shows
  it at the top of the window, in the page flow: the header moves down below it
  instead of being covered. Pages rendered from now on also skip it by
  its `data-i18n-skip` attribute. The notice's text and when it appears are
  unchanged.
