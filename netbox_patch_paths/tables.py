"""
"Path endpoints" column for the front port tables.

- Port with a native CablePath: shows the two endpoints NetBox knows about.
- Port in a patch panel chain without endpoints: shows the two ends of the
  chain (with their descriptions) and a trace button for the partial trace.

Nothing is stored; values are calculated when the table is rendered.
"""

import django_tables2 as tables
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _

from dcim.models import CablePath
from dcim.tables import DeviceFrontPortTable, FrontPortTable
from utilities.tables import register_table_column

from .paths import partial_path, path_ends
from .utils import endpoint_label, not_connected, partial_trace_url, trace_button


def native_summaries(front_port):
    """
    Return a sorted list of (a_end, b_end) pairs for every native path through
    the port. Each end is a tuple of endpoint objects.

    NetBox stores one CablePath per origin, so a link between two interfaces
    exists twice (A->B and B->A); both directions collapse into one entry.
    """
    summaries = {}
    for path in CablePath.objects.filter(_nodes__contains=front_port):
        a_end = tuple(sorted(path.origins, key=endpoint_label))
        b_end = tuple(sorted(path.destinations, key=endpoint_label)) if path.is_complete else ()

        a_key = tuple(endpoint_label(o) for o in a_end)
        b_key = tuple(endpoint_label(o) for o in b_end) or ('',)  # empty: the far end reaches no port
        if b_end and b_key < a_key:
            a_end, b_end, a_key, b_key = b_end, a_end, b_key, a_key
        summaries[(a_key, b_key)] = (a_end, b_end)

    return [summaries[key] for key in sorted(summaries)]


def end_text(obj, with_description=False):
    """Plain-text label for one path end, optionally with its description."""
    label = endpoint_label(obj)
    description = getattr(obj, 'description', '')
    if with_description and description:
        return f'{label} ({description})'
    return label


def render_end(end, with_description=False):
    """HTML for one path end: linked labels, comma separated."""
    if not end:
        return not_connected()
    return format_html_join(
        ', ',
        '<a href="{}">{}</a>',
        ((obj.get_absolute_url(), end_text(obj, with_description)) for obj in end),
    )


class PathEndpointsColumn(tables.Column):
    """Read-only column with the end-to-end endpoints of a front port."""

    def __init__(self, **kwargs):
        super().__init__(
            verbose_name=_('Path endpoints'),
            empty_values=(),  # always call render(); there is no model field behind it
            orderable=False,  # computed values cannot be sorted in the database
            **kwargs,
        )

    def render(self, record):
        summaries = native_summaries(record)
        if summaries:
            return format_html_join(
                mark_safe('<br>'),
                '{} &harr; {}',
                ((render_end(a), render_end(b)) for a, b in summaries),
            )

        # No native path: fall back to the ends of the patch panel chain
        path = partial_path(record)
        if path is None:
            return '—'
        a_end, b_end = path_ends(path)
        return format_html(
            '{} {} &harr; {}',
            trace_button(partial_trace_url(record)),
            render_end(a_end, with_description=True),
            render_end(b_end, with_description=True),
        )

    def value(self, record):
        """Plain-text version used for CSV/table exports."""
        summaries = native_summaries(record)
        if summaries:
            return '; '.join(
                '{} <-> {}'.format(
                    ', '.join(endpoint_label(o) for o in a) or not_connected(),
                    ', '.join(endpoint_label(o) for o in b) or not_connected(),
                )
                for a, b in summaries
            )
        path = partial_path(record)
        if path is None:
            return ''
        a_end, b_end = path_ends(path)
        return '{} <-> {} (partial)'.format(
            ', '.join(end_text(o, True) for o in a_end),
            ', '.join(end_text(o, True) for o in b_end),
        )


# Register on both the global front port list and the per-device tab
# (the device tab uses its own table subclass, which needs its own registration).
register_table_column(PathEndpointsColumn(), 'path_endpoints', FrontPortTable, DeviceFrontPortTable)
