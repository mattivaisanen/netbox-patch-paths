# Developer guide

How the plugin is put together, and why.

## Ground rules

- **NetBox 4.7+ only**, through documented plugin extension points:
  plugin middleware, `PluginTemplateExtension`, `register_table_column`
  and generic views. No monkey-patching.
- **NetBox's tracing is never changed.** NetBox builds and stores
  `CablePath`s only from endpoints. The plugin does not add paths to the
  database; it walks panel-only chains itself and builds an unsaved
  `CablePath` to draw them.
- **Nothing stored.** No models, no migrations. Removing the plugin leaves
  NetBox as it was.
- **No dependencies** beyond what NetBox installs.

## Module map

| Module | Responsibility |
|---|---|
| `paths.py` | The chain walker: `partial_path()`, `partial_paths()`, `has_partial_path()`, `has_native_path()`. |
| `middleware.py` | Redirects NetBox's front/rear port trace URL to the partial trace when NetBox has no path and a chain exists. |
| `views.py` | The partial trace page and its SVG, using NetBox's `dcim/cable_trace.html` and `CableTraceSVG`. |
| `tables.py` | The **Path endpoints** column on `FrontPortTable` and `DeviceFrontPortTable`. |
| `template_content.py` | The header **Trace** button on ports without a cable of their own. |
| `utils.py` | Labels, the partial trace URL and the trace button HTML. |
| `urls.py` | Trace and SVG URLs for front and rear ports. |

## The walker

`_walk()` alternates two steps from a list of `(port, position)` pairs:

- **LINK**: follow the cable on each port to its far terminations.
  Cables with a profile go through `cable.profile_class()
  .get_peer_terminations()`, so shuffles and breakouts map positions the
  way NetBox does. Cables without one keep the position.
- **MAP**: follow `PortMapping` to the other side of the panel (front to
  rear, or rear to front), matching positions on multi-position ports.

It stops at a port with no cable, at a port with no mapping (an endpoint),
at a repeated set of pairs (a loop) or after `MAX_HOPS`.

`partial_path()` walks once to find one end, then walks back from there
to the other end, so the result covers the whole chain whichever port it
started from. If the clicked port is in the far half, it walks once more
from the other end, so the drawing starts nearest the clicked port, as a
native trace starts at its origin.

The steps are wrapped in an unsaved `CablePath` (`_to_cablepath()`), with
`_nodes` set by hand because `save()` normally sets it and
`get_total_length()` reads it. Steps are padded to whole (near, cable,
far) segments, the shape `PathEndpoint.trace()` returns.

## Drawing

`CableTraceSVG` needs an origin with `trace()`. `TraceOrigin` gives it the
unsaved path's objects in threes. `TracePath` and `RelatedPath` stand in
for the saved paths the trace template expects, so **Total segments**
counts real cable hops, not the padding.

The SVG reads `cable_trace.css` from `STATIC_ROOT`, so tests need
`collectstatic` first (the CI workflow runs it).

## The trace button

NetBox's trace button is a link to `dcim:frontport_trace` or
`dcim:rearport_trace`. Plugins may not change NetBox's templates, so
`PartialTraceRedirectMiddleware.process_view()` catches GET requests to
those two views and redirects only when the user can view the port,
NetBox has no path through it, and a cabled chain exists. Every other
request passes through after one dictionary lookup.

NetBox shows no trace button on a port without a cable, so
`template_content.py` adds one to the page header, and the column adds a
small one.

## NetBox internals used

These are not part of NetBox's plugin API. Check them after each NetBox
release:

- `CablePath._nodes` and the `_nodes__contains` lookup
- `PortMapping` and its `front_port_position` / `rear_port_position`
- `Cable.profile_class().get_peer_terminations()` and `cable_positions`
- `dcim.utils.object_to_path_node`
- `dcim.svg.CableTraceSVG` and the context of `dcim/cable_trace.html`
- `dcim.tables.FrontPortTable` and `DeviceFrontPortTable`

## Tests

```bash
cd /opt/netbox/netbox
python manage.py collectstatic --no-input
python manage.py test netbox_patch_paths
```

The workflow in `.github/workflows/test.yml` runs these on pull requests
that change code, against the oldest supported NetBox release only, to
save Actions minutes.

## Lint

```bash
ruff check .
```
