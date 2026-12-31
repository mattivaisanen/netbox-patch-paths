"""
NetBox plugin that shows where patch panel ports lead, and traces fibers
that run between patch panels only. See README.md and docs/.
"""
from netbox.plugins import PluginConfig


class PatchPathsConfig(PluginConfig):
    name = 'netbox_patch_paths'
    verbose_name = 'Patch Paths'
    description = (
        'Show both ends of the cable path for each patch panel port, including paths that are not complete.'
    )
    version = '0.2.0'
    author = 'Matti'
    base_url = 'patch-paths'
    # The oldest NetBox release the tests run on.
    min_version = '4.7.0'

    # Sends clicks on NetBox's own trace button to the partial trace when
    # NetBox has no path for the port. See middleware.py.
    middleware = ['netbox_patch_paths.middleware.PartialTraceRedirectMiddleware']

    def ready(self):
        super().ready()
        from . import tables  # noqa: F401 (changes the front port and interface tables)


config = PatchPathsConfig
