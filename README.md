# netbox-patch-paths

A NetBox plugin that shows where patch panel ports lead, and traces fibers
that run between patch panels only.

NetBox only knows the path of a cable when one end of it reaches an
endpoint, such as a device interface. Many fibers run from patch panel to
patch panel, with the equipment at the ends not in NetBox. For those, NetBox's **Trace** button shows "No paths found", and the
front port list only shows the next panel, not where the fiber ends.

This plugin fills both gaps, for anyone who documents patch panels or fiber
in NetBox.

![The Path endpoints column on a patch panel's Front Ports tab](docs/path-endpoints.png)

## What it does

- **Path endpoints column:** front port tables show both ends of each
  port's path, with the descriptions of the end ports, on every panel the
  path crosses.
- **Partial trace:** the trace button follows panel-only chains through
  cables, panels and circuits to both ends, on NetBox's own trace page.
- **NetBox's tracing is unchanged:** when NetBox has a path for a port, you
  always get NetBox's trace.

## Requirements

NetBox 4.7 or later (tested on 4.7.0 and 4.7.7). On an older NetBox the
plugin is skipped with a warning and NetBox starts without it.

## Installation

```bash
source /opt/netbox/venv/bin/activate
pip install git+https://github.com/mattivaisanen/netbox-patch-paths.git@v0.2.0
```

Add the plugin to `configuration.py`:

```python
PLUGINS = ['netbox_patch_paths']
```

Then restart NetBox:

```bash
sudo systemctl restart netbox
```

The plugin stores nothing, so there is no `migrate` step. To see the new column,
open a device's **Front Ports** tab, choose **Configure Table** and add
**Path endpoints**.

## Upgrading

Run the `pip install` command above with the new version and restart
NetBox. Check the [changelog](CHANGELOG.md) first.

## Uninstalling

Remove `netbox_patch_paths` from `PLUGINS`, restart NetBox, then run
`pip uninstall netbox-patch-paths`. Nothing is left behind.

## Documentation

- [Using the plugin](docs/usage.md)
- [Developer notes](DEVELOPER.md)
- [Changelog](CHANGELOG.md)

## License

Apache 2.0. Copyright 2026 Matti.
