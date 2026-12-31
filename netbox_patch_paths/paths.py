"""
Partial cable path tracing for pass-through ports.

NetBox only builds a CablePath when the path starts at an endpoint (interface,
console port, power port, ...). Chains made only of patch panels and circuits
have no CablePath at all, so the native trace shows "No paths found".

This module walks such chains itself, following cables, front/rear port
mappings and circuits the way NetBox's own tracer does. Many ports are walked
side by side, so a whole table page needs about as many queries as one port.
"""

import itertools
from collections import defaultdict

from django.contrib.contenttypes.models import ContentType

from circuits.models import CircuitTermination
from dcim.choices import LinkStatusChoices
from dcim.models import Cable, CablePath, CableTermination, FrontPort, Interface, PortMapping, RearPort
from dcim.utils import decompile_path_node, object_to_path_node
from wireless.models import WirelessLink

# How many cables to follow in each direction from a port
MAX_CABLES = 64

LINK = 'link'    # next step: follow the cable attached to the port
CROSS = 'cross'  # next step: cross the panel or circuit to its other side

# Why a trace stopped before the end of the chain
LOOP = 'loop'
LIMIT = 'limit'

# Loaded together with each port: its cable, and what its label needs
RELATED_FIELDS = ('cable', 'circuit', 'device__device_type__manufacturer', 'device__virtual_chassis')


def _unique(items):
    """De-duplicate while keeping the original order."""
    return list(dict.fromkeys(items))


def _key(obj):
    """Identifies an object of any model."""
    return obj._meta.model, obj.pk


def _connected_cable(term):
    """
    The cable on `term` if its status is Connected, else None. Planned and
    decommissioning cables are left out of partial traces: the chain ends
    at a port whose cable isn't connected.
    """
    if term.cable_id and term.cable.status == LinkStatusChoices.STATUS_CONNECTED:
        return term.cable
    return None


