#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""Helpers for separating existing links from planned operations."""


def is_existing_link(graph, link):
    """Return True when a directed graph edge already exists in Intel."""
    return bool(graph.edges[link].get('existing', False))


def existing_links(graph):
    """Return existing directed links in deterministic input order."""
    return sorted(
        [link for link in graph.edges if is_existing_link(graph, link)],
        key=lambda link: graph.edges[link].get('existing_order', 0))


def planned_links(graph):
    """Return links which still need to be created."""
    return [link for link in graph.edges
            if not is_existing_link(graph, link)]


def ordered_planned_links(graph):
    """Return planned links in executable field-generation order."""
    return sorted(
        planned_links(graph),
        key=lambda link: graph.edges[link]['order'])


def planned_in_degree(graph, portal):
    """Return the number of new keys required at a portal."""
    return sum(
        1 for origin, target in graph.in_edges(portal)
        if not is_existing_link(graph, (origin, target)))


def preferred_key_count(graph):
    """Count new links consuming the explicitly preferred Portal's key."""
    portal = getattr(graph, 'graph', {}).get('prefer_key_portal')
    if portal is None:
        return 0
    return planned_in_degree(graph, portal)

