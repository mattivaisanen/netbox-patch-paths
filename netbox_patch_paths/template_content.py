"""
Trace button on front/rear port pages that have no cable of their own.

NetBox only shows its trace button on ports with a cable attached. A front
port whose rear port carries a trunk (but has no patch cord itself) gets no
button at all, so the plugin adds one in the page header.
"""

from netbox.plugins import PluginTemplateExtension

from .paths import has_native_path, has_partial_path
from .utils import partial_trace_url, trace_button


class PartialTraceButton(PluginTemplateExtension):
    models = ['dcim.frontport', 'dcim.rearport']

    def buttons(self):
        port = self.context['object']

        # The trace page needs this permission
        if not self.context['request'].user.has_perm('dcim.view_cable'):
            return ''

        # Ports with a cable already have NetBox's own button (handled by the middleware)
        if port.cable_id or has_native_path(port) or not has_partial_path(port):
            return ''

        return trace_button(partial_trace_url(port), small=False)


template_extensions = [PartialTraceButton]
