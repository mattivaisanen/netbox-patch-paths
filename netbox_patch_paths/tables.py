"""
Changes to the front port and interface tables.

Front ports: the link peer column and the trace button.

The link peer column shows the link peers, as in NetBox. A port without any
shows the ends of the path behind it instead, without the port itself:

- Port with a native CablePath: the two endpoints NetBox knows about.
- Port in a patch panel chain without endpoints: the two ends of the chain.

On a device's Front Ports tab, the trace button that NetBox disables on a port
without a cable works when there is a path behind the port.

Interfaces: NetBox's connection column stays empty until a path reaches another
endpoint, and never names the panels on the way. It shows the whole route here.

Nothing is stored; values are worked out for a whole page of rows at a time
when the table is rendered.
"""

import re
from collections import defaultdict

from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _

from dcim.models import FrontPort, RearPort
from dcim.tables import DeviceFrontPortTable, DeviceInterfaceTable, FrontPortTable, InterfaceTable
from dcim.tables.template_code import FRONTPORT_BUTTONS, INTERFACE_LINKTERMINATION, LINKTERMINATION
from netbox.tables.columns import ActionsColumn, TemplateColumn
from utilities.tables import register_table_column

from .paths import Cabling, interface_routes, native_paths, partial_paths
from .utils import (
    csv_safe,
    cut_short_label,
    endpoint_label,
    link_peer_label,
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


class PathLookup:
    """What the rows of a table show about their paths, as one user may see it."""

    def __init__(self, port_ids, user):
        self.port_ids = set(port_ids)
        self.viewable = set()

        # The same permission as NetBox's trace page
        if user is not None and user.has_perm('dcim.view_cable'):
            self._find_viewable(self.load(), user)

    def load(self):
        """Work out the paths. Returns the lists of ports that are shown."""
        raise NotImplementedError

    def _find_viewable(self, ends, user):
        """Find out which of the shown ports, and of their devices, the user may open."""
        ids = defaultdict(set)
        for obj in (obj for end in ends for obj in end):
            for item in (obj, getattr(obj, 'parent_object', None)):
                if item is not None:
                    ids[item._meta.model].add(item.pk)

        for model, pks in ids.items():
            if hasattr(model.objects, 'restrict'):
                allowed = model.objects.restrict(user, 'view').filter(pk__in=pks).values_list('pk', flat=True)
                self.viewable.update((model, pk) for pk in allowed)

    def _link(self, obj):
        """The object's name, linked when the user may open it."""
        if (obj._meta.model, obj.pk) in self.viewable:
            return format_html('<a href="{}">{}</a>', obj.get_absolute_url(), obj)
        return str(obj)

    def end_html(self, end):
        """Comma separated ports, each as "device > port" like NetBox shows a link peer."""
        return format_html_join(', ', '{}{}', (
            (
                format_html('{} <i class="mdi mdi-chevron-right"></i> ', self._link(parent)) if parent else '',
                self._link(obj),
            )
            for obj in end
            for parent in [getattr(obj, 'parent_object', None)]
        ))


class PathEndpoints(PathLookup):
    """The path ends of a set of front ports."""

    def __init__(self, port_ids, user):
        self.native = {}
        self.partial = {}
        super().__init__(port_ids, user)

    def load(self):
        cabling = Cabling()
        ports = list(FrontPort.objects.filter(pk__in=self.port_ids))
        for port, paths in native_paths(ports, cabling).items():
            self.native[port.pk] = self._merge_directions(paths)
        others = [port for port in ports if port.pk not in self.native]
        for port, path in partial_paths(others, cabling).items():
            self.partial[port.pk] = path

        ends = [end for links in self.native.values() for a_end, b_end, _split in links for end in (a_end, b_end)]
        return ends + [end for path in self.partial.values() for end in path.ends]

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

    def trace_url(self, port):
        """URL of the trace page that has a path for this port, or None."""
        if port.pk in self.native:
            return native_trace_url(port)
        if port.pk in self.partial:
            return partial_trace_url(port)
        return None


class InterfaceRoutes(PathLookup):
    """The routes of a set of interfaces, where NetBox's connection column doesn't show the whole route."""

    def __init__(self, port_ids, user):
        self.routes = {}
        super().__init__(port_ids, user)

    def load(self):
        for pk, (hops, is_split) in interface_routes(self.port_ids, Cabling()).items():
            # A cable straight to another endpoint is already shown well by NetBox
            if len(hops) > 1 or any(isinstance(port, (FrontPort, RearPort)) for hop in hops for port in hop):
                self.routes[pk] = (hops, is_split)
        return [hop for hops, _split in self.routes.values() for hop in hops]

    def labels(self, port, label):
        """The labels to show for each step of the route, or None."""
        if port.pk not in self.routes:
            return None
        hops, is_split = self.routes[port.pk]
        return [*map(label, hops), *([path_splits()] if is_split else [])]


def native_ends(links, label):
    """
    The labels to show for each NetBox path. An open end is the row's own
    port, so it is left out, but a path that splits is marked.
    """
    for a_end, b_end, is_split in links:
        ends = [label(a_end) or not_connected()]
        if b_end or is_split:
            ends.append(label(b_end) or path_splits())
        yield ends


def partial_ends(path, port, label):
    """The labels to show for a patch panel chain: its ends without the row's own port."""
    others = [[obj for obj in end if obj != port] for end in path.ends]
    # In a loop both ends can be the port itself: then show them after all
    return [label(end) for end in others if end] or [label(end) for end in path.ends]


def join_ends(ends):
    """The two ends of a path with a double arrow between them, or the only one."""
    return format_html_join(mark_safe(' &harr; '), '{}', ((end,) for end in ends))


def get_lookup(lookup_class, table, record, exporting=False):
    """
    The PathLookup that covers this row. Worked out for all rows on the
    page at once, or batch by batch in an export, and kept on the table.
    """
    lookup = getattr(table, '_path_lookup', None)
    if lookup is None or record.pk not in lookup.port_ids:
        if exporting:
            # An export has every row, not only the current page
            if not hasattr(table, '_path_lookup_export_ids'):
                table._path_lookup_export_ids = list(table.data.data.values_list('pk', flat=True))
            ids = table._path_lookup_export_ids
            start = ids.index(record.pk) if record.pk in ids else 0
            batch = ids[start:start + EXPORT_BATCH]
        else:
            batch = [row.record.pk for row in table.paginated_rows]
        request = getattr(table, 'request', None)
        lookup = lookup_class({record.pk, *batch}, request.user if request else None)
        table._path_lookup = lookup
    return lookup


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

        endpoints = get_lookup(PathEndpoints, table, record)
        if links := endpoints.native.get(record.pk):
            html = format_html_join(
                mark_safe('<br>'), '{}', ((join_ends(ends),) for ends in native_ends(links, endpoints.end_html))
            )
        elif path := endpoints.partial.get(record.pk):
            # No native path: fall back to the ends of the patch panel chain
            html = format_html(
                '{} {}', join_ends(partial_ends(path, record, endpoints.end_html)), cut_short_label(path)
            )
        else:
            return '—'

        # The list of all front ports has no trace buttons of its own
        if not isinstance(table, DeviceFrontPortTable):
            html = format_html('{} {}', trace_button(endpoints.trace_url(record)), html)
        return html


def end_text(end):
    """Plain-text version of PathEndpoints.end_html()."""
    return ', '.join(link_peer_label(obj) for obj in end)


def endpoints_value(table, record):
    """Plain-text path endpoints of a port, for exports."""
    endpoints = get_lookup(PathEndpoints, table, record, exporting=True)
    if links := endpoints.native.get(record.pk):
        return csv_safe('; '.join(' <-> '.join(ends) for ends in native_ends(links, end_text)))
    path = endpoints.partial.get(record.pk)
    if path is None:
        return ''
    ends = ' <-> '.join(partial_ends(path, record, end_text))
    return csv_safe(f'{ends} {_("(incomplete)")} {cut_short_label(path)}'.strip())


class TraceActionsColumn(ActionsColumn):
    """NetBox's row buttons, with a working trace button on ports that have a path but no cable."""

    def render(self, record, table, **kwargs):
        html = super().render(record, table, **kwargs)
        # NetBox's own button works on a port with a cable
        if record.cable_id or not (url := get_lookup(PathEndpoints, table, record).trace_url(record)):
            return html

        button = trace_button(url)
        # A function, so that nothing in the button is read as a regex group
        html, replaced = DISABLED_TRACE_BUTTON.subn(lambda match: button, html, count=1)
        # Users who may not add cables get no disabled button to replace
        return mark_safe(html if replaced else button + html)


class ConnectionColumn(TemplateColumn):
    """NetBox's connection column, with every panel on the way to the far end."""

    def __init__(self, **kwargs):
        super().__init__(
            accessor='_path__destinations',
            template_code=INTERFACE_LINKTERMINATION,
            verbose_name=_('Connection'),
            orderable=False,
            **kwargs,
        )

    def render(self, record, table, value, bound_column, **kwargs):
        routes = get_lookup(InterfaceRoutes, table, record)
        if labels := routes.labels(record, routes.end_html):
            return format_html_join(mark_safe(' &rarr; '), '{}', ((label,) for label in labels))
        return super().render(record=record, table=table, value=value, bound_column=bound_column, **kwargs)


# A registered column replaces NetBox's column of the same name. It keeps its
# place, and stays visible for everyone who shows NetBox's column.
register_table_column(LinkPeerColumn(), 'link_peer', FrontPortTable, DeviceFrontPortTable)
register_table_column(TraceActionsColumn(extra_buttons=FRONTPORT_BUTTONS), 'actions', DeviceFrontPortTable)

register_table_column(ConnectionColumn(), 'connection', InterfaceTable, DeviceInterfaceTable)

# Exports use the table's value_<column>() instead of the column, so the paths
# have to be added there. The tables of the device tabs inherit it.
_native_value_link_peer = FrontPortTable.value_link_peer
_native_value_connection = InterfaceTable.value_connection


def value_link_peer(self, value, record):
    return _native_value_link_peer(self, value) if value else endpoints_value(self, record)


def value_connection(self, record, value):
    labels = get_lookup(InterfaceRoutes, self, record, exporting=True).labels(record, end_text)
    return csv_safe(' -> '.join(labels)) if labels else _native_value_connection(self, record, value)


FrontPortTable.value_link_peer = value_link_peer
InterfaceTable.value_connection = value_connection
