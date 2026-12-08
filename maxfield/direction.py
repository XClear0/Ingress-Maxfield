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


def _solve_orientation(graph, state, prefer_current=False,
                       prefer_key_portal=None):
    """Find a legal orientation with an optional target-Portal preference."""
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
        # target of this link. One preferred key outweighs reversing every
        # reversible link, so direction stability is only a tie-breaker.
        for chosen_target, chosen_origin in ((origin, target), (target, origin)):
            if not can_originate_link(graph, chosen_origin, chosen_target):
                continue
            cost = int(prefer_current and chosen_target != target)
            if (prefer_key_portal is not None and
                    chosen_target != prefer_key_portal):
                cost += num_reversible + 1
            flow_graph.add_edge(
                edge_node, ('portal', chosen_target), capacity=1, weight=cost)

    for portal in state['portals']:
        minimum = state['minimum_targets'][portal]
        maximum = state['reversible_degree'][portal]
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


def optimize_link_directions(graph, prefer_key_portal=None):
    """Orient reversible links subject to gameplay constraints.

    Outbound limits and the link-under-field rule are hard constraints.
    An optional Portal ID maximizes new links targeting that
    Portal. Existing directions are retained when the preference is tied.

    The field tree, undirected link set, link order, and edge attributes are
    preserved. Inventory quantities do not influence the selected orientation.
    """
    if prefer_key_portal is not None and prefer_key_portal not in graph:
        raise ValueError("Preferred key Portal must be in the planning graph.")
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

    try:
        targets = _solve_orientation(
            graph, state, prefer_current=True,
            prefer_key_portal=prefer_key_portal)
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

    shortages = [
        planned_in_degree(graph, portal) -
        graph.nodes[portal].get('keys', 0)
        for portal in state['portals']]
    indegrees = [
        planned_in_degree(graph, portal)
        for portal in state['portals']]
    return {
        'flips': flips,
        'max_keys': max(shortages, default=0),
        'max_indegree': max(indegrees, default=0),
    }