class Cabling:
    """
    The ports, port mappings and cable ends met so far, each loaded once.

    The load methods query for many ports at a time. cross() and follow() then
    take one step for one chain without any queries.
    """

    def __init__(self):
        self.objects = {}     # key -> object
        self._crossings = {}  # port key -> [(position, far key, far position)]
        self._cable_ends = {}  # cable ID -> {'A' or 'B': [(port key, connector, positions)]}

    def load(self, keys):
        """Load the objects that aren't loaded yet."""
        ids_by_model = defaultdict(set)
        for model, pk in keys:
            if (model, pk) not in self.objects:
                ids_by_model[model].add(pk)

        for model, ids in ids_by_model.items():
            field_names = {field.name for field in model._meta.get_fields()}
            related = [name for name in RELATED_FIELDS if name.split('__')[0] in field_names]
            queryset = model._base_manager.filter(pk__in=ids)
            if related:
                queryset = queryset.select_related(*related)
            for obj in queryset:
                self.objects[(model, obj.pk)] = obj

    def get(self, keys):
        """The loaded objects for `keys`. Objects that no longer exist are left out."""
        return [self.objects[key] for key in keys if key in self.objects]

    #
    # Through a panel or circuit
    #

    def load_crossings(self, pairs):
        """Prepare cross() for these (port, position) pairs."""
        new_ports = defaultdict(list)
        for port, _ in pairs:
            if _key(port) not in self._crossings:
                self._crossings[_key(port)] = []
                new_ports[port._meta.model].append(port)

        # Plain values: a trunk can have many more mappings than the walk needs
        for model, near, far in ((FrontPort, 'front_port', 'rear_port'), (RearPort, 'rear_port', 'front_port')):
            if new_ports[model]:
                mappings = (
                    PortMapping.objects.filter(**{f'{near}__in': new_ports[model]})
                    .order_by('front_port', 'front_port_position')
                    .values_list(f'{near}_id', f'{near}_position', f'{far}_id', f'{far}_position')
                )
                far_model = RearPort if model is FrontPort else FrontPort
                for near_id, position, far_id, far_position in mappings:
                    self._crossings[(model, near_id)].append((position, (far_model, far_id), far_position))

        # A circuit is crossed from its A side to its Z side, or back
        if terminations := new_ports[CircuitTermination]:
            sides = defaultdict(list)
            circuit_ids = {termination.circuit_id for termination in terminations}
            for pk, circuit_id in CircuitTermination.objects.filter(
                circuit__in=circuit_ids
            ).values_list('pk', 'circuit_id'):
                sides[circuit_id].append(pk)
            for termination in terminations:
                self._crossings[_key(termination)] = [
                    (None, (CircuitTermination, pk), None)
                    for pk in sides[termination.circuit_id] if pk != termination.pk
                ]

        self.load(key for port, position in pairs for key, _ in self._far_side(port, position))

    def _far_side(self, port, position):
        """
        (key, position) of the ports on the other side of `port`. The position
        only matters on a port that has more than one.
        """
        match_position = position and getattr(port, 'positions', 1) > 1
        return [
            (far_key, position if far_position is None else far_position)
            for near_position, far_key, far_position in self._crossings[_key(port)]
            if not match_position or near_position == position
        ]

    def cross(self, pairs):
        """The pairs on the other side of the panel or circuit. Empty at an endpoint such as an interface."""
        return _unique(
            (self.objects[key], far_position)
            for port, position in pairs
            for key, far_position in self._far_side(port, position)
            if key in self.objects
        )

    #
    # Along cables
    #

    def load_cables(self, pairs):
        """Prepare follow() for these (port, position) pairs."""
        cables = {cable.pk for port, _ in pairs if (cable := _connected_cable(port))}
        new_ids = cables - self._cable_ends.keys()
        if new_ids:
            for pk in new_ids:
                self._cable_ends[pk] = {'A': [], 'B': []}
            terminations = CableTermination.objects.filter(cable__in=new_ids).values_list(
                'cable_id', 'cable_end', 'termination_type_id', 'termination_id', 'connector', 'positions'
            )
            for cable_id, end, type_id, pk, connector, positions in terminations:
                if model := ContentType.objects.get_for_id(type_id).model_class():
                    self._cable_ends[cable_id][end].append(((model, pk), connector, positions or []))

        self.load(key for pk in cables for end in self._cable_ends[pk].values() for key, _, _ in end)

    def follow(self, pairs):
        """
        Follow the cables on the given pairs. Returns (cables, far pairs).

        Cables with a profile are resolved through it, so shuffles and
        breakouts map correctly. Other cables keep the position unchanged,
        like NetBox does.
        """
        cables = _unique(cable for port, _ in pairs if (cable := _connected_cable(port)))
        far_pairs = []
        for cable in cables:
            cable_pairs = [(port, position) for port, position in pairs if port.cable_id == cable.pk]
            far_end = self._cable_ends[cable.pk][cable_pairs[0][0].opposite_cable_end]
            if cable.profile:
                far_pairs.extend(self._follow_profile(cable.profile_class(), cable_pairs, far_end))
            else:
                positions = _unique(position for _, position in cable_pairs)
                far_pairs.extend(
                    (self.objects[key], position)
                    for key, _, _ in far_end if key in self.objects
                    for position in positions
                )
        return cables, _unique(far_pairs)

    def _follow_profile(self, profile, pairs, far_end):
        """The far pairs of one cable that has a profile."""
        for port, position in pairs:
            # Without a known position, follow every position the port has
            for near_position in [position] if position is not None else port.cable_positions or []:
                mapped = profile.get_mapped_position(port.cable_end, port.cable_connector, near_position)
                if mapped is None:
                    continue
                far_connector, far_position = mapped
                for key, connector, positions in far_end:
                    if connector == far_connector and far_position in positions and key in self.objects:
                        yield self.objects[key], far_position


