"""
Partial trace views.

These reuse NetBox's own trace page template (dcim/cable_trace.html) and SVG
renderer (CableTraceSVG), so a partial trace looks exactly like a native one.
"""

from django.contrib import messages
from django.http import HttpResponse
from django.urls import reverse
from django.utils.translation import gettext as _

from dcim.constants import CABLE_TRACE_SVG_DEFAULT_WIDTH
from dcim.svg import CableTraceSVG
from netbox.views import generic

from .paths import LIMIT, LOOP, fibers, partial_paths
from .utils import endpoint_label


class TraceOrigin:
    """
    Minimal stand-in for a path endpoint. CableTraceSVG only needs an origin
    object with a trace() method returning (near ends, cables, far ends)
    three-tuples, the same shape PathEndpoint.trace() returns.
    """

    def __init__(self, segments):
        self.segments = segments

    def trace(self):
        return self.segments


class PartialTraceSVG(CableTraceSVG):
    """
    NetBox's drawing, for a chain that may start at a port without a cable.

    NetBox draws the first panel above its port, because its own traces start
    at a cable. Here the first port can be on the other side of the panel, so
    it is drawn above the panel: front port, panel, rear port, cable.
    """

    def __init__(self, path, **kwargs):
        segments = path.segments
        self.open_ends = []
        near_ends, cables, _far_ends = segments[0]
        if not cables and len(segments) > 1:
            self.open_ends = near_ends
            segments = segments[1:]
        super().__init__(TraceOrigin(segments), **kwargs)

    def draw_parent_objects(self, obj_list):
        # Only the first call draws the first panel
        open_ends, self.open_ends = self.open_ends, []
        if open_ends:
            # Draws the ports first, then their panel below
            nodes, _terminations = self.draw_far_objects(obj_list, open_ends)
            return nodes
        return super().draw_parent_objects(obj_list)


class RelatedPath:
    """Row in the trace page's "Related Paths" table."""

    def __init__(self, key, path):
        self.pk = key
        a_end, b_end = path.ends
        self.origins = [endpoint_label(obj) for obj in a_end]
        self.destinations = [endpoint_label(obj) for obj in b_end]
        self.segment_count = path.cable_count


class TracePath:
    """
    What the trace template needs to know about the selected path. "Total
    segments" counts cables only, not the uncabled ports at the ends.
    """

    def __init__(self, key, path):
        self.pk = key
        self.is_split = False
        self.segment_count = path.cable_count


class PartialTraceMixin:
    """Shared setup: resolve the model passed in the URL kwargs and pick a path."""

    additional_permissions = ['dcim.view_cable']

    def dispatch(self, request, *args, **kwargs):
        self.queryset = kwargs.pop('model').objects.all()
        return super().dispatch(request, *args, **kwargs)

    @staticmethod
    def selected_id(request):
        """The front port ID in ?cablepath_id=, or None."""
        try:
            return int(request.GET.get('cablepath_id'))
        except (TypeError, ValueError):
            return None


class PartialTraceView(PartialTraceMixin, generic.ObjectView):
    """Trace page for patch panel chains that have no native CablePath."""

    template_name = 'dcim/cable_trace.html'
    svg_url_name = None

    def get_extra_context(self, request, instance):
        # One path per fiber, keyed by the ID of the port it was walked from
        paths = {port.pk: path for port, path in partial_paths(fibers(instance)).items()}
        if not paths:
            return {'path': None}

        key = self.selected_id(request)
        if key not in paths:
            key = next(iter(paths))
        path = paths[key]
        self.warn_if_cut_short(request, path)
        total_length, is_definitive = path.get_total_length()
        svg_url = reverse(self.svg_url_name, kwargs={'pk': instance.pk}) + f'?cablepath_id={key}'

        return {
            'path': TracePath(key, path),
            'related_paths': [RelatedPath(k, p) for k, p in paths.items()],
            'total_length': total_length,
            'is_definitive': is_definitive,
            'svg_url': svg_url,
        }

    @staticmethod
    def warn_if_cut_short(request, path):
        """NetBox's template says "Trace Completed", so tell when it isn't."""
        if path.cut_short == LOOP:
            messages.warning(request, _('The cables form a loop. The trace shows the loop once.'))
        elif path.cut_short == LIMIT:
            messages.warning(request, _('This trace is incomplete. The cable path is too long to show in full.'))


class PartialTraceSVGView(PartialTraceMixin, generic.ObjectView):
    """SVG drawing of a partial trace, rendered with NetBox's CableTraceSVG."""

    def get(self, request, **kwargs):
        instance = self.get_object(**kwargs)

        # Walk only the fiber to draw, or all to find the first with a path
        ports = fibers(instance)
        selected = self.selected_id(request)
        paths = partial_paths([port for port in ports if port.pk == selected]) or partial_paths(ports)
        if not paths:
            return HttpResponse(status=404)
        path = next(iter(paths.values()))

        try:
            width = int(request.GET.get('width', CABLE_TRACE_SVG_DEFAULT_WIDTH))
        except (TypeError, ValueError):
            width = CABLE_TRACE_SVG_DEFAULT_WIDTH

        drawing = PartialTraceSVG(path, base_url=request.build_absolute_uri('/'), width=width)
        return HttpResponse(drawing.render().tostring(), content_type='image/svg+xml')
