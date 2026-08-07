import json
import tempfile
import unittest
import urllib.parse
from types import SimpleNamespace
from unittest.mock import patch

import networkx as nx
import numpy as np

from maxfield import geometry
from maxfield import maps
from maxfield.results import Results


class MapProviderTests(unittest.TestCase):
    def test_auto_provider_preference_and_validation(self):
        self.assertEqual(maps.resolve_map_provider('auto'), 'none')
        self.assertEqual(
            maps.resolve_map_provider('auto', google_api_key='google'),
            'google')
        self.assertEqual(
            maps.resolve_map_provider(
                'auto', google_api_key='google', amap_api_key='amap'),
            'amap')
        with self.assertRaisesRegex(ValueError, 'amap_api_key'):
            maps.resolve_map_provider('amap')

    def test_amap_conversion_batches_at_forty_and_preserves_order(self):
        portals_degrees = np.column_stack((
            110.0 + np.arange(41) * 0.001,
            30.0 + np.arange(41) * 0.001))
        calls = []

        def fake_fetch(url):
            parsed = urllib.parse.urlparse(url)
            query = urllib.parse.parse_qs(parsed.query)
            locations = query['locations'][0].split('|')
            calls.append(locations)
            converted = []
            for location in locations:
                lon, lat = (float(value) for value in location.split(','))
                converted.append(
                    '{0:.6f},{1:.6f}'.format(lon + 0.01, lat + 0.02))
            return json.dumps({
                'status': '1',
                'locations': ';'.join(converted),
            }).encode('utf-8')

        converted = maps.convert_wgs84_to_gcj02(
            np.deg2rad(portals_degrees), 'key', fetch=fake_fetch)

        self.assertEqual([len(batch) for batch in calls], [40, 1])
        np.testing.assert_allclose(
            np.rad2deg(converted),
            portals_degrees + np.array([0.01, 0.02]),
            atol=1e-6)

    def test_amap_static_url_uses_longitude_latitude_order(self):
        url = maps.amap_static_map_url([116.4, 39.9], 17, 'key')
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)

        self.assertEqual(query['location'], ['116.400000,39.900000'])
        self.assertEqual(query['zoom'], ['17'])
        self.assertEqual(query['size'], ['640*640'])

    def test_amap_world_scale_matches_static_map_pixels(self):
        portals_ll = np.deg2rad(np.array([
            [121.481989, 31.269018],
            [121.482565, 31.268522],
        ]))

        google_xy, google_zoom, google_center = \
            geometry.web_mercator_proj(
                portals_ll, max_zoom=17, world_size=256)
        amap_xy, amap_zoom, amap_center = geometry.web_mercator_proj(
            portals_ll, max_zoom=17, world_size=512)

        self.assertEqual(amap_zoom, google_zoom)
        np.testing.assert_allclose(amap_center, google_center, atol=1e-10)
        np.testing.assert_allclose(
            np.ptp(amap_xy, axis=0),
            2.0 * np.ptp(google_xy, axis=0),
            rtol=1e-10, atol=1e-10)


class DisplayCoordinateLayerTests(unittest.TestCase):
    @staticmethod
    def make_plan():
        graph = nx.DiGraph()
        portals_ll = np.deg2rad(np.array([
            [116.3900, 39.9000],
            [116.4000, 39.9100],
        ]))
        return SimpleNamespace(
            portals_ll=portals_ll,
            portals=[{'name': 'A'}, {'name': 'B'}],
            portals_dists=np.array([[0.0, 1.0], [1.0, 0.0]]),
            graph=graph,
        )

    def test_amap_shift_is_applied_only_to_display_coordinates(self):
        plan = self.make_plan()
        original_ll = plan.portals_ll.copy()
        shifted_ll = original_ll + np.deg2rad([0.006, 0.003])

        with tempfile.TemporaryDirectory() as outdir, \
                patch('maxfield.results.maps.convert_wgs84_to_gcj02',
                      return_value=shifted_ll), \
                patch('maxfield.results.maps.fetch_url_bytes',
                      return_value=b'image'), \
                patch('maxfield.results.image.imread',
                      return_value=np.zeros((640, 640, 3))):
            results = Results(
                plan, outdir=outdir, map_provider='amap',
                amap_api_key='key')

        np.testing.assert_array_equal(plan.portals_ll, original_ll)
        np.testing.assert_array_equal(plan.portals_display_ll, shifted_ll)
        self.assertEqual(results.map_provider, 'amap')
        self.assertLessEqual(plan.display_zoom, 17)
        self.assertIsNotNone(results.image)
        expected_xy, expected_zoom, expected_center = \
            geometry.web_mercator_proj(
                shifted_ll, image_size=640, max_zoom=17,
                world_size=512)
        np.testing.assert_allclose(plan.portals_display_mer, expected_xy)
        self.assertEqual(plan.display_zoom, expected_zoom)
        np.testing.assert_allclose(
            plan.display_LL_center, expected_center)

    def test_conversion_failure_restores_wgs84_display_without_map(self):
        plan = self.make_plan()
        original_ll = plan.portals_ll.copy()

        with tempfile.TemporaryDirectory() as outdir, \
                patch('maxfield.results.maps.convert_wgs84_to_gcj02',
                      side_effect=maps.MapProviderError('conversion failed')):
            results = Results(
                plan, outdir=outdir, map_provider='amap',
                amap_api_key='key')

        self.assertEqual(results.map_provider, 'none')
        self.assertIsNone(results.image)
        np.testing.assert_array_equal(plan.portals_ll, original_ll)
        np.testing.assert_array_equal(plan.portals_display_ll, original_ll)


if __name__ == '__main__':
    unittest.main()
