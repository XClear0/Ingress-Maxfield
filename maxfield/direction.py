#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""Optimize reversible link directions without changing field geometry."""

import networkx as nx

from .field import can_originate_link, outbound_limit
from .linkstate import (is_existing_link, ordered_planned_links,
                        planned_in_degree)


class DirectionError(ValueError):
    """Raised when no valid orientation exists for a generated graph."""


def _direction_state(graph):
    """Collect the fixed and reversible degree contributions."""
    portals = list(graph.nodes)
    reversible = []
    fixed_in = {portal: 0 for portal in portals}
    fixed_out = {portal: 0 for portal in portals}
    existing_out = {portal: 0 for portal in portals}
    reversible_degree = {portal: 0 for portal in portals}

    ordered_edges = sorted(
        graph.edges,
        key=lambda edge: graph.edges[edge]['order'])
    for edge in ordered_edges:
        origin, target = edge
        attributes = dict(graph.edges[edge])
        if is_existing_link(graph, edge):
            # Existing outgoing links consume capacity, but existing incoming
            # links need no new key and must never be reoriented.
            existing_out[origin] += 1
            continue
        if attributes['reversible']:
            reversible.append((origin, target, attributes))
            reversible_degree[origin] += 1
            reversible_degree[target] += 1
        else:
            if not can_originate_link(graph, origin, target):
                raise DirectionError(
                    "Planned Link {0} is too long to originate under an "
                    "existing field.".format(edge))
            fixed_out[origin] += 1
            fixed_in[target] += 1

    minimum_targets = {}
    for portal in portals:
        remaining_outbound = max(
            0, outbound_limit(graph, portal)-existing_out[portal])
        if fixed_out[portal] > remaining_outbound:
            raise DirectionError(
                "Portal {0} has no capacity for its fixed planned outbound "
                "links.".format(portal))
        # A reversible edge that does not target this portal must originate
        # here. Force enough incident edges to target the portal to retain
        # the outbound-link limit.
        minimum_targets[portal] = max(
            0,
            fixed_out[portal] + reversible_degree[portal] -
            remaining_outbound)

    return {
        'portals': portals,
        'reversible': reversible,
        'fixed_in': fixed_in,
        'fixed_out': fixed_out,
        'existing_out': existing_out,
        'reversible_degree': reversible_degree,
        'minimum_targets': minimum_targets,
    }


def _solve_orientation(graph, state, max_key_shortage,
                       max_indegree=None, prefer_current=False):
    """Solve one bounded orientation feasibility/min-cost problem."""
    reversible = state['reversible']
    num_reversible = len(reversible)
    if not reversible:
        return {}

    flow_graph = nx.DiGraph()
    sink = ('sink',)
    total_minimum = 0

    for index, (origin, target, _) in enumerate(reversible):
        edge_node = ('edge', index)
        flow_graph.add_node(edge_node, demand=-1)
        # Sending the unit of flow to a portal means that portal is the
        # target of this link. In the final solve, prefer the current
        # direction when all primary objectives are tied.
        if can_originate_link(graph, target, origin):
            flow_graph.add_edge(
                edge_node, ('portal', origin), capacity=1,
                weight=1 if prefer_current else 0)
        if can_originate_link(graph, origin, target):
            flow_graph.add_edge(
                edge_node, ('portal', target), capacity=1, weight=0)

    for portal in state['portals']:
        minimum = state['minimum_targets'][portal]
        maximum = min(
            state['reversible_degree'][portal],
            max_key_shortage + graph.nodes[portal].get('keys', 0) -
            state['fixed_in'][portal])
        if max_indegree is not None:
            maximum = min(
                maximum,
                max_indegree - state['fixed_in'][portal])
        if maximum < minimum:
            raise nx.NetworkXUnfeasible

        # network_simplex has no lower-bound edge primitive. Transform the
        # lower bound on portal->sink into node demands. The residual edge
        # then carries between zero and maximum-minimum additional units.
        portal_node = ('portal', portal)
        flow_graph.add_node(portal_node, demand=minimum)
        flow_graph.add_edge(
            portal_node, sink, capacity=maximum-minimum, weight=0)
        total_minimum += minimum

    if total_minimum > num_reversible:
        raise nx.NetworkXUnfeasible
    flow_graph.add_node(
        sink, demand=num_reversible-total_minimum)

    _, flow = nx.network_simplex(flow_graph)
    targets = {}
    for index, (origin, target, _) in enumerate(reversible):
        edge_node = ('edge', index)
        if flow[edge_node].get(('portal', origin), 0):
            targets[index] = origin
        else:
            targets[index] = target
    return targets


