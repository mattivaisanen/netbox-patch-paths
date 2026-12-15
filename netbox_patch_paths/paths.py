"""
Partial cable path tracing for pass-through ports.

NetBox only builds a CablePath when the path starts at an endpoint (interface,
console port, circuit termination, ...). Chains made only of patch panels have
no CablePath at all, so the native trace shows "No paths found".

This module walks such chains itself, following cables and front/rear port
mappings the same way NetBox's own tracer does, and returns an *unsaved*
CablePath. Because it is a real CablePath instance (just never saved), NetBox's
own trace template and SVG renderer can display it unchanged.
"""

import itertools

from django.db.models import Q

from dcim.choices import LinkStatusChoices
from dcim.models import CablePath, FrontPort, PortMapping, RearPort
from dcim.utils import object_to_path_node

# Safety limit for broken or looped cabling
MAX_HOPS = 64

LINK = 'link'  # next step: follow the cable attached to the port
MAP = 'map'    # next step: follow the front/rear port mapping inside the panel


def _unique(items):
    """De-duplicate while keeping the original order."""
    return list(dict.fromkeys(items))


def _connected_cable(term):
    """
    The cable on `term` if its status is Connected, else None. Planned and
    decommissioning cables are left out of partial traces: the chain ends
    at a port whose cable isn't connected.
    """
    if term.cable_id and term.cable.status == LinkStatusChoices.STATUS_CONNECTED:
        return term.cable
    return None


def has_native_path(port):
    """True if NetBox already has at least one CablePath through this port."""
    return CablePath.objects.filter(_nodes__contains=port).exists()


def _map_through(pairs):
    """
    Follow pass-through ports to their counterpart on the same device
    (front port -> rear port, or rear port -> front port).

    `pairs` is a list of (port, position). The position is only used to pick
    the right mapping when the port has more than one position.
    """
    q = Q()
    direction = None
    for port, pos in pairs:
        if isinstance(port, FrontPort):
            direction = 'front'
            q |= Q(front_port=port, **({'front_port_position': pos} if pos and port.positions > 1 else {}))
        elif isinstance(port, RearPort):
            direction = 'rear'
            q |= Q(rear_port=port, **({'rear_port_position': pos} if pos and port.positions > 1 else {}))
    if direction is None:
        # Not a pass-through port (e.g. an interface): the chain ends here
        return []

    mappings = (
        PortMapping.objects.filter(q)
        .select_related('front_port__device', 'rear_port__device')
        .order_by('front_port', 'front_port_position')
    )
    if direction == 'front':
        return _unique((m.rear_port, m.rear_port_position) for m in mappings)
    return _unique((m.front_port, m.front_port_position) for m in mappings)


def _follow_cables(pairs):
    """
    Follow the cables attached to the given (termination, position) pairs.

    Returns (cables, far_pairs). Cables with a profile (NetBox 4.5+) are
    resolved through the profile so shuffles and breakouts map correctly;
    cables without a profile keep the position unchanged, like NetBox does.
    """
    cables = _unique(cable for term, _ in pairs if (cable := _connected_cable(term)))
    far_pairs = []

    for cable in cables:
        cable_pairs = [(t, p) for t, p in pairs if t.cable_id == cable.pk]

        if cable.profile:
            lookup = []
            for term, pos in cable_pairs:
                cable_positions = term.cable_positions or []
                if pos is not None and pos in cable_positions:
                    lookup.append((term, pos))
                elif pos is None and cable_positions:
                    lookup.extend((term, cp) for cp in cable_positions)
                else:
                    lookup.append((term, pos))
            for peer, new_pos in cable.profile_class().get_peer_terminations(lookup):
                if peer is not None:
                    far_pairs.append((peer, new_pos))
        else:
            positions = _unique(p for _, p in cable_pairs)
            near_end = cable_pairs[0][0].cable_end
            far_terms = cable.b_terminations if near_end == 'A' else cable.a_terminations
            far_pairs.extend((term, pos) for term in far_terms for pos in positions)

    return cables, _unique(far_pairs)


