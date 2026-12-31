# Developer guide

How the plugin is put together, and why.

## Ground rules

- **NetBox 4.7+ only**, through documented plugin extension points:
  plugin middleware, `PluginTemplateExtension`, `register_table_column`
  and generic views. The one exception is the export methods, see
  [The columns](#the-columns).
- **NetBox's tracing is never changed.** NetBox builds and stores
  `CablePath`s only from endpoints. The plugin does not add paths to the
  database; it walks panel-only chains itself.
- **Nothing stored.** No models, no migrations. Removing the plugin leaves
  NetBox as it was.
- **No dependencies** beyond what NetBox installs.

## Module map

| Module | Responsibility |
|---|---|
| `paths.py` | The chain walker (`Cabling`, `Walk`, `partial_paths()`) and the lookups of NetBox's own paths (`native_paths()`, `furthest_points()`). |
| `middleware.py` | Redirects NetBox's front/rear port trace URL to the partial trace when NetBox has no path and a chain exists. |
| `views.py` | The partial trace page and its SVG, using NetBox's `dcim/cable_trace.html` and `CableTraceSVG`. |
| `tables.py` | The link peer column on `FrontPortTable` and `DeviceFrontPortTable`, the trace button in the rows of `DeviceFrontPortTable`, and the connection column on `InterfaceTable` and `DeviceInterfaceTable`. |
| `template_content.py` | The header **Trace** button on ports without a cable of their own. |
| `utils.py` | Labels, the partial trace URL and the trace button HTML. |
| `urls.py` | Trace and SVG URLs for front and rear ports. |

## The walker

A `Walk` alternates two steps from a list of `(port, position)` pairs:

- **LINK**: follow the cable on each port to its far terminations.
  Cables with a profile go through `get_mapped_position()` of their
  profile class, so shuffles and breakouts map positions the way NetBox
  does. Cables without one keep the position.
- **CROSS**: follow `PortMapping` to the other side of the panel (front to
  rear, or rear to front), matching positions on multi-position ports. A
  circuit termination leads to the other termination of the circuit.

It stops at a port with no cable, at a port with no other side (an
endpoint), at a set of pairs it has already been at (a loop) or after
`MAX_CABLES`.

**Queries.** `_finish()` moves many walks forward side by side. Before each
round, `Cabling` loads the mappings, cable ends and ports that all of them
need, and keeps them. The number of queries depends on the longest chain,
not on the number of ports. Keep it that way: no queries in
`Walk.advance()`.

`partial_paths()` walks each port to one end, then from there back to the
other end, so the result covers the whole chain whichever port it started
from. If the port is in the far half, it walks once more from the other
end, so the drawing starts nearest the port, as a native trace starts at
its origin. The later walks mostly use what the first one loaded.

## The columns

A column registered under the name of a NetBox column replaces it.
`LinkPeerColumn` is registered as `link_peer`, so it keeps the place and the
saved visibility of NetBox's column. It renders NetBox's own template when
there is a link peer, and the path endpoints when there is none.

Exports call the table's `value_link_peer()` method instead of the column,
and a registered column cannot change that. `tables.py` therefore wraps that
method on `FrontPortTable`, and `value_connection()` on `InterfaceTable`.

`ConnectionColumn` replaces `connection` in the same way. A cabled interface always
has a NetBox path, also when it is incomplete, so `furthest_points()` reads
the last port from it and does no walking.

`PathEndpoints` and `FurthestPoints` work out all rows of the page the first time a cell is
rendered, and are kept on the table. An export has every row, not only the
page, so it goes in batches.

The column needs `dcim.view_cable`, like the trace page. Names of devices
and ports the user may not view are shown, as in NetBox's **Link Peers** column, but
without a link.

## Drawing

`CableTraceSVG` needs an origin with `trace()`. `TraceOrigin` gives it the
steps of the walk in threes: near ends, cables, far ends. `PartialTraceSVG`
draws a first port without a cable above its panel, because NetBox expects
every trace to start at a cable. `TracePath` and
`RelatedPath` stand in for the saved paths the trace template expects.
**Total length** is NetBox's own calculation, on a `CablePath` that is
never saved.

The SVG reads `cable_trace.css` from `STATIC_ROOT`, so tests need
`collectstatic` first (the CI workflow runs it).

## The trace button

NetBox's trace button is a link to `dcim:frontport_trace` or
`dcim:rearport_trace`. Plugins may not change NetBox's templates, so
`PartialTraceRedirectMiddleware.process_view()` catches GET requests to
those two views and redirects only when the user can view cables and the
port, NetBox has no path through it, and a cabled chain exists. Every other
request passes through after one dictionary lookup.

NetBox has no working trace button on a port without a cable, so
`template_content.py` adds one to the page header. On a device's **Front
Ports** tab, `TraceActionsColumn` replaces the disabled button in the row. If
it finds no disabled button, it puts its own first. The list of all front
ports has no trace buttons, so there the link peer column adds a small one.

## NetBox internals used

These are not part of NetBox's plugin API. Check them after each NetBox
release:

- `CablePath.path`, `CablePath._nodes` and its `__contains` and `__overlap`
  lookups
- `PortMapping` and its `front_port_position` / `rear_port_position`
- `Cable.profile_class().get_mapped_position()`, `cable_connector`,
  `cable_positions` and `opposite_cable_end`
- `dcim.utils.object_to_path_node` and `decompile_path_node`
- `dcim.svg.CableTraceSVG`, its `draw_parent_objects()` and
  `draw_far_objects()`, and the context of `dcim/cable_trace.html`
- `dcim.tables.FrontPortTable` and `DeviceFrontPortTable`, their `link_peer`
  and `actions` columns, and `FrontPortTable.value_link_peer()` (wrapped)
- `dcim.tables.InterfaceTable` and `DeviceInterfaceTable`, their `connection`
  column, and `InterfaceTable.value_connection()` (wrapped)
- `FRONTPORT_BUTTONS`, `LINKTERMINATION` and `INTERFACE_LINKTERMINATION` in `dcim.tables.template_code`,
  and the disabled trace button in the first

## Tests

```bash
cd /opt/netbox/netbox
python manage.py collectstatic --no-input
python manage.py test netbox_patch_paths
```

The workflow in `.github/workflows/test.yml` runs these and `ruff` on pull
requests that change code, on the newest NetBox release. Run it by hand
before a release to test the oldest supported release too.

## Lint

```bash
ruff check .
```

## Releasing

1. In the pull request, set the version in `pyproject.toml` and
   `netbox_patch_paths/__init__.py`, and date the changelog entry.
2. After merging, run the **Test** workflow by hand.
3. Tag the merge commit `vX.Y.Z` and publish a GitHub release with the
   changelog entry as its text.