class Walk:
    """
    One walk from `pairs` to the end of the chain.

    steps      node lists in CablePath order: [near ends], [cables], [far ends], [near ends], ...
    pairs      the (port, position) pairs where the walk is, and in the end where it stopped
    step       the next step to take
    step_back  once stopped, the first step of a walk back from `pairs`; None while walking
    cut_short  LOOP or LIMIT when the walk stopped before the end of the chain
    """

    def __init__(self, pairs, step, limit=MAX_CABLES):
        self.pairs = pairs
        self.step = step
        self.limit = limit
        self.steps = []
        self.cable_count = 0
        self.step_back = None
        self.cut_short = None
        self._seen = set()

        # Starting on a port without a cable: show it as its own segment first
        if step == CROSS:
            self._add_segment()

    def _add_segment(self, cables=(), far_pairs=()):
        self.steps.extend([
            _unique(port for port, _ in self.pairs), list(cables), _unique(port for port, _ in far_pairs)
        ])

    def advance(self, cabling):
        """Take one step."""
        if self.step == CROSS:
            far_side = cabling.cross(self.pairs)
            if far_side:
                self.pairs, self.step = far_side, LINK
            else:
                self.step_back = LINK
            return

        # Back where this walk has already been: the cabling is a loop
        place = frozenset(
            (_key(port), position if getattr(port, 'positions', 1) > 1 else None) for port, position in self.pairs
        )
        if place in self._seen:
            self.step_back, self.cut_short = CROSS, LOOP
            return
        self._seen.add(place)

        cables, far_pairs = cabling.follow(self.pairs)
        if cables and self.cable_count >= self.limit:
            self.step_back, self.cut_short = CROSS, LIMIT
            return

        # A port without a cable is shown too, and ends the walk. So does a
        # cable whose far end can't be followed, such as an empty breakout leg.
        self._add_segment(cables, far_pairs)
        self.cable_count += bool(cables)
        if far_pairs:
            self.pairs, self.step = far_pairs, CROSS
        else:
            self.step_back = CROSS


def _finish(walks, cabling):
    """Take all walks to their ends, loading what each round of steps needs together."""
    while active := [walk for walk in walks if walk.step_back is None]:
        cabling.load_crossings([pair for walk in active if walk.step == CROSS for pair in walk.pairs])
        cabling.load_cables([pair for walk in active if walk.step == LINK for pair in walk.pairs])
        for walk in active:
            walk.advance(cabling)


class PartialPath:
    """A patch panel chain from end to end."""

    def __init__(self, walk, cut_short):
        self.steps = walk.steps
        self.cable_count = walk.cable_count
        self.cut_short = cut_short

    @property
    def segments(self):
        """(near ends, cables, far ends) for each cable; no cables or far ends at an uncabled port."""
        return list(zip(*[iter(self.steps)] * 3))

    @property
    def ends(self):
        """The ports at the two ends."""
        port_steps = [ports for near, _, far in self.segments for ports in (near, far) if ports]
        return port_steps[0], port_steps[-1]

    def get_total_length(self):
        """
        NetBox's own calculation, done on a CablePath that is never saved.
        Returns (length in meters, whether every length is known).
        """
        path = [[object_to_path_node(obj) for obj in step] for step in self.steps]
        cablepath = CablePath(path=path)
        # Normally set in save()
        cablepath._nodes = list(itertools.chain(*path))
        return cablepath.get_total_length()


def partial_paths(ports, cabling=None):
    """
    Return {port: PartialPath} for the chains the given front or rear ports
    belong to. Ports whose chain has no cables are left out.

    Each chain is walked from the port to one end, then from that end back
    through the port to the other end. Walking back also finds the other
    branches where a cable end is split to several ports.
    """
    cabling = cabling or Cabling()
    cabling.load(_key(port) for port in ports)
    starts = cabling.get(_key(port) for port in ports)

    first = [Walk([(port, None)], LINK if _connected_cable(port) else CROSS) for port in starts]
    _finish(first, cabling)

    # A loop has no ends to walk back from: the first walk is the whole of it
    whole = [
        walk if walk.cut_short == LOOP
        else Walk(walk.pairs, walk.step_back, limit=walk.cable_count + MAX_CABLES)
        for walk in first
    ]
    _finish(whole, cabling)

    # Draw the trace from the end closest to the port, like NetBox draws a
    # native trace from its origin: walk once more from the other end. The
    # trace is cut short if the walk that found its start was, or its own is.
    drawn, cut_short = [], []
    for port, first_walk, walk in zip(starts, first, whole):
        start_cut = first_walk.cut_short
        position = next((i for i, step in enumerate(walk.steps) if port in step), 0)
        if walk.cut_short != LOOP and position > len(walk.steps) / 2:
            start_cut = walk.cut_short
            walk = Walk(walk.pairs, walk.step_back, limit=walk.limit)
        drawn.append(walk)
        cut_short.append(start_cut)
    _finish(drawn, cabling)

    results = {}
    for port, first_walk, walk, start_cut in zip(starts, first, drawn, cut_short):
        if not walk.cable_count:
            # The only cable leads nowhere, so there was nothing to walk back
            walk = first_walk
        if walk.cable_count:
            results[port] = PartialPath(walk, start_cut or walk.cut_short)
    return results


