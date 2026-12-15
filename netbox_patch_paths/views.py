"""
Partial trace views.

These reuse NetBox's own trace page template (dcim/cable_trace.html) and SVG
renderer (CableTraceSVG), so a partial trace looks exactly like a native one.
"""

from django.http import HttpResponse
from django.urls import reverse

from dcim.constants import CABLE_TRACE_SVG_DEFAULT_WIDTH
from dcim.svg import CableTraceSVG
from netbox.views import generic

from .paths import cable_hops, partial_paths, path_ends
from .utils import endpoint_label


class TraceOrigin:
    """
    Minimal stand-in for a path endpoint. CableTraceSVG only needs an origin
    object with a trace() method returning (near ends, cables, far ends)
    three-tuples, the same shape PathEndpoint.trace() returns.
    """

    def __init__(self, cablepath):
        self.cablepath = cablepath

    def trace(self):
        return list(zip(*[iter(self.cablepath.path_objects)] * 3))


class RelatedPath:
    """Row in the trace page's "Related Paths" table."""

    def __init__(self, key, cablepath):
        self.pk = key
        a_end, b_end = path_ends(cablepath)
        self.origins = [endpoint_label(obj) for obj in a_end]
        self.destinations = [endpoint_label(obj) for obj in b_end]
        self.segment_count = cable_hops(cablepath)


class TracePath:
    """
    What the trace template needs to know about the selected path. Wraps the
    unsaved CablePath so "Total segments" counts real cable hops only.
    """

    def __init__(self, key, cablepath):
        self.pk = key
        self.is_split = False
        self.segment_count = cable_hops(cablepath)


class PartialTraceMixin:
    """Shared setup: resolve the model passed in the URL kwargs and pick a path."""

    additional_permissions = ['dcim.view_cable']

    def dispatch(self, request, *args, **kwargs):
        self.queryset = kwargs.pop('model').objects.all()
        return super().dispatch(request, *args, **kwargs)

    @staticmethod
    def select_path(request, paths):
        """Return (key, cablepath) chosen by ?cablepath_id=, defaulting to the first."""
        try:
            selected = int(request.GET.get('cablepath_id'))
        except (TypeError, ValueError):
            selected = None
        return next(((k, p) for k, p in paths if k == selected), paths[0])


class PartialTraceView(PartialTraceMixin, generic.ObjectView):
    """Trace page for patch panel chains that have no native CablePath."""

    template_name = 'dcim/cable_trace.html'
    svg_url_name = None

    def get_extra_context(self, request, instance):
        paths = partial_paths(instance)
        if not paths:
            return {'path': None}

        key, path = self.select_path(request, paths)
        total_length, is_definitive = path.get_total_length()
        svg_url = reverse(self.svg_url_name, kwargs={'pk': instance.pk}) + f'?cablepath_id={key}'

        return {
            'path': TracePath(key, path),
            'related_paths': [RelatedPath(k, p) for k, p in paths],
            'total_length': total_length,
            'is_definitive': is_definitive,
            'svg_url': svg_url,
        }


class PartialTraceSVGView(PartialTraceMixin, generic.ObjectView):
    """SVG drawing of a partial trace, rendered by NetBox's CableTraceSVG."""

    def get(self, request, **kwargs):
        instance = self.get_object(**kwargs)
        paths = partial_paths(instance)
        if not paths:
            return HttpResponse(status=404)

        _, path = self.select_path(request, paths)
        try:
            width = int(request.GET.get('width', CABLE_TRACE_SVG_DEFAULT_WIDTH))
        except (TypeError, ValueError):
            width = CABLE_TRACE_SVG_DEFAULT_WIDTH

        drawing = CableTraceSVG(TraceOrigin(path), base_url=request.build_absolute_uri('/'), width=width)
        return HttpResponse(drawing.render().tostring(), content_type='image/svg+xml')
