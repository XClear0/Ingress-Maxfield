"""Isolated Web UI planning process. Configuration is read from stdin."""

import json
import sys
from pathlib import Path

from .linkstate import existing_links, ordered_planned_links, preferred_key_count
from .maxfield import maxfield


def plan_result(plan):
    """Build browser data from the validated Plan, using planning coordinates."""
    graph = plan.graph
    actions = {(item['location'], item['link']): item for item in plan.assignments}
    links = []
    locations = {}
    walk_meters = 0
    for action in plan.assignments:
        agent = action['agent']
        if agent in locations:
            walk_meters += plan.portals_dists[locations[agent], action['location']]
        locations[agent] = action['location']
    for index, (origin, target) in enumerate(ordered_planned_links(graph)):
        action = actions[origin, target]
        links.append({
            'order': index + 1, 'origin': int(origin), 'target': int(target),
            'agent': int(action['agent']) + 1,
            'arrive': float(action['arrive']), 'depart': float(action['depart']),
            'fields': [[int(vertex) for vertex in field]
                       for field in graph.edges[origin, target]['fields']],
        })
    return {
        'portals': [dict(id=index, name=item['name'], lat=item['lat'], lng=item['lon'])
                    for index, item in enumerate(plan.portals)],
        'existing_links': [[int(a), int(b)] for a, b in existing_links(graph)],
        'links': links,
        'metrics': {
            'ap': int(graph.ap), 'ap_upper': int(plan.ap_bound['ap']),
            'ap_gap': int(plan.ap_bound['ap'] - graph.ap),
            'fields': int(graph.num_fields), 'links': len(links),
            'agents': plan.num_agents, 'build_minutes': round(plan.build_time / 60, 1),
            'walk_km': round(float(walk_meters) / 1000, 2),
            'preferred_keys': preferred_key_count(graph),
            'preferred_portal': graph.graph.get('prefer_key_portal'),
        },
    }


def main():
    config = json.load(sys.stdin)
    destination = Path(config['outdir']) / 'plan.json'

    def completed(plan):
        temporary = destination.with_suffix('.tmp')
        temporary.write_text(json.dumps(plan_result(plan), ensure_ascii=False,
                                        allow_nan=False), encoding='utf-8')
        temporary.replace(destination)

    maxfield(**config, result_callback=completed)


if __name__ == '__main__':
    main()
