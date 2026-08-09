#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""Beam-search planning for recursive field splitters."""

import itertools

import numpy as np

from .field import Field, outbound_limit
from .linkstate import existing_links


def _edge(portal1, portal2):
    """Return a stable undirected edge tuple."""
    if portal1 < portal2:
        return (portal1, portal2)
    return (portal2, portal1)


def _inside_triangle(vertices, portal, portals_gno):
    """Return True when a portal lies strictly inside a triangle."""
    a, b, c = portals_gno[list(vertices)]
    point = portals_gno[portal]

    def cross(start, end, test):
        return ((end[0]-start[0])*(test[1]-start[1]) -
                (end[1]-start[1])*(test[0]-start[0]))

    sides = (cross(a, b, point),
             cross(b, c, point),
             cross(c, a, point))
    return (all(side > 0 for side in sides) or
            all(side < 0 for side in sides))


def _partition_contents(vertices, contents, splitter, portals_gno):
    """Partition a triangle's remaining portals among its children."""
    anchor, vertex1, vertex2 = vertices
    children = [
        (splitter, vertex1, vertex2),
        (anchor, vertex1, splitter),
        (anchor, vertex2, splitter),
    ]
    child_contents = [[] for _ in children]

    for portal in contents:
        if portal == splitter:
            continue
        matches = [
            index for index, child in enumerate(children)
            if _inside_triangle(child, portal, portals_gno)]
        # Maxfield assumes no three portals are collinear. Reject a beam
        # branch rather than silently losing a portal if input precision
        # violates that assumption.
        if len(matches) != 1:
            return None
        child_contents[matches[0]].append(portal)
    return children, child_contents


def _state_score(state, graph):
    """Score a partial split tree by executability-oriented lower bounds."""
    degrees = {portal: 0 for portal in graph.nodes}
    for portal1, portal2 in state['edges']:
        if (portal1, portal2) in state['existing_edges']:
            continue
        degrees[portal1] += 1
        degrees[portal2] += 1

    # At least degree-outbound_limit incident links must target a portal.
    unavoidable_shortage = max(
        max(0, degrees[portal] -
            max(0, outbound_limit(graph, portal)-
                graph.out_degree(portal))) -
        graph.nodes[portal].get('keys', 0)
        for portal in graph.nodes)

    # Half of the incident links is a useful orientation-neutral estimate
    # of balanced key pressure. Exact direction optimization runs later.
    estimated_shortages = {
        portal: ((degrees[portal]+1)//2 -
                 graph.nodes[portal].get('keys', 0))
        for portal in graph.nodes}
    max_estimated_shortage = max(estimated_shortages.values())
    squared_shortage = sum(
        max(0, shortage)**2
        for shortage in estimated_shortages.values())
    max_degree = max(degrees.values())
    largest_pending = max(
        (len(item[2]) for item in state['pending']), default=0)

    return (unavoidable_shortage,
            max_estimated_shortage,
            max_degree,
            squared_shortage,
            state['imbalance'],
            largest_pending,
            state['tie'])


def _materialize(vertices, exterior, splits, portals_gno, contents_cache):
    """Build a Field tree from a splitter mapping."""
    field = Field(vertices, exterior=exterior)
    field.get_contents(portals_gno, contents_cache)
    splitter = splits.get(tuple(vertices))
    if splitter is None:
        return field

    field.split(splitter=splitter)
    field.children = [
        _materialize(child.vertices, child.exterior,
                     splits, portals_gno, contents_cache)
        for child in field.children]
    return field


def plan_field_splits(field, graph, portals_gno, beam_width=8,
                      max_branch_candidates=24):
    """Return the best complete splitter trees found by beam search.

    Every returned tree uses exactly the same outer triangle and interior
    portals. Only recursive splitter choices differ, so link and field counts
    (and therefore AP) are unchanged. Empty output means the caller should
    use the original randomized construction as a fallback.
    """
    if beam_width < 1:
        return []
    contents_cache = graph.graph.setdefault('_field_contents_cache', {})
    if not field.contents:
        field.get_contents(portals_gno, contents_cache)
    if not field.contents:
        return [field]

    initial_edges = {
        _edge(origin, target) for origin, target in graph.edges}
    initial_existing_edges = {
        _edge(origin, target) for origin, target in existing_links(graph)}
    initial_edges.update(
        _edge(portal1, portal2)
        for portal1, portal2 in itertools.combinations(field.vertices, 2))
    states = [{
        'pending': [(tuple(field.vertices), field.exterior,
                     tuple(field.contents))],
        'splits': {},
        'edges': initial_edges,
        'existing_edges': initial_existing_edges,
        'imbalance': 0,
        'tie': float(np.random.random()),
    }]

    while states and states[0]['pending']:
        next_states = []
        for state in states:
            # Expanding the most populated leaf first exposes degree and
            # balance problems early, which makes a narrow beam effective.
            pending_index = max(
                range(len(state['pending'])),
                key=lambda index: len(state['pending'][index][2]))
            vertices, _exterior, contents = \
                state['pending'][pending_index]

            splitters = list(contents)
            if len(splitters) > max_branch_candidates:
                splitters = list(np.random.choice(
                    splitters, size=max_branch_candidates, replace=False))

            for splitter in splitters:
                partition = _partition_contents(
                    vertices, contents, splitter, portals_gno)
                if partition is None:
                    continue
                children, child_contents = partition

                pending = list(state['pending'])
                pending.pop(pending_index)
                child_exteriors = (True, False, False)
                pending.extend([
                    (tuple(child), child_exterior,
                     tuple(interior_portals))
                    for child, child_exterior, interior_portals in zip(
                        children, child_exteriors, child_contents)
                    if interior_portals])

                splits = dict(state['splits'])
                splits[tuple(vertices)] = splitter
                edges = set(state['edges'])
                for vertex in vertices:
                    edges.add(_edge(splitter, vertex))
                child_sizes = [len(items) for items in child_contents]
                imbalance = (state['imbalance'] +
                             (max(child_sizes)-min(child_sizes))**2)
                next_states.append({
                    'pending': pending,
                    'splits': splits,
                    'edges': edges,
                    'existing_edges': state['existing_edges'],
                    'imbalance': imbalance,
                    'tie': float(np.random.random()),
                })

        if not next_states:
            return []
        next_states.sort(key=lambda state: _state_score(state, graph))
        states = next_states[:beam_width]

    states.sort(key=lambda state: _state_score(state, graph))
    return [
        _materialize(field.vertices, field.exterior,
                     state['splits'], portals_gno, contents_cache)
        for state in states]
