# netbox-patch-paths

A NetBox plugin that shows where patch panel ports lead, and traces fibers
that run between patch panels only.

NetBox only knows the path of a cable when one end of it reaches an
endpoint, such as a device interface or a circuit. Many fibers run from
patch panel to patch panel, with the equipment at the ends not in NetBox.
For those, NetBox's **Trace** button shows "No paths found", and the
front port list only shows the next panel, not where the fiber ends.

This plugin fills both gaps:

- **Path endpoints column.** Front port tables get a column that shows
  both ends of each port's path, on every panel the path crosses. Ports
  with a NetBox path show its real endpoints. Ports on a panel-only chain
  show the two outermost panel ports and their descriptions, so a
  description written once at each end shows on every panel in between.
- **Partial trace.** On panel-only chains, the trace button opens a trace
  that follows the cables and port mappings to both ends. It uses NetBox's
  own trace page and drawing, so it looks like a normal trace.

NetBox's own tracing is never changed. When NetBox has a path for a port,
you always get NetBox's trace.

## Requirements

- NetBox 4.7 or later

## Installation

```bash
source /opt/netbox/venv/bin/activate
pip install git+https://github.com/mattivaisanen/netbox-patch-paths.git
```

Add the plugin to `configuration.py`:

```python
PLUGINS = ['netbox_patch_paths']
```

Then restart NetBox:

```bash
sudo systemctl restart netbox
```

The plugin stores nothing, so there is no `migrate` step.

## Uninstalling

Remove `netbox_patch_paths` from `PLUGINS`, restart NetBox, then run
`pip uninstall netbox-patch-paths`. Nothing is left behind.

## Documentation

- [Using the plugin](docs/usage.md)
- [Developer notes](DEVELOPER.md)
- [Changelog](CHANGELOG.md)

## License

Apache 2.0
