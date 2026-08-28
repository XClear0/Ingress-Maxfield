#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""Topology and execution-order optimization for existing-Link plans."""

import math
import multiprocessing as mp
import random
import time

from . import geometry
from .linkstate import (existing_links, is_existing_link,
                        ordered_planned_links)
from .rules import link_allowed_under_field


def edge_id(portal1, portal2):
    """Return a direction-independent, deterministically ordered edge."""
    return tuple(sorted((int(portal1), int(portal2))))


def edge_sets(graph):
    """Return undirected existing and planned edge sets."""
    retained = {edge_id(*link) for link in existing_links(graph)}
    planned = {
        edge_id(*link) for link in graph.edges
        if not is_existing_link(graph, link)}
    return retained, planned


def adjacency(num_portals, edges):
    """Build an undirected adjacency mapping for an edge collection."""
    result = {portal: set() for portal in range(num_portals)}
    for portal1, portal2 in edges:
        result[portal1].add(portal2)
        result[portal2].add(portal1)
    return result


def triangle_set(num_portals, edges):
    """Return every three-edge triangle in an undirected graph."""
    neighbors = adjacency(num_portals, edges)
    triangles = set()
    for portal1 in range(num_portals):
        for portal2 in neighbors[portal1]:
            if portal2 <= portal1:
                continue
            for portal3 in neighbors[portal1] & neighbors[portal2]:
                if portal3 > portal2:
                    triangles.add((portal1, portal2, portal3))
    return triangles


def _planar_faces(num_portals, edges, portals_gno):
    """Trace faces in a straight-line planar embedding."""
    neighbors = adjacency(num_portals, edges)
    ordered_neighbors = {}
    for portal in range(num_portals):
        x_coord, y_coord = portals_gno[portal]
        ordered_neighbors[portal] = sorted(
            neighbors[portal],
            key=lambda neighbor: math.atan2(
                portals_gno[neighbor, 1] - y_coord,
                portals_gno[neighbor, 0] - x_coord))

    seen = set()
    faces = []
    for origin in range(num_portals):
        for destination in neighbors[origin]:
            start = (origin, destination)
            if start in seen:
                continue
            face = []
            current = start
            while current not in seen:
                seen.add(current)
                portal1, portal2 = current
                face.append(portal1)
                around = ordered_neighbors[portal2]
                previous_index = around.index(portal1)
                current = (
                    portal2,
                    around[(previous_index - 1) % len(around)])
            if current == start:
                faces.append(tuple(face))
    return faces


def _flip_candidates(num_portals, retained_edges, edges,
                     portals_gno, portals_dists):
    """Return legal diagonal flips and their exact triangle-count delta."""
    neighbors = adjacency(num_portals, edges)
    edge_faces = {}
    for face in _planar_faces(num_portals, edges, portals_gno):
        if len(face) != 3:
            continue
        for index in range(3):
            link = edge_id(face[index], face[(index + 1) % 3])
            edge_faces.setdefault(link, []).append(face)

    candidates = []
    for old_link, adjacent_faces in edge_faces.items():
        if old_link in retained_edges or len(adjacent_faces) != 2:
            continue
        opposites = [
            next(portal for portal in face if portal not in old_link)
            for face in adjacent_faces]
        new_link = edge_id(*opposites)
        if new_link[0] == new_link[1] or new_link in edges:
            continue

        # The opposite diagonal stays inside the two adjacent faces exactly
        # when it properly crosses the old diagonal.
        if not geometry.links_cross(portals_gno, new_link, old_link):
            continue

        # Removing old_link destroys every triangle containing that edge.
        # Adding new_link creates one for every current common neighbor of
        # its endpoints. The old edge does not affect those neighborhoods,
        # so this is the exact delta without rebuilding all triangle sets.
        delta = (
            len(neighbors[new_link[0]] & neighbors[new_link[1]]) -
            len(neighbors[old_link[0]] & neighbors[old_link[1]]))
        candidates.append((
            delta, old_link, new_link,
            int(portals_dists[new_link])))
    return candidates


