# Using the plugin

## The Path endpoints column

Open a device's **Front Ports** tab (or **Devices → Front Ports**), choose
**Configure Table** and add **Path endpoints**. The choice is saved per
user and applies to every panel.

What the column shows:

| Port | Column |
|---|---|
| On a NetBox path (an interface or circuit at one end or both) | Both endpoints, linked. An open end shows `(not connected)`. |
| On a panel-only chain | A trace button and the two outermost ports of the chain, with their descriptions. |
| Not cabled, and no cable behind it | `—` |

A link between two interfaces is stored by NetBox once in each direction;
the column shows it once.

### Naming panel-only fibers

Write what a fiber is for in the **description** of the port at each end
of the chain. The column shows both descriptions on every panel the fiber
crosses, so there is nothing to copy from panel to panel.

## Tracing

| Port | What the trace button does |
|---|---|
| Has a NetBox path | Opens NetBox's own trace, unchanged. |
| Has a cable, but no NetBox path | NetBox's trace button opens the partial trace instead of "No paths found". |
| No cable of its own (only the trunk behind it is cabled) | NetBox shows no button here, so the plugin adds a **Trace** button to the page header and to the Path endpoints column. |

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
- an interface or other endpoint, or
- 64 hops, as a guard against cabling loops.

## Performance

Nothing is stored: every value is worked out when the page loads, so it
always matches the cabling. The cost is a few database queries per row,
and only while the column is shown. A 48-port panel tab loads noticeably
slower with it on. The column can't be sorted, filtered or searched.

## "Mark connected"

**Mark connected** tells NetBox a port is in use without modelling the
cable. It creates no cable, so a trace stops at that port. Model the real
cable instead where you want the trace to continue.