def _walk(pairs, step):
    """
    Walk from `pairs` until the chain ends.

    Returns (steps, end_pairs, step_back):
      steps      list of node lists in CablePath order:
                 [near ends], [cables], [far ends], [near ends], ...
      end_pairs  the (termination, position) pairs where the walk stopped
      step_back  the first step to take when walking back from end_pairs
    """
    steps = []
    seen = set()

    # Starting on a port without a cable: show it as its own segment first
    if step == MAP:
        steps.extend([_unique(t for t, _ in pairs), [], []])

    for _ in range(MAX_HOPS):
        if step == MAP:
            mapped = _map_through(pairs)
            if not mapped:
                return steps, pairs, LINK
            pairs, step = mapped, LINK
            continue

        # step == LINK
        terms = _unique(t for t, _ in pairs)
        cables, far_pairs = _follow_cables(pairs)
        if not cables:
            # Uncabled (or marked connected) port: show it and stop here
            steps.extend([terms, [], []])
            return steps, pairs, MAP

        steps.extend([terms, cables, _unique(t for t, _ in far_pairs)])
        if not far_pairs:
            # Cable without a resolvable far end (e.g. an empty breakout leg)
            return steps, pairs, LINK

        # Stop on cabling loops
        key = frozenset((t._meta.label, t.pk, p) for t, p in far_pairs)
        if key in seen:
            break
        seen.add(key)

        pairs, step = far_pairs, MAP

    return steps, pairs, MAP


def _to_cablepath(steps):
    """Wrap a list of node lists in an unsaved CablePath instance."""
    path = [[object_to_path_node(obj) for obj in step] for step in steps]
    # Pad to whole (near, link, far) segments like PathEndpoint.trace() does
    while len(path) % 3:
        path.append([])

    cables = [obj for step in steps[1::3] for obj in step]
    cablepath = CablePath(
        path=path,
        is_complete=False,
        is_active=all(c.status == LinkStatusChoices.STATUS_CONNECTED for c in cables),
        is_split=False,
    )
    # Normally set in save(); needed by get_total_length()
    cablepath._nodes = list(itertools.chain(*path))
    return cablepath


def partial_path(port):
    """
    Return an unsaved CablePath covering the whole patch panel chain that
    `port` belongs to, or None if the chain contains no cables at all.

    The chain is walked twice: first from `port` to one end, then from that
    end all the way back through `port` to the other end.
    """
    first_step = LINK if _connected_cable(port) else MAP
    _, end_pairs, step_back = _walk([(port, None)], first_step)
    steps, other_end, other_step_back = _walk(end_pairs, step_back)

    # Draw the trace from the end closest to the clicked port, like NetBox
    # draws a native trace from its origin: walk once more from the other end.
    position = next((i for i, step in enumerate(steps) if port in step), 0)
    if position > len(steps) / 2:
        steps, _, _ = _walk(other_end, other_step_back)

    if not any(steps[1::3]):
        return None
    return _to_cablepath(steps)


def _fibers(port):
    """
    The ports to walk from: one front port per fiber for a rear port with
    several positions (an MPO trunk carries independent fibers), otherwise
    the port itself.
    """
    if isinstance(port, RearPort) and port.positions > 1:
        mappings = port.mappings.select_related('front_port').order_by('rear_port_position')
        return _unique(m.front_port for m in mappings)
    return [port]


def has_partial_path(port):
    """True if at least one cabled patch panel chain runs through `port`. Stops at the first one."""
    return any(partial_path(fiber) is not None for fiber in _fibers(port))


def partial_paths(port):
    """
    Return a list of (key, CablePath) for the chains through `port`.

    A rear port with several positions carries several independent fibers,
    so it gets one path per mapped front port. The key is the front port's
    ID and is used by the trace page to switch between them.
    """
    results = []
    for fiber in _fibers(port):
        path = partial_path(fiber)
        if path is not None:
            results.append((fiber.pk, path))
    return results


def cable_hops(cablepath):
    """Number of cable segments (padding segments for uncabled ends excluded)."""
    return sum(1 for links in cablepath.path[1::3] if links)


def path_ends(cablepath):
    """Return the objects at the two ends of a (partial) path."""
    steps = [step for step in cablepath.path_objects if step]
    if not steps:
        return [], []
    return steps[0], steps[-1]
