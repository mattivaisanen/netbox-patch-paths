"""Small helpers shared by the table column, views and middleware."""

from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext as _

TRACE_URL_NAMES = {
    'frontport': 'plugins:netbox_patch_paths:frontport_trace',
    'rearport': 'plugins:netbox_patch_paths:rearport_trace',
}


def endpoint_label(obj):
    """Short 'device:port' label for a path end."""
    device = getattr(obj, 'device', None)
    if device is not None:
        return f'{device.name}:{obj.name}'
    # Circuit terminations, provider networks etc. have no device
    return str(obj)


def partial_trace_url(port):
    """URL of the plugin's partial trace page for a front or rear port."""
    return reverse(TRACE_URL_NAMES[port._meta.model_name], kwargs={'pk': port.pk})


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


def not_connected():
    """Text shown for a path end that reaches no port."""
    return _('(not connected)')
