# Using the plugin

## The Link Peers / Path Endpoints column

This column replaces NetBox's **Link Peers** column on a device's **Front
Ports** tab and in **Devices → Front Ports**. It is shown on the tab by
default. In the list, choose **Configure Table** and add it. The choice is
saved per user.

What the column shows:

| Port | Column |
|---|---|
| Has a link peer | The link peer, as in NetBox. |
| No link peer, on a NetBox path (an interface or other endpoint at one end or both) | The endpoint at the other end, as device and port like a link peer. Where NetBox can't tell which cable to follow, it shows `(path splits)`. |
| No link peer, on a panel-only chain, also through circuits | The outermost port at the other end of the chain. |
| Not cabled, and no cable behind it | `—` |

The port itself is left out when it is one of the ends.

The path endpoints need permission to view cables, the same as NetBox's
trace page. Without it a port with no link peer shows `—`. Devices and ports
that the user may not view are named, but without a link.

A link between two interfaces is stored by NetBox once in each direction;
the column shows it once.

## The Connection column

On a device's **Interfaces** tab and in **Devices → Interfaces**, NetBox's
**Connection** column is empty until the path reaches another device. For an
interface connected to a patch panel, the plugin shows the whole route
instead, in order: each panel with its front port, then the far end.

| Interface | Column |
|---|---|
| Connected to a patch panel or through a circuit | Every step of the route. If the path ends at a panel, that panel is last. `(path splits)` is last where NetBox can't tell which cable to follow. |
| Connected straight to another device, or not connected | As in NetBox. |

The route needs permission to view cables. Without it the column shows what
NetBox shows.

## Tracing

| Port | What the trace button does |
|---|---|
| Has a NetBox path | Opens NetBox's own trace, unchanged. |
| Has a cable, but no NetBox path | NetBox's trace button opens the partial trace instead of "No paths found". |
| No cable of its own (only the trunk behind it is cabled) | NetBox shows no button here, so the plugin adds a **Trace** button to the page header. On a device's **Front Ports** tab it takes the place of the disabled trace button, and in **Devices → Front Ports** it is in the column. It opens NetBox's trace if there is one, otherwise the partial trace. |

The partial trace is drawn from the end nearest the port you opened.

A rear port with several positions (a multi-fiber trunk) carries several
fibers. Its trace page lists each one under **Related Paths**; pick one to
draw it. If any fiber in the trunk reaches an interface, NetBox has a path
for the rear port and shows its own trace.

## Where a chain ends

A partial trace stops at:

- a port with no cable (or one marked as connected),
- a cable whose status isn't **Connected** (planned or decommissioning),
- a cable whose far end can't be followed (an empty breakout leg),
- a circuit that has no other side in NetBox, or no cable there,
- an interface or other endpoint,
- the port where it started, when the cabling is a loop, or
- 64 cables in one direction from the port.

The last two are marked `(cable loop)` and `(incomplete trace)` in the
column, and with a message on the trace page.

## Performance

Nothing is stored: every value is worked out when the page loads, so it
always matches the cabling. All rows on a page are worked out together, so
the number of database queries depends on the longest chain, not on the
number of rows. The column can't be sorted, filtered or searched.

## "Mark connected"

**Mark connected** tells NetBox a port is in use without modelling the
cable. It creates no cable, so a trace stops at that port. Model the real
cable instead where you want the trace to continue.
