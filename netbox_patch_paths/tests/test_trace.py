"""
One patch panel chain with no endpoints, checked through every part of the
plugin: the walker, the trace button redirect, the trace pages, the header
button and the Path endpoints column.

    [FP-A1]          [FP-B1]          [FP-C1]
       |                |                |
    [RP-A] ==trunk== [RP-B]   [FP-B1] --cord-- [FP-C1]   [RP-C]

FP-A1 has no cable of its own; FP-B1 and FP-C1 are joined by a patch cord.
"""
from django.test import TestCase
from django.urls import reverse

from dcim.models import (
    Cable,
    Device,
    DeviceRole,
    DeviceType,
    FrontPort,
    Interface,
    Manufacturer,
    PortMapping,
    RearPort,
    Site,
)
from users.models import User

from ..paths import cable_hops, has_partial_path, partial_paths
from ..tables import PathEndpointsColumn


def make_panel(name, site, device_type, role):
    """A one-port patch panel: front port 1 mapped to a single-position rear port."""
    panel = Device.objects.create(name=name, site=site, device_type=device_type, role=role)
    rear = RearPort.objects.create(device=panel, name='RP', type='lc', positions=1)
    front = FrontPort.objects.create(device=panel, name='FP1', type='lc', description=f'{name} fiber')
    PortMapping.objects.create(front_port=front, front_port_position=1, rear_port=rear, rear_port_position=1)
    return front, rear


def connect(a, b):
    cable = Cable(a_terminations=[a], b_terminations=[b])
    cable.clean()
    cable.save()
    return cable


class PartialTraceTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.site = Site.objects.create(name='Site 1', slug='site-1')
        manufacturer = Manufacturer.objects.create(name='Maker', slug='maker')
        cls.device_type = DeviceType.objects.create(manufacturer=manufacturer, model='Panel', slug='panel')
        cls.role = DeviceRole.objects.create(name='Patch panel', slug='patch-panel')

        cls.fp_a, rp_a = make_panel('panel-a', cls.site, cls.device_type, cls.role)
        cls.fp_b, rp_b = make_panel('panel-b', cls.site, cls.device_type, cls.role)
        cls.fp_c, _ = make_panel('panel-c', cls.site, cls.device_type, cls.role)
        connect(rp_a, rp_b)
        connect(cls.fp_b, cls.fp_c)

        cls.user = User.objects.create_superuser('admin', password='unused')

    def setUp(self):
        self.client.force_login(self.user)

    def test_walks_whole_chain(self):
        # The same chain is found from either end and from the middle.
        for port in (self.fp_a, self.fp_b, self.fp_c):
            paths = partial_paths(port)
            self.assertEqual(len(paths), 1)
            self.assertEqual(cable_hops(paths[0][1]), 2)
            self.assertTrue(has_partial_path(port))

    def test_cable_not_connected_ends_chain(self):
        # A planned patch cord is left out: the chain stops at panel B.
        self.fp_b.refresh_from_db()
        updated = Cable.objects.filter(pk=self.fp_b.cable_id).update(status='planned')
        self.assertEqual(updated, 1)
        self.fp_a.refresh_from_db()
        paths = partial_paths(self.fp_a)
        self.assertEqual(cable_hops(paths[0][1]), 1)
        self.assertNotIn('panel-c', PathEndpointsColumn().value(self.fp_a))

    def test_native_trace_button_redirects_without_native_path(self):
        response = self.client.get(reverse('dcim:frontport_trace', kwargs={'pk': self.fp_b.pk}))
        partial_url = reverse('plugins:netbox_patch_paths:frontport_trace', kwargs={'pk': self.fp_b.pk})
        self.assertRedirects(response, partial_url)

        # The partial trace page and its drawing render with NetBox's templates.
        self.assertEqual(self.client.get(partial_url).status_code, 200)
        svg = self.client.get(reverse('plugins:netbox_patch_paths:frontport_trace_svg', kwargs={'pk': self.fp_b.pk}))
        self.assertEqual(svg.status_code, 200)
        self.assertIn(b'panel-c', svg.content)

    def test_native_path_is_left_alone(self):
        # An interface at one end gives NetBox a path of its own: no redirect.
        server = Device.objects.create(name='server-1', site=self.site, device_type=self.device_type, role=self.role)
        connect(Interface.objects.create(device=server, name='eth0', type='10gbase-x-sfpp'), self.fp_a)

        response = self.client.get(reverse('dcim:frontport_trace', kwargs={'pk': self.fp_b.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertIn('server-1:eth0', PathEndpointsColumn().value(self.fp_b))

    def test_header_button_on_port_without_cable(self):
        response = self.client.get(self.fp_a.get_absolute_url())
        partial_url = reverse('plugins:netbox_patch_paths:frontport_trace', kwargs={'pk': self.fp_a.pk})
        self.assertContains(response, f'href="{partial_url}"')

    def test_column_shows_chain_ends_with_descriptions(self):
        value = PathEndpointsColumn().value(self.fp_b)
        self.assertIn('panel-a:FP1 (panel-a fiber)', value)
        # Behind panel C's front port the rear port has no cable, so the chain ends there.
        self.assertIn('panel-c:RP', value)


class MixedTrunkTest(TestCase):
    """
    A two-fiber trunk between two panels. Fiber 1 runs interface to
    interface (NetBox has a path), fiber 2 runs panel to panel only.
    """

    @classmethod
    def setUpTestData(cls):
        site = Site.objects.create(name='Site 2', slug='site-2')
        manufacturer = Manufacturer.objects.create(name='Maker 2', slug='maker-2')
        device_type = DeviceType.objects.create(manufacturer=manufacturer, model='Panel 2', slug='panel-2')
        role = DeviceRole.objects.create(name='Panel', slug='panel')

        cls.fronts, rears = {}, []
        for name in ('panel-x', 'panel-y'):
            panel = Device.objects.create(name=name, site=site, device_type=device_type, role=role)
            rear = RearPort.objects.create(device=panel, name='RP', type='lc', positions=2)
            rears.append(rear)
            for position in (1, 2):
                front = FrontPort.objects.create(device=panel, name=f'FP{position}', type='lc')
                PortMapping.objects.create(front_port=front, front_port_position=1,
                                           rear_port=rear, rear_port_position=position)
                cls.fronts[(name, position)] = front
        cls.rear = rears[0]
        connect(rears[0], rears[1])

        # Fiber 1: an interface at both ends, so NetBox has a path.
        for name in ('panel-x', 'panel-y'):
            server = Device.objects.create(name=f'{name}-server', site=site, device_type=device_type, role=role)
            connect(Interface.objects.create(device=server, name='eth0', type='10gbase-x-sfpp'),
                    cls.fronts[(name, 1)])
        # Fiber 2: a patch cord on one panel only, nothing at either end.
        cls.cord_panel = Device.objects.create(name='panel-z', site=site, device_type=device_type, role=role)
        connect(cls.fronts[('panel-x', 2)],
                FrontPort.objects.create(device=cls.cord_panel, name='FP1', type='lc'))

        cls.user = User.objects.create_superuser('admin2', password='unused')

    def setUp(self):
        self.client.force_login(self.user)

    def test_partial_fiber_still_traced(self):
        # The fiber with a full path doesn't hide the partial one beside it.
        port = self.fronts[('panel-x', 2)]
        response = self.client.get(reverse('dcim:frontport_trace', kwargs={'pk': port.pk}))
        self.assertRedirects(response, reverse('plugins:netbox_patch_paths:frontport_trace', kwargs={'pk': port.pk}))
        self.assertIn('(partial)', PathEndpointsColumn().value(port))

        # Fiber 2's far front port has no cable: it gets the header button.
        far = self.fronts[('panel-y', 2)]
        self.assertContains(self.client.get(far.get_absolute_url()),
                            reverse('plugins:netbox_patch_paths:frontport_trace', kwargs={'pk': far.pk}))

    def test_full_fiber_keeps_native_trace(self):
        port = self.fronts[('panel-x', 1)]
        response = self.client.get(reverse('dcim:frontport_trace', kwargs={'pk': port.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertIn('panel-y-server:eth0', PathEndpointsColumn().value(port))

    def test_rear_port_with_a_native_fiber_shows_native_trace(self):
        # Known limit: the trunk's own trace button shows NetBox's trace.
        response = self.client.get(reverse('dcim:rearport_trace', kwargs={'pk': self.rear.pk}))
        self.assertEqual(response.status_code, 200)
