import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from maxfield.maxfield import maxfield
from maxfield.plan import Plan
from maxfield.results import Results


def make_portals():
    return [
        dict(name=name, lat=lat, lon=lon, keys=0, sbul=False)
        for name, lat, lon in (
            ('Alpha', 39.90, 116.39), ('Beta', 39.90, 116.40),
            ('Charlie', 39.91, 116.39))
    ]


class DrawToolsExportTests(unittest.TestCase):
    def make_results(self, outdir, res_colors=False):
        plan = Plan(make_portals(), existing_links=[(0, 1)])
        # Insert edges in a different order from the final execution order.
        plan.graph.add_edge(1, 2, order=1, existing=False)
        plan.graph.add_edge(2, 0, order=0, existing=False)
        return Results(plan, outdir=outdir,
                       res_colors=res_colors)

    def test_exports_only_new_links_in_final_order_with_wgs84_endpoints(self):
        with tempfile.TemporaryDirectory() as directory:
            outdir = Path(directory) / 'output' / 'my-plan'
            results = self.make_results(outdir)
            results.drawtools()
            items = json.loads((outdir / 'drawtools.json').read_text('utf-8'))

        self.assertEqual(items, [
            {'type': 'polyline', 'color': '#008000',
             'latLngs': [{'lat': 39.91, 'lng': 116.39},
                        {'lat': 39.90, 'lng': 116.39}]},
            {'type': 'polyline', 'color': '#008000',
             'latLngs': [{'lat': 39.90, 'lng': 116.40},
                        {'lat': 39.91, 'lng': 116.39}]},
        ])

    def test_resistance_color_and_existing_output_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            results = self.make_results(directory, res_colors=True)
            results.drawtools()
            items = json.loads(Path(directory, 'drawtools.json').read_text('utf-8'))
        self.assertTrue(all(item['color'] == '#0000ff' for item in items))

    def test_no_new_links_exports_an_empty_array(self):
        with tempfile.TemporaryDirectory() as directory:
            plan = Plan(make_portals(), existing_links=[(0, 1)])
            Results(plan, outdir=directory).drawtools()
            items = json.loads(Path(directory, 'drawtools.json').read_text('utf-8'))
        self.assertEqual(items, [])


class OutputDirectoryTests(unittest.TestCase):
    def run_pipeline(self, filename, **kwargs):
        with patch('maxfield.maxfield.read_plan_file',
                   return_value=(make_portals(), [])), \
                patch('maxfield.maxfield.Results') as results, \
                redirect_stdout(io.StringIO()):
            maxfield(filename, num_field_iterations=1, num_cpus=1,
                     splitter_beam_width=0, route_candidate_plans=1,
                     max_field_attempts=16, topology_search_runtime=0, **kwargs)
        results.return_value.drawtools.assert_called_once_with()
        return results.call_args.kwargs['outdir']

    def test_default_directory_uses_input_filename_without_last_extension(self):
        for name in ('shu.txt', 'sample.v2.txt', '规划 名+.txt'):
            with self.subTest(name=name):
                filename = Path('input') / name
                self.assertEqual(
                    self.run_pipeline(filename),
                    str(Path('output') / filename.stem))

    def test_explicit_output_directory_is_used_exactly_as_supplied(self):
        self.assertEqual(self.run_pipeline('input/shu.txt', outdir='custom/path'),
                         'custom/path')

    def test_public_entry_point_creates_nested_json_output_without_csv(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            outdir = Path(directory) / 'nested' / 'output' / 'example'
            result = subprocess.run(
                [sys.executable, '-B', str(root / 'bin' / 'maxfield-plan'),
                 str(root / 'example' / 'example_existing_links.txt'),
                 '--num_field_iterations', '1', '--num_cpus', '1',
                 '--splitter_beam_width', '0', '--max_field_attempts', '16',
                 '--topology_search_runtime', '0',
                 '--outdir', str(outdir)],
                cwd=root, env=dict(os.environ, PYTHONPATH=str(root)),
                capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            items = json.loads((outdir / 'drawtools.json').read_text('utf-8'))
            self.assertEqual(len(items), 3)
            self.assertTrue((outdir / 'agent_assignments.txt').is_file())
            self.assertFalse((outdir / 'portal_map.png').exists())
            self.assertFalse((outdir / 'agent_assignments.csv').exists())
            self.assertIn(str(outdir), result.stdout)

    def test_local_default_directory_and_all_exports(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            source = work / '本地规划.v2.txt'
            sample = (root / 'example' / 'example_existing_links.txt').read_text('utf-8')
            name = '甲点, "东门"'
            source.write_text(sample.replace('Existing Alpha', name), encoding='utf-8')
            # Use the source checkout from a different working directory.
            result = subprocess.run(
                [sys.executable, '-B', str(root / 'bin' / 'maxfield-plan'),
                 str(source), '--num_cpus', '2', '--num_agents', '2',
                 '--num_field_iterations', '4', '--max_field_attempts', '16',
                 '--topology_search_runtime', '0', '--max_route_runtime', '5',
                 '--prefer_key_portal', '3', '--output_csv'],
                cwd=work, env=dict(os.environ, PYTHONPATH=str(root),
                                   PYTHONIOENCODING='utf-8', PATH=''),
                capture_output=True, encoding='utf-8', timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            outdir = work / 'output' / source.stem
            self.assertIn('TOTAL AP        = 6439', result.stdout)
            self.assertEqual(len(json.loads((outdir / 'drawtools.json').read_text('utf-8'))), 3)
            for filename, width in [('key_preparation.csv', 5),
                                    ('agent_key_preparation.csv', 4),
                                    ('agent_assignments.csv', 6)]:
                with (outdir / filename).open(encoding='utf-8', newline='') as stream:
                    rows = list(csv.reader(stream))
                self.assertTrue(all(len(row) == width for row in rows), rows)
                if filename == 'key_preparation.csv':
                    self.assertIn(name, [row[-1] for row in rows[1:]])
                if filename == 'agent_key_preparation.csv':
                    self.assertTrue(all(int(row[0]) >= 1 for row in rows[1:]))
            self.assertEqual({file.name for file in outdir.iterdir()}, {
                'agent_1_assignment.txt', 'agent_2_assignment.txt',
                'agent_assignments.csv', 'agent_assignments.txt',
                'agent_key_preparation.csv', 'agent_key_preparation.txt',
                'drawtools.json', 'key_preparation.csv', 'key_preparation.txt',
                'ownership_preparation.txt',
            })


if __name__ == '__main__':
    unittest.main()
