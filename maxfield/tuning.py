#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""Resource-aware defaults for field search."""

import os


_MIB = 1024 ** 2
_GIB = 1024 ** 3
_MAX_AUTO_WORKERS = 16
_MAX_AUTO_TOPOLOGY_RUNTIME = 1650


def available_cpu_count():
    """Return the CPUs available to this process, respecting affinity."""
    try:
        count = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        count = os.cpu_count()
    return max(1, int(count or 1))


def _system_available_memory():
    try:
        page_size = os.sysconf('SC_PAGE_SIZE')
        available_pages = os.sysconf('SC_AVPHYS_PAGES')
    except (AttributeError, OSError, ValueError):
        return None
    if page_size <= 0 or available_pages <= 0:
        return None
    return int(page_size * available_pages)


def _windows_available_memory():
    if os.name != 'nt':
        return None
    try:
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ('length', ctypes.c_ulong),
                ('memory_load', ctypes.c_ulong),
                ('total_phys', ctypes.c_ulonglong),
                ('avail_phys', ctypes.c_ulonglong),
                ('total_page_file', ctypes.c_ulonglong),
                ('avail_page_file', ctypes.c_ulonglong),
                ('total_virtual', ctypes.c_ulonglong),
                ('avail_virtual', ctypes.c_ulonglong),
                ('avail_extended_virtual', ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.length = ctypes.sizeof(MemoryStatus)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(
                ctypes.byref(status)):
            return None
        return int(status.avail_phys)
    except (AttributeError, OSError):
        return None


def available_memory_bytes():
    """Return usable physical memory reported by the operating system."""
    limits = [
        _system_available_memory(),
        _windows_available_memory(),
    ]
    limits = [limit for limit in limits if limit is not None]
    return min(limits) if limits else None


def _auto_worker_count(portal_count, interior_count, cpu_count,
                       memory_bytes):
    workers = min(max(1, cpu_count), _MAX_AUTO_WORKERS)
    if memory_bytes is not None:
        reserve = 512 * _MIB
        estimated_worker = int(
            (96 + portal_count + interior_count * 0.5) * _MIB)
        memory_workers = max(
            1, max(0, memory_bytes-reserve) // estimated_worker)
        workers = min(workers, memory_workers)
    return max(1, int(workers))


def _auto_beam_width(interior_count):
    if interior_count <= 16:
        return 8
    if interior_count <= 40:
        return 4
    if interior_count <= 56:
        return 2
    return 0


def _auto_iteration_count(interior_count, workers, beam_width):
    if interior_count <= 8:
        waves = 40
    elif interior_count <= 24:
        waves = 24
    elif interior_count <= 48:
        waves = 12
    elif interior_count <= 72:
        waves = 8
    else:
        waves = 4

    if beam_width >= 8 and interior_count > 32:
        waves = max(2, waves // 2)
    elif beam_width >= 4 and interior_count > 48:
        waves = max(2, waves * 3 // 4)

    return min(1000, max(32, workers * waves))


def _auto_field_attempt_limit(portal_count, interior_count):
    """Bound recursive retries within each independently randomized plan."""
    if interior_count <= 24:
        attempts_per_portal = 12
    elif interior_count <= 56:
        attempts_per_portal = 8
    else:
        attempts_per_portal = 4
    return max(128, portal_count * attempts_per_portal)


def auto_topology_search_runtime(portal_count, existing_link_count=0):
    """Return an input-scaled AP topology budget below thirty minutes.

    Dense continuation search is single-process but deadline-driven, so a
    faster machine automatically evaluates more seeds and neighborhoods
    within the same wall-clock budget. The largest tier leaves 150 seconds
    for routing and result serialization.
    """
    if portal_count < 3:
        raise ValueError("at least three portals are required")
    if existing_link_count < 0:
        raise ValueError("existing_link_count cannot be negative")
    if portal_count <= 12:
        return 2
    if portal_count <= 24:
        return 10
    if portal_count <= 40:
        return 45
    if portal_count <= 60:
        return 180
    if portal_count <= 90:
        return 600
    if portal_count <= 110:
        return 1200
    return _MAX_AUTO_TOPOLOGY_RUNTIME


def resolve_runtime_defaults(portal_count, interior_count, num_agents,
                             num_field_iterations=None, num_cpus=None,
                             splitter_beam_width=None,
                             route_candidate_plans=None,
                             max_field_attempts=None,
                             topology_search_runtime=None,
                             existing_link_count=0,
                             cpu_count=None, memory_bytes=None):
    """Resolve optional search settings from input size and resources.

    Explicit values always win. ``None`` means automatic. A non-positive
    explicit CPU count keeps the historical meaning of "all available CPUs".
    """
    if portal_count < 3:
        raise ValueError("at least three portals are required")
    if interior_count < 0 or interior_count > portal_count:
        raise ValueError("interior portal count is invalid")
    if num_agents < 1:
        raise ValueError("num_agents must be at least 1")

    detected_cpus = available_cpu_count() if cpu_count is None else cpu_count
    detected_cpus = max(1, int(detected_cpus or 1))
    detected_memory = (available_memory_bytes()
                       if memory_bytes is None else memory_bytes)

    auto_workers = _auto_worker_count(
        portal_count, interior_count, detected_cpus, detected_memory)
    if num_cpus is None:
        workers = auto_workers
    elif num_cpus < 1:
        workers = detected_cpus
    else:
        workers = int(num_cpus)
    if workers < 1:
        raise ValueError("num_cpus must resolve to at least 1")

    if splitter_beam_width is None:
        beam_width = _auto_beam_width(interior_count)
    else:
        beam_width = int(splitter_beam_width)
    if beam_width < 0:
        raise ValueError("splitter_beam_width cannot be negative")

    if num_field_iterations is None:
        iterations = _auto_iteration_count(
            interior_count, workers, beam_width)
    else:
        iterations = int(num_field_iterations)
    if iterations < 1:
        raise ValueError("num_field_iterations must be at least 1")

    if num_cpus is None:
        workers = min(workers, iterations)

    if route_candidate_plans is None:
        if num_agents == 1:
            route_candidates = 1
        elif portal_count <= 50:
            route_candidates = 3
        elif portal_count <= 100:
            route_candidates = 2
        else:
            route_candidates = 1
    else:
        route_candidates = int(route_candidate_plans)
    if route_candidates < 1:
        raise ValueError("route_candidate_plans must be at least 1")

    if max_field_attempts is None:
        field_attempts = _auto_field_attempt_limit(
            portal_count, interior_count)
    else:
        field_attempts = int(max_field_attempts)
    if field_attempts < 1:
        raise ValueError("max_field_attempts must be at least 1")

    if topology_search_runtime is None:
        topology_runtime = auto_topology_search_runtime(
            portal_count, existing_link_count)
    else:
        topology_runtime = int(topology_search_runtime)
    if topology_runtime < 0:
        raise ValueError("topology_search_runtime cannot be negative")

    return {
        'num_field_iterations': iterations,
        'num_cpus': workers,
        'splitter_beam_width': beam_width,
        'route_candidate_plans': route_candidates,
        'max_field_attempts': field_attempts,
        'topology_search_runtime': topology_runtime,
        'detected_cpus': detected_cpus,
        'memory_bytes': detected_memory,
    }


def format_memory(value):
    """Format an optional byte count for user-facing diagnostics."""
    if value is None:
        return 'unknown'
    if value >= _GIB:
        return '{0:.1f} GiB'.format(value / float(_GIB))
    return '{0:.0f} MiB'.format(value / float(_MIB))
