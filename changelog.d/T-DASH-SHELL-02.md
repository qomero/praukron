- The dashboard has one right panel with two tabs, **Waiting for you** and
  **Details**, and two levels of navigation: the four tabs Home, Work, Review
  and Audit, and one row of subtabs under each tab that holds more than one
  view. The panel opens on Waiting for you when something waits and nothing is
  selected, and a selection switches it to Details; the waiting strip above the
  tabs, Home's right-hand column and the strip of lists at the bottom are gone.
  Work has Map, List and Breakdown, and the critical path, phases, gates and
  Gantt diagrams are a switch inside the map; Review has Now, Upcoming,
  Assumptions and Agent permissions; Audit has Evidence, Decisions, Records,
  Operations and Journal, which take the former lists and accordions. Every
  section is in exactly one subtab, and links from before the change (tabs,
  `#work-view-…`, `#tasks`, `#graph`, `#waiting` and record anchors) still
  land on the same content. The main area no longer scrolls 20 px sideways:
  the sticky tab bar reached into the scroll container's padding, so the gutters
  now belong to the content. Wide tables (the code tables of Audit › Records,
  the agent permissions) scroll inside their own box, and a long path in a
  heading breaks at the edge, so no section widens the page. The Work map opens at a scale where node labels
  read at 11 px or more, with Fit all kept as a control. `Shift+W` now opens
  the Waiting tab, and `b` is gone with the bottom panel.
