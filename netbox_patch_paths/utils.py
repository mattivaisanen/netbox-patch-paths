"""Small helpers shared by the table column, views and middleware."""

from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext as _

from .paths import LIMIT, LOOP

TRACE_URL_NAMES = {
    'frontport': 'plugins:netbox_patch_paths:frontport_trace',
    'rearport': 'plugins:netbox_patch_paths:rearport_trace',
}


def endpoint_label(obj):
    """Short 'device:port' label for a path end."""
    device = getattr(obj, 'device', None)
    if device is not None:
        # NetBox makes up a label for a device without a name
        return f'{device.name or device}:{obj.name}'
    # Circuit terminations, provider networks etc. have no device
    return str(obj)


def link_peer_label(obj):
    """'device > port' label, as in NetBox's own exports of link peers."""
    parent = getattr(obj, 'parent_object', None)
    return f'{parent} > {obj}' if parent else str(obj)


def partial_trace_url(port):
    """URL of the plugin's partial trace page for a front or rear port."""
    return reverse(TRACE_URL_NAMES[port._meta.model_name], kwargs={'pk': port.pk})


def native_trace_url(port):
    """URL of NetBox's own trace page for a front or rear port."""
    return reverse(f'dcim:{port._meta.model_name}_trace', kwargs={'pk': port.pk})


def trace_button(url, small=True):
    """
    The same trace button NetBox uses: small and icon-only in port tables,
    full size with its text in a page header.
    """
    text = _('Trace')
    if small:
        return format_html(
            '<a href="{}" class="btn btn-primary btn-sm" title="{}">'
            '<i class="mdi mdi-transit-connection-variant" aria-hidden="true"></i></a>',
            url,
            text,
        )
    return format_html(
        '<a href="{}" class="btn btn-primary" title="{}">'
        '<i class="mdi mdi-transit-connection-variant" aria-hidden="true"></i> {}</a>',
        url,
        text,
        text,
    )


def csv_safe(text):
    """Text for a CSV cell that opens as text, never as a formula: a leading ' before a risky first character."""
    return f"'{text}" if text.startswith(('=', '+', '-', '@', '\t', '\r')) else text


def not_connected():
    """Text shown for a path end that reaches no port."""
    return _('(not connected)')


def path_splits():
    """Text for the far end of a NetBox path that divides over several cables."""
    return _('(path splits)')


def cut_short_label(path):
    """Text shown after a partial path that stopped before the end of the chain, else empty."""
    return {LOOP: _('(cable loop)'), LIMIT: _('(incomplete trace)')}.get(path.cut_short, '')
