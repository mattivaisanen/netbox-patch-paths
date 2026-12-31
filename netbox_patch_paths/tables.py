"""
Changes to the front port tables: the link peer column and the trace button.

The link peer column shows the link peers, as in NetBox. A port without any
shows the ends of the path behind it instead:

- Port with a native CablePath: the two endpoints NetBox knows about.
- Port in a patch panel chain without endpoints: the two ends of the chain,
  with their descriptions.

On a device's Front Ports tab, the trace button that NetBox disables on a port
without a cable works when there is a path behind the port.

Nothing is stored; values are worked out for a whole page of rows at a time
when the table is rendered.
"""

import re
from collections import defaultdict

from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _

from dcim.models import FrontPort
from dcim.tables import DeviceFrontPortTable, FrontPortTable
from dcim.tables.template_code import FRONTPORT_BUTTONS, LINKTERMINATION
from netbox.tables.columns import ActionsColumn, TemplateColumn
from utilities.tables import register_table_column

from .paths import Cabling, native_paths, partial_paths
from .utils import (
    csv_safe,
    cut_short_label,
    endpoint_label,
    native_trace_url,
    not_connected,
    partial_trace_url,
    path_splits,
    trace_button,
)

# Rows worked out together in an export
EXPORT_BATCH = 500

# NetBox's trace button on a port without a cable: a disabled link with the trace icon
DISABLED_TRACE_BUTTON = re.compile(
    r'<a\b[^>]*\bdisabled\b[^>]*>\s*<i\b[^>]*\bmdi-transit-connection-variant\b[^>]*>\s*</i>\s*</a>'
)


class PathEndpoints:
    """The path ends of a set of front ports, as one user may see them."""

    def __init__(self, port_ids, user):
        self.port_ids = set(port_ids)
        self.native = {}
        self.partial = {}
        self.viewable = set()

        # The same permission as NetBox's trace page
        if user is None or not user.has_perm('dcim.view_cable'):
            return

        cabling = Cabling()
        ports = list(FrontPort.objects.filter(pk__in=self.port_ids))
        for port, paths in native_paths(ports, cabling).items():
            self.native[port.pk] = self._merge_directions(paths)
        others = [port for port in ports if port.pk not in self.native]
        for port, path in partial_paths(others, cabling).items():
            self.partial[port.pk] = path

        self._find_viewable(user)

    @staticmethod
    def _merge_directions(paths):
        """
        A sorted list of (a_end, b_end, is_split), one per link.

        NetBox stores one CablePath per origin, so a link between two
        interfaces exists twice (A->B and B->A); both become one entry.
        """
        merged = {}
        for origins, destinations, is_split in paths:
            a_end = sorted(origins, key=endpoint_label)
            b_end = sorted(destinations, key=endpoint_label)
            a_key = [endpoint_label(obj) for obj in a_end]
            b_key = [endpoint_label(obj) for obj in b_end]
            if b_end and b_key < a_key:
                a_end, b_end, a_key, b_key = b_end, a_end, b_key, a_key
            merged[(tuple(a_key), tuple(b_key), is_split)] = (a_end, b_end, is_split)
        return [merged[key] for key in sorted(merged)]

    def _find_viewable(self, user):
        """Find out which path ends the user may open."""
        ids = defaultdict(set)
        for links in self.native.values():
            for a_end, b_end, _split in links:
                for obj in [*a_end, *b_end]:
                    ids[obj._meta.model].add(obj.pk)
        for path in self.partial.values():
            for end in path.ends:
                for obj in end:
                    ids[obj._meta.model].add(obj.pk)

        for model, pks in ids.items():
            if hasattr(model.objects, 'restrict'):
                allowed = model.objects.restrict(user, 'view').filter(pk__in=pks).values_list('pk', flat=True)
                self.viewable.update((model, pk) for pk in allowed)

    def can_view(self, obj):
        return (obj._meta.model, obj.pk) in self.viewable

    def trace_url(self, port):
        """URL of the trace page that has a path for this port, or None."""
        if port.pk in self.native:
            return native_trace_url(port)
        if port.pk in self.partial:
            return partial_trace_url(port)
        return None

    def end_text(self, obj, with_description=False):
        """Plain-text label for one path end, with its description if the user may see the port."""
        label = endpoint_label(obj)
        description = getattr(obj, 'description', '')
        if with_description and description and self.can_view(obj):
            return f'{label} ({description})'
        return label

    def end_html(self, end, with_description=False):
        """Comma separated labels, linked when the user may open the port."""
        return format_html_join(', ', '{}', (
            (format_html('<a href="{}">{}</a>', obj.get_absolute_url(), text) if self.can_view(obj) else text,)
            for obj in end
            for text in [self.end_text(obj, with_description)]
        ))


