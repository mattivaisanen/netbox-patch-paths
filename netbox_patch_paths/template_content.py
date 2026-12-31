"""
Trace button on front/rear port pages that have no cable of their own.

NetBox only shows its trace button on ports with a cable attached. A front
port whose rear port carries a trunk (but has no patch cord itself) gets no
button at all, so the plugin adds one in the page header.
"""

from netbox.plugins import PluginTemplateExtension

from .paths import has_native_path, has_partial_path
from .utils import native_trace_url, partial_trace_url, trace_button


class PartialTraceButton(PluginTemplateExtension):
    models = ['dcim.frontport', 'dcim.rearport']

    def buttons(self):
        port = self.context['object']

        # The trace page needs this permission
        if not self.context['request'].user.has_perm('dcim.view_cable'):
            return ''

        # Ports with a cable already have NetBox's own button (handled by the middleware)
        if port.cable_id:
            return ''

        # A path that reaches the port from its other side: NetBox can show it, but has no button for it
        if has_native_path(port):
            return trace_button(native_trace_url(port), small=False)
        if has_partial_path(port):
            return trace_button(partial_trace_url(port), small=False)
        return ''


template_extensions = [PartialTraceButton]
