"""
Send native trace clicks to the partial trace when NetBox has nothing to show.

NetBox's own trace button stays untouched. When it is clicked on a front or
rear port that has no native CablePath, but the port is part of a cabled
patch panel chain, the request is redirected to the plugin's partial trace.
Ports with a native path are never redirected.
"""

from django.shortcuts import redirect

from dcim.models import FrontPort, RearPort

from .paths import has_native_path, has_partial_path
from .utils import partial_trace_url

TRACE_VIEWS = {
    'dcim:frontport_trace': FrontPort,
    'dcim:rearport_trace': RearPort,
}


class PartialTraceRedirectMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        if request.method != 'GET' or match is None or match.view_name not in TRACE_VIEWS:
            return None

        # Without this permission both trace pages answer "permission denied"
        if not request.user.has_perm('dcim.view_cable'):
            return None

        # Only look at ports the user is allowed to see
        model = TRACE_VIEWS[match.view_name]
        port = model.objects.restrict(request.user, 'view').filter(pk=view_kwargs.get('pk')).first()
        if port is None or has_native_path(port) or not has_partial_path(port):
            return None

        return redirect(partial_trace_url(port))
