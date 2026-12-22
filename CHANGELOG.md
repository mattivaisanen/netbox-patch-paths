# Changelog

## 0.2.0 (2026-12-22)

New:

- **Partial trace** for patch panel chains with no endpoint at either
  end, drawn with NetBox's own trace page. NetBox's trace button opens it
  when NetBox has no path; ports without a cable get their own button.
- The **Path endpoints** column shows the ends of panel-only chains, with
  their descriptions.
- Chains are followed through circuits, to the panel on the other side.
- Cabling loops and very long chains (over 64 cables in one direction) are
  marked as such in the column and on the trace page.

Changed:

- Requires NetBox 4.7 or later (was 4.5).
- Button and column text are translatable.
- Partial traces follow only cables with status Connected.
- The **Path endpoints** column and the added trace buttons are shown only
  to users who may view cables, like NetBox's own trace. Descriptions and
  links are shown only for ports the user may view.
- The column loads much faster: a page needs about the same number of
  database queries however many rows it has.
- All texts are reviewed and use clear, standard English. (partial) in the
  **Path endpoints** column is now (incomplete).

Fixed:

- The column failed on newer Django releases.
- The lookup for NetBox's own paths through a port found nothing.
- A port page checked every fiber of a multi-fiber rear port before
  showing the header button.
- A multi-fiber rear port without port mappings showed "No paths found".
- Devices without a name were shown as "None".
- A NetBox path that splits was shown as "(not connected)". It now says
  "(path splits)".

## 0.1.0

First version: the **Path endpoints** column.
