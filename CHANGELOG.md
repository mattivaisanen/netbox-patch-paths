# Changelog

## 0.2.0 (unreleased)

New:

- **Partial trace** for patch panel chains with no endpoint at either
  end, drawn with NetBox's own trace page. NetBox's trace button opens it
  when NetBox has no path; ports without a cable get their own button.
- The **Path endpoints** column shows the ends of panel-only chains, with
  their descriptions.

Changed:

- Requires NetBox 4.7 or later (was 4.5).
- Button and column text are translatable.
- Partial traces follow only cables with status Connected.

Fixed:

- The column failed on newer Django releases.
- The lookup for NetBox's own paths through a port found nothing.
- A port page checked every fiber of a multi-fiber rear port before
  showing the header button; it now stops at the first.

## 0.1.0

First version: the **Path endpoints** column.