def schedule_topology(num_portals, retained_edges, planned_edges,
                      portals_dists):
    """Find an order in which no planned Link completes over two Fields.

    Edges which participate in many final triangles are built early, before
    their neighboring spokes can make them an invalid multi-Field closing
    Link. Distance is only a deterministic tie breaker here; route continuity
    is optimized after link directions are known.
    """
    final_edges = set(retained_edges) | set(planned_edges)
    final_neighbors = adjacency(num_portals, final_edges)
    built_neighbors = adjacency(num_portals, retained_edges)
    remaining = set(planned_edges)
    schedule = []

    while remaining:
        eligible = []
        for link in remaining:
            portal1, portal2 = link
            common = built_neighbors[portal1] & built_neighbors[portal2]
            if len(common) > 2:
                continue
            incidence = len(
                final_neighbors[portal1] & final_neighbors[portal2])
            eligible.append((
                -incidence,
                len(common),
                int(portals_dists[portal1, portal2]),
                link,
                tuple(sorted(common))))

        if not eligible:
            return None
        _, _, _, link, common = min(eligible)
        portal1, portal2 = link
        remaining.remove(link)
        built_neighbors[portal1].add(portal2)
        built_neighbors[portal2].add(portal1)
        schedule.append((link, common))

    return schedule


def improve_topology(num_portals, retained_edges, planned_edges,
                     portals_gno, portals_dists, max_flips=64):
    """Increase triangle count through legal, executable positive flips.

    Only planned diagonals may be replaced. Each accepted flip preserves the
    retained Intel state and edge count, introduces no crossing, increases the
    number of three-edge triangles, and leaves the complete topology
    schedulable under the two-Fields-per-Link invariant.
    """
    retained_edges = set(retained_edges)
    edges = retained_edges | set(planned_edges)
    initial_triangles = len(triangle_set(num_portals, edges))
    flips = []

    for _ in range(max_flips):
        candidates = [
            (-delta, old_link, new_link, distance)
            for delta, old_link, new_link, distance in _flip_candidates(
                num_portals, retained_edges, edges,
                portals_gno, portals_dists)
            if delta > 0]

        if not candidates:
            break
        selected = None
        for candidate in sorted(candidates):
            _, old_link, new_link, _ = candidate
            trial_edges = (edges - {old_link}) | {new_link}
            if schedule_topology(
                    num_portals, retained_edges,
                    trial_edges - retained_edges,
                    portals_dists) is not None:
                selected = candidate
                break
        if selected is None:
            break
        negative_delta, old_link, new_link, _ = selected
        edges.remove(old_link)
        edges.add(new_link)
        flips.append({
            'removed': old_link,
            'added': new_link,
            'triangle_gain': -negative_delta,
        })

    final_planned = edges - retained_edges
    final_triangles = len(triangle_set(num_portals, edges))
    return final_planned, {
        'flips': flips,
        'triangle_gain': final_triangles - initial_triangles,
        'initial_triangles': initial_triangles,
        'final_triangles': final_triangles,
    }


def _basin_seed(num_portals, starting_edges, seed_offset, restart):
    """Return a stable independent seed for one basin-hopping restart."""
    seed = num_portals * 1000003 + int(seed_offset)
    for portal1, portal2 in sorted(starting_edges):
        seed = (seed * 1000003 + portal1 * 1009 + portal2) & 0xffffffff
    return (seed + (int(restart) + 1) * 2654435761) & 0xffffffff


