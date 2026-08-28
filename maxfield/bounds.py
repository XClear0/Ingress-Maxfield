#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""Fast mathematical upper bounds for Ingress plan AP."""

from .field import outbound_limit
from .linkstate import existing_links


AP_PER_PORTAL = 1750
AP_PER_LINK = 313
AP_PER_FIELD = 1250


def theoretical_ap_upper_bound(graph, hull_portal_count):
    """Return a safe geometric/gameplay upper bound for total new AP.

    For ``n`` non-crossing straight-line Portal vertices with ``h`` convex
    hull vertices, a triangulation has at most ``3n-h-3`` Links. A simple
    planar graph has at most ``3n-8`` three-cycles. The latter includes
    nested/separating triangles, not only the bounded faces of a geometric
    triangulation. Finally, every newly thrown Link may close at most two new
    Fields under the validated gameplay schedule.

    Existing Links and Fields earn no new AP, and existing outbound Links
    consume Portal capacity. These necessary conditions can only lower the
    ceiling, so the result remains an upper bound even when direction,
    existing-Field, or scheduling constraints make it unattainable.
    """
    portal_count = len(graph.nodes)
    hull_portal_count = int(hull_portal_count)
    if portal_count < 3:
        raise ValueError("at least three portals are required")
    if not 3 <= hull_portal_count <= portal_count:
        raise ValueError("convex hull portal count is invalid")

    retained = list(existing_links(graph))
    existing_link_count = len(retained)
    existing_field_count = len(
        getattr(graph, 'preexisting_fields', []))
    existing_portals = {
        portal for link in retained for portal in link}

    total_link_upper = 3 * portal_count - hull_portal_count - 3
    planar_new_link_upper = max(
        0, total_link_upper - existing_link_count)
    existing_outbound = {portal: 0 for portal in graph.nodes}
    for origin, _destination in retained:
        existing_outbound[origin] += 1
    outbound_new_link_upper = sum(
        max(0, outbound_limit(graph, portal) -
            existing_outbound[portal])
        for portal in graph.nodes)
    new_link_upper = min(
        planar_new_link_upper, outbound_new_link_upper)

    total_field_upper = 3 * portal_count - 8
    geometric_new_field_upper = max(
        0, total_field_upper - existing_field_count)
    new_field_upper = min(
        geometric_new_field_upper, 2 * new_link_upper)

    new_portal_count = portal_count - len(existing_portals)
    portal_ap = AP_PER_PORTAL * new_portal_count
    link_ap = AP_PER_LINK * new_link_upper
    field_ap = AP_PER_FIELD * new_field_upper
    return {
        'portal_count': portal_count,
        'hull_portal_count': hull_portal_count,
        'new_portal_count': new_portal_count,
        'existing_field_count': existing_field_count,
        'total_link_upper': total_link_upper,
        'new_link_upper': new_link_upper,
        'total_field_upper': total_field_upper,
        'new_field_upper': new_field_upper,
        'portal_ap': portal_ap,
        'link_ap': link_ap,
        'field_ap': field_ap,
        'ap': portal_ap + link_ap + field_ap,
    }
