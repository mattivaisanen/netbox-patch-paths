"""
One patch panel chain with no endpoints, checked through every part of the
plugin: the walker, the trace button redirect, the trace pages, the header
button, and the link peer column and trace button of the port tables.

    [FP-A1]          [FP-B1]          [FP-C1]
       |                |                |
    [RP-A] ==trunk== [RP-B]   [FP-B1] --cord-- [FP-C1]   [RP-C]

FP-A1 has no cable of its own; FP-B1 and FP-C1 are joined by a patch cord.
"""
import csv
import io

from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from circuits.models import Circuit, CircuitTermination, CircuitType, Provider
from core.models import ObjectType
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
from users.models import ObjectPermission, User

from ..paths import LOOP, has_partial_path, partial_paths
from ..tables import PathEndpoints
from ..views import PartialTraceSVG


def make_panel(name, site, device_type, role):
    """A one-port patch panel: front port 1 mapped to a single-position rear port."""
    panel = Device.objects.create(name=name, site=site, device_type=device_type, role=role)
    rear = RearPort.objects.create(device=panel, name='RP', type='lc', positions=1)
    front = FrontPort.objects.create(device=panel, name='FP1', type='lc')
    PortMapping.objects.create(front_port=front, front_port_position=1, rear_port=rear, rear_port_position=1)
    return front, rear


def connect(a, b):
    cable = Cable(a_terminations=[a], b_terminations=[b])
    cable.clean()
    cable.save()
    return cable