def _explore_topology_restart(arguments):
    """Run one independent basin-hopping restart in a worker process."""
    (num_portals, retained_edges, starting_edges,
     portals_gno, portals_dists, initial_triangles,
     steps, candidate_limit, seed_offset, restart,
     deadline, minimum_score, maximum_score) = arguments
    if deadline is not None and time.monotonic() >= deadline:
        return []

    retained_edges = set(retained_edges)
    starting_edges = set(starting_edges)
    starting_score = len(triangle_set(num_portals, starting_edges))
    threshold = (starting_score + 1 if minimum_score is None
                 else int(minimum_score))
    random_seed = _basin_seed(
        num_portals, starting_edges, seed_offset, restart)
    rng = random.Random(random_seed)
    records = {}
    records_per_score = {}

    def remember(edges, score, step):
        if score < threshold:
            return
        if records_per_score.get(score, 0) >= 2:
            return
        identity = frozenset(edges)
        if identity in records:
            return
        if deadline is not None and time.monotonic() >= deadline:
            return
        if schedule_topology(
                num_portals, retained_edges,
                set(edges) - retained_edges, portals_dists) is None:
            return
        records[identity] = {
            'method': 'AP basin hopping',
            'flips': [],
            'triangle_gain': score - initial_triangles,
            'initial_triangles': initial_triangles,
            'final_triangles': score,
            'restart': restart,
            'step': step,
            'seed_offset': int(seed_offset),
            'random_seed': random_seed,
        }
        records_per_score[score] = records_per_score.get(score, 0) + 1

    edges = set(starting_edges)
    score = starting_score
    visited = {frozenset(edges)}
    for step in range(steps):
        if deadline is not None and time.monotonic() >= deadline:
            break
        candidates = _flip_candidates(
            num_portals, retained_edges, edges,
            portals_gno, portals_dists)
        if not candidates:
            break

        if rng.random() < 0.72:
            ranked = sorted(
                candidates,
                key=lambda item: (-item[0], item[1], item[2], item[3]))
            pool = ranked[:max(6, len(ranked) // 5)]
            candidate = rng.choice(pool)
        else:
            candidate = rng.choice(candidates)
        delta, old_link, new_link, _ = candidate

        temperature = max(
            0.18, 1.6 * (1.0 - step / float(steps)))
        if (delta < 0 and
                rng.random() >= math.exp(delta / temperature)):
            continue

        trial_edges = (edges - {old_link}) | {new_link}
        identity = frozenset(trial_edges)
        if identity in visited:
            continue
        visited.add(identity)
        edges = trial_edges
        score += delta
        remember(edges, score, step)
        if maximum_score is not None and score >= maximum_score:
            break

    ranked_records = sorted(
        records.items(),
        key=lambda item: (
            -item[1]['final_triangles'],
            tuple(sorted(item[0]))))
    return [
        (set(identity) - retained_edges, diagnostics)
        for identity, diagnostics in ranked_records[:candidate_limit]]


def explore_topologies(num_portals, retained_edges, planned_edges,
                       portals_gno, portals_dists, initial_triangles=None,
                       restarts=None, steps=None, candidate_limit=24,
                       seed_offset=0, deadline=None,
                       minimum_score=None, maximum_score=None,
                       num_workers=1):
    """Return high-Field triangulations reached through basin hopping.

    Greedy positive flips stop at the first local maximum. This deterministic
    seeded search also permits neutral and occasional negative flips, then
    records schedulable states whenever they exceed the starting triangle
    count. It is bounded for predictable runtime and returns candidates in
    descending AP order for full gameplay validation by the Generator.
    """
    retained_edges = set(retained_edges)
    starting_edges = retained_edges | set(planned_edges)
    starting_score = len(triangle_set(num_portals, starting_edges))
    if initial_triangles is None:
        initial_triangles = starting_score
    if restarts is None:
        restarts = min(7, max(3, num_portals // 24 + 2))
    if steps is None:
        steps = min(360, max(90, num_portals * 3))
    if candidate_limit < 1 or restarts < 1 or steps < 1:
        return []
    if deadline is not None and time.monotonic() >= deadline:
        return []

    workers = max(1, min(int(num_workers or 1), restarts))
    # Daemonic Pool workers cannot create children. This guard keeps the
    # function safe when embedded in another multiprocessing application.
    if mp.current_process().daemon:
        workers = 1
    jobs = [(
        num_portals, retained_edges, starting_edges,
        portals_gno, portals_dists, initial_triangles,
        steps, candidate_limit, seed_offset, restart,
        deadline, minimum_score, maximum_score)
        for restart in range(restarts)]

    if workers > 1:
        with mp.Pool(workers) as process_pool:
            batches = process_pool.map(
                _explore_topology_restart, jobs, chunksize=1)
    else:
        batches = [_explore_topology_restart(job) for job in jobs]

    # Merge worker output deterministically. Keep the original global limit
    # of two diverse candidates at each score, independent of completion
    # order in the process pool.
    ranked = sorted(
        [candidate for batch in batches for candidate in batch],
        key=lambda item: (
            -item[1]['final_triangles'],
            tuple(sorted(item[0])),
            item[1]['restart']))
    selected = []
    identities = set()
    records_per_score = {}
    for planned, diagnostics in ranked:
        identity = frozenset(planned)
        score = diagnostics['final_triangles']
        if identity in identities or records_per_score.get(score, 0) >= 2:
            continue
        identities.add(identity)
        records_per_score[score] = records_per_score.get(score, 0) + 1
        selected.append((set(planned), diagnostics))
        if len(selected) == candidate_limit:
            break
    return selected


def _field_blockers(graph, portals_dists):
    """Map planned Fields to long outbound Links that must precede them."""
    directed_planned = ordered_planned_links(graph)
    blockers = {}
    for field in graph.firstgen_fields:
        identity = tuple(sorted(field.vertices))
        blocked = set()
        for link in directed_planned:
            if (link[0] in field.contents and
                    not link_allowed_under_field(portals_dists[link])):
                blocked.add(edge_id(*link))
        blockers[identity] = blocked
    return blockers


def continuous_order(graph, portals_dists):
    """Return a nearby-origin executable order for a continuation graph.

    The scheduler chooses the geographically nearest currently legal Link,
    but accepts it only when a deterministic urgency completion proves the
    rest of the topology can still be finished. Planned Field activation and
    long outbound Links from their interiors are checked during construction.
    """
    num_portals = len(graph.nodes)
    retained = {edge_id(*link) for link in existing_links(graph)}
    directed_by_id = {
        edge_id(*link): link for link in ordered_planned_links(graph)}
    remaining = set(directed_by_id)
    final_edges = retained | remaining
    final_neighbors = adjacency(num_portals, final_edges)
    triangle_fields = {
        tuple(sorted(field.vertices)) for field in graph.firstgen_fields}
    field_blockers = _field_blockers(graph, portals_dists)

    def eligible_links(state_remaining, state_neighbors):
        result = []
        built_edges = final_edges - state_remaining
        for link in state_remaining:
            portal1, portal2 = link
            common = state_neighbors[portal1] & state_neighbors[portal2]
            if len(common) > 2:
                continue
            completed = {
                tuple(sorted((portal1, portal2, neighbor)))
                for neighbor in common}
            if not completed.issubset(triangle_fields):
                continue
            if any(field_blockers[field] - built_edges - {link}
                   for field in completed):
                continue
            incidence = len(
                final_neighbors[portal1] & final_neighbors[portal2])
            result.append((link, incidence))
        return result

    def add_to_state(link, state_remaining, state_neighbors):
        portal1, portal2 = link
        state_remaining.remove(link)
        state_neighbors[portal1].add(portal2)
        state_neighbors[portal2].add(portal1)

    def urgency_completion(state_remaining, state_neighbors):
        """Prove a deterministic completion exists from a trial state."""
        state_remaining = set(state_remaining)
        state_neighbors = {
            portal: set(neighbors)
            for portal, neighbors in state_neighbors.items()}
        while state_remaining:
            eligible = eligible_links(state_remaining, state_neighbors)
            if not eligible:
                return False
            link, _ = min(
                eligible,
                key=lambda item: (
                    -item[1],
                    int(portals_dists[item[0]]),
                    item[0]))
            add_to_state(link, state_remaining, state_neighbors)
        return True

    built_neighbors = adjacency(num_portals, retained)
    order = []
    previous_origin = None
    previous_destination = None
    while remaining:
        eligible = eligible_links(remaining, built_neighbors)
        if not eligible:
            return None

        def route_priority(item):
            link, incidence = item
            directed = directed_by_id[link]
            if previous_origin is None:
                travel = 0
            else:
                travel = int(portals_dists[
                    previous_origin, directed[0]])
            return (
                travel,
                directed[0] != previous_origin,
                directed[0] != previous_destination,
                -incidence,
                int(portals_dists[link]),
                link)

        chosen = None
        for link, _ in sorted(eligible, key=route_priority):
            trial_remaining = set(remaining)
            trial_neighbors = {
                portal: set(neighbors)
                for portal, neighbors in built_neighbors.items()}
            add_to_state(link, trial_remaining, trial_neighbors)
            if urgency_completion(trial_remaining, trial_neighbors):
                chosen = link
                break
        if chosen is None:
            return None

        add_to_state(chosen, remaining, built_neighbors)
        directed = directed_by_id[chosen]
        order.append(directed)
        previous_origin, previous_destination = directed

    return order