def missing_end(is_split):
    """Text for the open end of a NetBox path."""
    return path_splits() if is_split else not_connected()


def get_endpoints(table, record, exporting=False):
    """
    The PathEndpoints that cover this row. Worked out for all rows on the
    page at once, or batch by batch in an export, and kept on the table.
    """
    endpoints = getattr(table, '_path_endpoints', None)
    if endpoints is None or record.pk not in endpoints.port_ids:
        if exporting:
            # An export has every row, not only the current page
            if not hasattr(table, '_path_endpoints_export_ids'):
                table._path_endpoints_export_ids = list(table.data.data.values_list('pk', flat=True))
            ids = table._path_endpoints_export_ids
            start = ids.index(record.pk) if record.pk in ids else 0
            batch = ids[start:start + EXPORT_BATCH]
        else:
            batch = [row.record.pk for row in table.paginated_rows]
        request = getattr(table, 'request', None)
        endpoints = PathEndpoints({record.pk, *batch}, request.user if request else None)
        table._path_endpoints = endpoints
    return endpoints


class LinkPeerColumn(TemplateColumn):
    """NetBox's link peer column, with the path endpoints on ports that have no link peer."""

    def __init__(self, **kwargs):
        super().__init__(
            accessor='link_peers',
            template_code=LINKTERMINATION,
            verbose_name=_('Link Peers / Path Endpoints'),
            orderable=False,
            **kwargs,
        )

    def render(self, record, table, value, bound_column, **kwargs):
        if value:
            return super().render(record=record, table=table, value=value, bound_column=bound_column, **kwargs)

        endpoints = get_endpoints(table, record)
        if links := endpoints.native.get(record.pk):
            html = format_html_join(
                mark_safe('<br>'),
                '{} &harr; {}',
                (
                    (endpoints.end_html(a) or not_connected(), endpoints.end_html(b) or missing_end(is_split))
                    for a, b, is_split in links
                ),
            )
        elif path := endpoints.partial.get(record.pk):
            # No native path: fall back to the ends of the patch panel chain
            a_end, b_end = path.ends
            html = format_html(
                '{} &harr; {} {}',
                endpoints.end_html(a_end, with_description=True),
                endpoints.end_html(b_end, with_description=True),
                cut_short_label(path),
            )
        else:
            return '—'

        # The list of all front ports has no trace buttons of its own
        if not isinstance(table, DeviceFrontPortTable):
            html = format_html('{} {}', trace_button(endpoints.trace_url(record)), html)
        return html


def endpoints_value(table, record):
    """Plain-text path endpoints of a port, for exports."""
    endpoints = get_endpoints(table, record, exporting=True)
    if links := endpoints.native.get(record.pk):
        return csv_safe('; '.join(
            '{} <-> {}'.format(
                ', '.join(endpoint_label(obj) for obj in a) or not_connected(),
                ', '.join(endpoint_label(obj) for obj in b) or missing_end(is_split),
            )
            for a, b, is_split in links
        ))
    path = endpoints.partial.get(record.pk)
    if path is None:
        return ''
    a_end, b_end = path.ends
    text = '{} <-> {} {}'.format(
        ', '.join(endpoints.end_text(obj, True) for obj in a_end),
        ', '.join(endpoints.end_text(obj, True) for obj in b_end),
        _('(incomplete)'),
    )
    return csv_safe(f'{text} {cut_short_label(path)}'.strip())


class TraceActionsColumn(ActionsColumn):
    """NetBox's row buttons, with a working trace button on ports that have a path but no cable."""

    def render(self, record, table, **kwargs):
        html = super().render(record, table, **kwargs)
        # NetBox's own button works on a port with a cable
        if record.cable_id or not (url := get_endpoints(table, record).trace_url(record)):
            return html

        button = trace_button(url)
        # A function, so that nothing in the button is read as a regex group
        html, replaced = DISABLED_TRACE_BUTTON.subn(lambda match: button, html, count=1)
        # Users who may not add cables get no disabled button to replace
        return mark_safe(html if replaced else button + html)


# A registered column replaces NetBox's column of the same name. It keeps its
# place, and stays visible for everyone who shows NetBox's column.
register_table_column(LinkPeerColumn(), 'link_peer', FrontPortTable, DeviceFrontPortTable)
register_table_column(TraceActionsColumn(extra_buttons=FRONTPORT_BUTTONS), 'actions', DeviceFrontPortTable)

# Exports use the table's value_link_peer() instead of the column, so the
# fallback has to be added there. DeviceFrontPortTable inherits it.
_native_value_link_peer = FrontPortTable.value_link_peer


def value_link_peer(self, value, record):
    return _native_value_link_peer(self, value) if value else endpoints_value(self, record)


FrontPortTable.value_link_peer = value_link_peer
