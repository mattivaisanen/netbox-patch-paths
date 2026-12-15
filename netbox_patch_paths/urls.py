from django.urls import path

from dcim.models import FrontPort, RearPort

from . import views

urlpatterns = [
    path(
        'front-ports/<int:pk>/trace/',
        views.PartialTraceView.as_view(svg_url_name='plugins:netbox_patch_paths:frontport_trace_svg'),
        {'model': FrontPort},
        name='frontport_trace',
    ),
    path(
        'front-ports/<int:pk>/trace/svg/',
        views.PartialTraceSVGView.as_view(),
        {'model': FrontPort},
        name='frontport_trace_svg',
    ),
    path(
        'rear-ports/<int:pk>/trace/',
        views.PartialTraceView.as_view(svg_url_name='plugins:netbox_patch_paths:rearport_trace_svg'),
        {'model': RearPort},
        name='rearport_trace',
    ),
    path(
        'rear-ports/<int:pk>/trace/svg/',
        views.PartialTraceSVGView.as_view(),
        {'model': RearPort},
        name='rearport_trace_svg',
    ),
]