def column_value(user, port, column='link_peer', title='Link Peers / Path Endpoints'):
    """The port's cell for one column in an export of its list."""
    client = Client()
    client.force_login(user)
    # The current table view is exported, so ask for the column in the URL.
    url = reverse(f'dcim:{port._meta.model_name}_list')
    response = client.get(f'{url}?id={port.pk}&include_columns={column}&export=table')
    rows = list(csv.DictReader(io.StringIO(response.getvalue().decode())))
    return rows[0][title]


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
            self.assertEqual(partial_paths([port])[port].cable_count, 2)
            self.assertTrue(has_partial_path(port))

    def test_cable_not_connected_ends_chain(self):
        # A planned patch cord is left out: the chain stops at panel B.
        self.fp_b.refresh_from_db()
        updated = Cable.objects.filter(pk=self.fp_b.cable_id).update(status='planned')
        self.assertEqual(updated, 1)
        self.fp_a.refresh_from_db()
        self.assertEqual(partial_paths([self.fp_a])[self.fp_a].cable_count, 1)
        self.assertNotIn('panel-c', column_value(self.user, self.fp_a))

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
        connect(Interface.objects.create(device=server, name='eth0', type='10gbase-x-sfpp'),
                RearPort.objects.get(device=self.fp_c.device))

        response = self.client.get(reverse('dcim:frontport_trace', kwargs={'pk': self.fp_b.pk}))
        self.assertEqual(response.status_code, 200)

        # The path ends at panel A's front port, which has no cable: its trace buttons open NetBox's trace.
        self.assertEqual(column_value(self.user, self.fp_a), 'server-1 > eth0')
        native_url = reverse('dcim:frontport_trace', kwargs={'pk': self.fp_a.pk})
        self.assertContains(self.client.get(self.fp_a.get_absolute_url()), f'href="{native_url}"')
        tab = self.client.get(reverse('dcim:device_frontports', kwargs={'pk': self.fp_a.device_id}))
        self.assertContains(tab, f'href="{native_url}"')

    def test_interface_connection_shows_the_panels(self):
        server, switch = (
            Device.objects.create(name=name, site=self.site, device_type=self.device_type, role=self.role)
            for name in ('server-1', 'switch-1')
        )
        eth0 = Interface.objects.create(device=server, name='eth0', type='10gbase-x-sfpp')
        uplink = Interface.objects.create(device=switch, name='uplink', type='10gbase-x-sfpp')
        connect(eth0, self.fp_a)

        # The path ends at panel C: NetBox's own column would be empty.
        route = 'panel-a > FP1 -> panel-b > FP1 -> panel-c > FP1'
        self.assertEqual(column_value(self.user, eth0, 'connection', 'Connection'), route)
        tab = self.client.get(reverse('dcim:device_interfaces', kwargs={'pk': server.pk}))
        for port in (self.fp_a, self.fp_b, self.fp_c):
            self.assertContains(tab, port.get_absolute_url())

        # The far end comes last once there is one.
        connect(RearPort.objects.get(device=self.fp_c.device), uplink)
        self.assertEqual(column_value(self.user, eth0, 'connection', 'Connection'), f'{route} -> switch-1 > uplink')

        # Without permission to view cables: only what NetBox shows.
        user = User.objects.create_user('limited', password='unused')
        permission = ObjectPermission.objects.create(name='Interfaces', actions=['view'])
        permission.object_types.add(ObjectType.objects.get_for_model(Interface))
        permission.users.add(user)
        self.assertEqual(column_value(user, eth0, 'connection', 'Connection'), 'switch-1 > uplink')

    def test_header_button_on_port_without_cable(self):
        response = self.client.get(self.fp_a.get_absolute_url())
        partial_url = reverse('plugins:netbox_patch_paths:frontport_trace', kwargs={'pk': self.fp_a.pk})
        self.assertContains(response, f'href="{partial_url}"')

    def test_device_tab_trace_button(self):
        rear_c = RearPort.objects.get(device=self.fp_c.device)

        # Panel A's front port has no cable: the partial trace takes the place of the disabled button.
        tab = self.client.get(reverse('dcim:device_frontports', kwargs={'pk': self.fp_a.device_id}))
        partial_url = reverse('plugins:netbox_patch_paths:frontport_trace', kwargs={'pk': self.fp_a.pk})
        self.assertContains(tab, f'href="{partial_url}"', count=1)
        self.assertNotContains(tab, 'disabled"><i class="mdi mdi-transit-connection-variant"')
        self.assertContains(tab, rear_c.get_absolute_url())

        # Panel B's front port has a cable: its link peer and NetBox's own button.
        tab = self.client.get(reverse('dcim:device_frontports', kwargs={'pk': self.fp_b.device_id}))
        native_url = reverse('dcim:frontport_trace', kwargs={'pk': self.fp_b.pk})
        self.assertContains(tab, f'href="{native_url}"', count=1)
        self.assertContains(tab, self.fp_c.get_absolute_url())
        self.assertNotContains(tab, rear_c.get_absolute_url())

    def test_front_port_is_drawn_above_its_panel(self):
        drawing = PartialTraceSVG(partial_paths([self.fp_a])[self.fp_a])
        drawing.render()
        tops = {node.object: node.box['y'] for node in drawing.parent_objects + drawing.terminations}
        rear = RearPort.objects.get(device=self.fp_a.device)
        self.assertLess(tops[self.fp_a], tops[self.fp_a.device])
        self.assertLess(tops[self.fp_a.device], tops[rear])

    def test_column_shows_link_peer_or_chain_ends(self):
        self.assertEqual(column_value(self.user, self.fp_b), 'panel-c > FP1')

        # Behind panel C's front port the rear port has no cable, so the chain ends there.
        # The other end is the port itself, which is left out.
        self.assertEqual(column_value(self.user, self.fp_a), 'panel-c > RP (incomplete)')

    def test_circuit_is_crossed(self):
        # panel-c's trunk ends at a circuit; the chain goes on at its other side.
        provider = Provider.objects.create(name='Provider', slug='provider')
        circuit_type = CircuitType.objects.create(name='Dark fiber', slug='dark-fiber')
        circuit = Circuit.objects.create(cid='CID-1', provider=provider, type=circuit_type)
        sides = [CircuitTermination.objects.create(circuit=circuit, term_side=side, termination=self.site)
                 for side in 'AZ']
        fp_d, rp_d = make_panel('panel-d', self.site, self.device_type, self.role)
        connect(RearPort.objects.get(device=self.fp_c.device), sides[0])
        connect(sides[1], rp_d)

        self.assertIn('panel-d > FP1', column_value(self.user, self.fp_a))
        self.assertIn('panel-a > FP1', column_value(self.user, fp_d))
        svg = self.client.get(reverse('plugins:netbox_patch_paths:frontport_trace_svg', kwargs={'pk': self.fp_a.pk}))
        self.assertIn(b'panel-d', svg.content)

    def test_loop_is_shown_once(self):
        fp_d, rp_d = make_panel('panel-d', self.site, self.device_type, self.role)
        fp_e, rp_e = make_panel('panel-e', self.site, self.device_type, self.role)
        connect(rp_d, rp_e)
        connect(fp_d, fp_e)

        path = partial_paths([fp_d])[fp_d]
        self.assertEqual((path.cable_count, path.cut_short), (2, LOOP))
        response = self.client.get(reverse('plugins:netbox_patch_paths:frontport_trace', kwargs={'pk': fp_d.pk}))
        self.assertContains(response, 'The cables form a loop')

    def test_trunk_without_mappings_on_unnamed_device(self):
        ports = []
        for _ in range(2):
            device = Device.objects.create(site=self.site, device_type=self.device_type, role=self.role)
            ports.append(RearPort.objects.create(device=device, name='Trunk', type='mpo', positions=12))
        connect(*ports)

        response = self.client.get(reverse('dcim:rearport_trace', kwargs={'pk': ports[0].pk}), follow=True)
        self.assertContains(response, 'Trace Completed')
        self.assertContains(response, 'Maker Panel')
        self.assertNotContains(response, 'None:Trunk')

    def test_limited_user(self):
        # A user who may only see panel-a's site.
        other_site = Site.objects.create(name='Site 9', slug='site-9')
        Device.objects.filter(pk=self.fp_a.device_id).update(site=other_site)
        user = User.objects.create_user('limited', password='unused')

        def allow(model, constraints=None):
            permission = ObjectPermission.objects.create(
                name=model.__name__, actions=['view'], constraints=constraints
            )
            permission.object_types.add(ObjectType.objects.get_for_model(model))
            permission.users.add(user)

        for model in (FrontPort, RearPort):
            allow(model, {'device__site__slug': 'site-9'})
        rear = RearPort.objects.get(device=self.fp_c.device)

        # Without permission to view cables: no path, and no trace button.
        page = reverse('dcim:frontport_list') + '?include_columns=link_peer'
        partial_url = reverse('plugins:netbox_patch_paths:frontport_trace', kwargs={'pk': self.fp_a.pk})
        self.assertEqual(column_value(user, self.fp_a), '')
        self.client.force_login(user)
        self.assertNotContains(self.client.get(page), partial_url)

        # With it: the far end is named, but has no link.
        allow(Cable)
        self.assertIn('panel-c > RP', column_value(user, self.fp_a))
        response = self.client.get(page)
        self.assertContains(response, partial_url)
        self.assertNotContains(response, rear.get_absolute_url())

    def test_queries_do_not_grow_with_rows(self):
        def count_queries(ports):
            with CaptureQueriesContext(connection) as queries:
                PathEndpoints([port.pk for port in ports], self.user)
            return len(queries)

        few = count_queries([self.fp_a])
        for number in range(3):
            fronts = [make_panel(f'extra-{number}-{side}', self.site, self.device_type, self.role) for side in 'ab']
            connect(fronts[0][1], fronts[1][1])
        self.assertLessEqual(count_queries(FrontPort.objects.all()), few)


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

        # Fiber 2's far front port has no cable: it shows the path ends and gets the header button.
        far = self.fronts[('panel-y', 2)]
        self.assertIn('(incomplete)', column_value(self.user, far))
        self.assertContains(self.client.get(far.get_absolute_url()),
                            reverse('plugins:netbox_patch_paths:frontport_trace', kwargs={'pk': far.pk}))

    def test_full_fiber_keeps_native_trace(self):
        port = self.fronts[('panel-x', 1)]
        response = self.client.get(reverse('dcim:frontport_trace', kwargs={'pk': port.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(column_value(self.user, port), 'panel-x-server > eth0')

    def test_split_path_is_not_shown_as_unconnected(self):
        # panel-w leads to the middle of a trunk: NetBox can't choose a fiber.
        site, device_type, role = self.cord_panel.site, self.cord_panel.device_type, self.cord_panel.role
        front, rear = make_panel('panel-w', site, device_type, role)
        trunk = RearPort.objects.create(device=self.cord_panel, name='Trunk', type='mpo', positions=2)
        for position in (1, 2):
            fiber = FrontPort.objects.create(device=self.cord_panel, name=f'Fiber {position}', type='lc')
            PortMapping.objects.create(front_port=fiber, front_port_position=1,
                                       rear_port=trunk, rear_port_position=position)
        connect(rear, trunk)
        server = Device.objects.create(name='server-w', site=site, device_type=device_type, role=role)
        interface = Interface.objects.create(device=server, name='eth0', type='10gbase-x-sfpp')
        connect(interface, front)

        self.assertEqual(PathEndpoints([front.pk], self.user).native[front.pk], [([interface], [], True)])

    def test_rear_port_with_a_native_fiber_shows_native_trace(self):
        # Known limit: the trunk's own trace button shows NetBox's trace.
        response = self.client.get(reverse('dcim:rearport_trace', kwargs={'pk': self.rear.pk}))
        self.assertEqual(response.status_code, 200)