def fibers(port):
    """
    The ports to walk from: one front port per fiber for a rear port with
    several positions (an MPO trunk carries independent fibers), otherwise
    the port itself.
    """
    if isinstance(port, RearPort) and port.positions > 1:
        mappings = port.mappings.select_related('front_port').order_by('rear_port_position')
        if front_ports := _unique(mapping.front_port for mapping in mappings):
            return front_ports
    return [port]


def has_partial_path(port):
    """True if at least one cabled patch panel chain runs through `port`."""
    return _connected_cable(port) is not None or bool(partial_paths(fibers(port)))


def has_native_path(port):
    """True if NetBox already has at least one CablePath through this port."""
    return CablePath.objects.filter(_nodes__contains=port).exists()


def _node_keys(nodes):
    """The object keys for one step of a NetBox path."""
    for type_id, pk in map(decompile_path_node, nodes):
        if model := ContentType.objects.get_for_id(type_id).model_class():
            yield model, pk


def native_paths(ports, cabling):
    """
    Return {port: [(origins, destinations, is_split)]} for NetBox's own paths
    through the given ports. Destinations are empty on an incomplete path.
    """
    ports_by_node = {object_to_path_node(port): port for port in ports}
    paths = list(CablePath.objects.filter(_nodes__overlap=list(ports_by_node)))
    cabling.load(key for path in paths for nodes in (path.path[0], path.path[-1]) for key in _node_keys(nodes))

    results = defaultdict(list)
    for path in paths:
        origins = cabling.get(_node_keys(path.path[0]))
        destinations = cabling.get(_node_keys(path.path[-1])) if path.is_complete else []
        for node in ports_by_node.keys() & set(path._nodes):
            results[ports_by_node[node]].append((origins, destinations, path.is_split))
    return results


def interface_routes(interface_ids, cabling):
    """
    Return {interface ID: (hops, is_split)} for the interfaces that have a
    NetBox path. The hops are what the path passes after the interface: one
    list of ports for each panel or circuit, and the far end if it has one.
    """
    path_ids = dict(
        Interface.objects.filter(pk__in=interface_ids, _path__isnull=False).values_list('pk', '_path_id')
    )
    paths = CablePath.objects.in_bulk(set(path_ids.values()))

    # The steps after the interface itself; a cable or wireless link is None
    steps = {
        path.pk: [
            None if any(model in (Cable, WirelessLink) for model, _ in keys) else keys
            for keys in (list(_node_keys(nodes)) for nodes in path.path[1:])
        ]
        for path in paths.values()
    }
    cabling.load(key for path_steps in steps.values() for keys in path_steps if keys for key in keys)

    return {
        interface_id: (_hops(steps[path_id], cabling), paths[path_id].is_split)
        for interface_id, path_id in path_ids.items() if path_id in paths
    }


def _hops(steps, cabling):
    """
    One list of ports for each stretch between two cables. A panel is shown by
    its front ports, whichever side the path enters. Anything else is shown by
    where the path enters it.
    """
    hops = []
    for is_link, stretch in itertools.groupby(steps, key=lambda keys: keys is None):
        if is_link:
            continue
        ports = [cabling.get(keys) for keys in stretch]
        front_ports = [port for step in ports for port in step if isinstance(port, FrontPort)]
        if hop := front_ports or next(filter(None, ports), []):
            hops.append(hop)
    return hops