def _minimum_feasible(low, high, feasible):
    """Return the minimum integer in an inclusive feasible range."""
    while low < high:
        middle = (low + high) // 2
        try:
            feasible(middle)
        except nx.NetworkXUnfeasible:
            low = middle + 1
        else:
            high = middle
    # Confirm the final bound and surface a clear error if the graph itself
    # was already inconsistent.
    feasible(low)
    return low


def optimize_link_directions(graph):
    """Orient reversible links to minimize key pressure exactly.

    The primary objective is the maximum number of additional keys needed
    at any portal (in-degree minus keys already held). The secondary
    objective is maximum raw in-degree. Outbound limits are hard
    constraints. Among equally good solutions, existing directions are
    retained where possible so link-order optimization remains stable.

    The field tree, undirected link set, link order, and edge attributes are
    preserved. A summary dictionary is returned for diagnostics.
    """
    state = _direction_state(graph)
    reversible = state['reversible']
    if not reversible:
        shortages = [
            planned_in_degree(graph, portal) -
            graph.nodes[portal].get('keys', 0)
            for portal in state['portals']]
        indegrees = [planned_in_degree(graph, portal)
                     for portal in state['portals']]
        return {
            'flips': 0,
            'max_keys': max(shortages, default=0),
            'max_indegree': max(indegrees, default=0),
        }

    minimum_shortage = max(
        state['fixed_in'][portal] + state['minimum_targets'][portal] -
        graph.nodes[portal].get('keys', 0)
        for portal in state['portals'])
    maximum_shortage = max(
        state['fixed_in'][portal] + state['reversible_degree'][portal] -
        graph.nodes[portal].get('keys', 0)
        for portal in state['portals'])
    try:
        best_shortage = _minimum_feasible(
            minimum_shortage,
            maximum_shortage,
            lambda bound: _solve_orientation(graph, state, bound))

        minimum_indegree = max(
            state['fixed_in'][portal] + state['minimum_targets'][portal]
            for portal in state['portals'])
        maximum_indegree = max(
            state['fixed_in'][portal] + state['reversible_degree'][portal]
            for portal in state['portals'])
        best_indegree = _minimum_feasible(
            minimum_indegree,
            maximum_indegree,
            lambda bound: _solve_orientation(
                graph, state, best_shortage, max_indegree=bound))

        targets = _solve_orientation(
            graph, state, best_shortage, max_indegree=best_indegree,
            prefer_current=True)
    except nx.NetworkXUnfeasible as error:
        raise DirectionError(
            "No link orientation satisfies the outbound limits.") from error

    flips = 0
    for index, (origin, target, attributes) in enumerate(reversible):
        chosen_target = targets[index]
        if chosen_target == target:
            continue
        graph.remove_edge(origin, target)
        graph.add_edge(target, origin, **attributes)
        flips += 1

    if hasattr(graph, 'link_order'):
        # Earlier reordering may also have reversed links without updating
        # this construction-time list. Rebuild it from the authoritative
        # edge order so every stored tuple has the final direction.
        graph.link_order = ordered_planned_links(graph)

    return {
        'flips': flips,
        'max_keys': best_shortage,
        'max_indegree': best_indegree,
    }
