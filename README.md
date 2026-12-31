# netbox-patch-paths

A NetBox plugin that shows where patch panel ports lead, and traces fibers
that run between patch panels only.

NetBox only knows the path of a cable when one end of it reaches an
endpoint, such as a device interface. Many fibers run from patch panel to
patch panel, with the equipment at the ends not in NetBox. For those, NetBox's **Trace** button shows "No paths found", and the
front port list only shows the next panel, not where the fiber ends.

This plugin fills both gaps, for anyone who documents patch panels or fiber
in NetBox.

![The Link Peers / Path Endpoints column on a patch panel's Front Ports tab](docs/path-endpoints.png)

## What it does

- **Link peers and path endpoints in one column:** front port tables show
  the link peer of each port. A port without one shows where the
  path behind it ends.
- **Whole route for interfaces:** the **Connection** column of an interface
  names every panel on the way and the far end, also when the path ends at
  a panel.
- **Trace from ports without a cable:** the trace button also works on a
  front port that has nothing connected, when its rear port leads
  somewhere.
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

The plugin stores nothing, so there is no `migrate` step. The column
takes the place of **Link Peers** on a device's **Front Ports** tab. If you
have hidden that column, choose **Configure Table** and add
**Link Peers / Path Endpoints**.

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
