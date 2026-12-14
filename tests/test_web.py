import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

from maxfield.web import JobManager, main, make_server, open_browser, validated_options


SAMPLE = (Path(__file__).resolve().parents[1] / 'example' /
          'example_existing_links.txt').read_text(encoding='utf-8')
OPTIONS = dict(num_cpus=1, num_field_iterations=1, splitter_beam_width=0,
               topology_search_runtime=0, prefer_key_portal=3)


class WebOptionTests(unittest.TestCase):
    def test_local_default_output_root_and_explicit_override(self):
        for arguments, expected in [([], 'output'),
                                    (['--outdir', 'other/path'], 'other/path')]:
            with self.subTest(arguments=arguments), \
                    patch('maxfield.web.JobManager') as manager, \
                    patch('maxfield.web.make_server'):
                main(arguments)
                manager.assert_called_once_with(expected, recover=False)

    def test_open_browser_uses_bound_port_and_loopback_for_wildcard_host(self):
        with patch('maxfield.web.JobManager'), \
                patch('maxfield.web.make_server') as server, \
                patch('maxfield.web.threading.Thread') as thread:
            server.return_value.server_port = 19001
            main(['--host', '0.0.0.0', '--port', '0', '--open-browser'])
            self.assertEqual(thread.call_args.kwargs['args'], ('http://127.0.0.1:19001/',))
            thread.return_value.start.assert_called_once_with()

    def test_wsl_opens_windows_browser_without_display(self):
        with patch('maxfield.web.sys.platform', 'linux'), \
                patch('maxfield.web.platform.release', return_value='6.6-microsoft-standard-WSL2'), \
                patch.dict('maxfield.web.os.environ', {}, clear=True), \
                patch('maxfield.web.shutil.which', side_effect=[None, '/windows/rundll32.exe']), \
                patch('maxfield.web.subprocess.Popen') as process:
            open_browser('http://127.0.0.1:8765/')
            self.assertEqual(process.call_args.args[0], ['/windows/rundll32.exe',
                                                         'url.dll,FileProtocolHandler',
                                                         'http://127.0.0.1:8765/'])

    def test_headless_linux_prints_url(self):
        with patch('maxfield.web.sys.platform', 'linux'), \
                patch('maxfield.web.platform.release', return_value='6.6-linux'), \
                patch.dict('maxfield.web.os.environ', {}, clear=True), \
                patch('maxfield.web.webbrowser.open') as browser:
            open_browser('http://127.0.0.1:8765/')
            browser.assert_not_called()

    def test_occupied_port_does_not_recover_another_instances_history(self):
        with patch('maxfield.web.JobManager') as manager, \
                patch('maxfield.web.make_server', side_effect=OSError('Address already in use')):
            with self.assertRaises(SystemExit):
                main(['--port', '8765'])
            manager.return_value.recover_history.assert_not_called()

    def test_defaults_use_planner_settings(self):
        self.assertEqual(validated_options({}), {})

    def test_rejects_paths_unknown_options_and_invalid_resource_values(self):
        for options in ({'filename': '/etc/passwd'}, {'num_cpus': 0},
                        {'num_agents': True}, {'topology_search_runtime': 1651},
                        {'skip_plots': True}, {'map_provider': 'auto'},
                        {'amap_api_key': 'unused'}, {'res_colors': 'false'}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                validated_options(options)

    def test_drawtools_color_option(self):
        self.assertEqual(validated_options({'res_colors': True}), {'res_colors': True})


class WebJobTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.manager = JobManager(self.temporary.name)

    def tearDown(self):
        self.manager.close()
        self.temporary.cleanup()

    def payload(self, **kwargs):
        return dict(filename='../../同名规划.txt', content=SAMPLE,
                    options=dict(OPTIONS), **kwargs)

    def finish(self, job):
        self.manager.monitor.join(timeout=35)
        self.assertFalse(self.manager.monitor.is_alive())
        result = self.manager.detail(job['id'])
        self.assertEqual(result['status'], 'completed', result['log'])
        return result

    def test_real_worker_outputs_validated_plan_and_independent_directory(self):
        job = self.manager.submit(self.payload())
        with self.assertRaises(RuntimeError):
            self.manager.submit(self.payload())
        detail = self.finish(job)
        self.assertEqual(detail['result']['metrics']['ap'], 6439)
        self.assertEqual(detail['result']['metrics']['preferred_keys'], 3)
        self.assertEqual(len(detail['result']['links']), 3)
        self.assertEqual(detail['result']['links'][0]['agent'], 1)
        self.assertIn('drawtools.json', detail['files'])
        self.assertIn('agent_assignments.csv', detail['files'])
        self.assertTrue(all(Path(name).suffix in ('.txt', '.csv', '.json', '.log')
                            for name in detail['files']))
        directory = self.manager.job_directory(job['id'])
        self.assertEqual(directory.parent, self.manager.root)
        self.assertTrue(directory.name.startswith('同名规划-'))
        self.assertNotIn('options', json.loads((directory / 'job.json').read_text('utf-8')))
        second = self.manager.submit(self.payload())
        self.assertNotEqual(job['directory'], second['directory'])
        self.manager.cancel(second['id'])

    def test_cancel_reaps_worker_and_saves_state(self):
        job = self.manager.submit(self.payload())
        process = self.manager.process
        self.manager.cancel(job['id'])
        self.manager.monitor.join(timeout=15)
        self.assertIsNotNone(process.poll())
        self.assertIsNone(self.manager.active)
        self.assertEqual(self.manager.detail(job['id'])['status'], 'cancelled')

    def test_invalid_input_and_invalid_preferred_id_start_no_worker(self):
        for payload in (dict(content=''), dict(content='Portal; not-an-intel-url'),
                        dict(content=SAMPLE, options={'prefer_key_portal': 99})):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.manager.submit(payload)
        self.assertIsNone(self.manager.process)
        self.assertEqual(self.manager.list_jobs(), [])

    def test_history_survives_restart(self):
        job = self.manager.submit(self.payload())
        self.finish(job)
        other = JobManager(self.temporary.name)
        self.assertEqual(other.detail(job['id'])['result']['metrics']['fields'], 3)
        other.close()


class WebHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.manager = JobManager(self.temporary.name)
        self.server = make_server('127.0.0.1', 0, self.manager)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = 'http://127.0.0.1:' + str(self.server.server_port)
        self.config = self.request('/api/config')[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.manager.close()
        self.temporary.cleanup()

    def request(self, path, payload=None, token=True, origin=None):
        headers = {}
        if payload is not None:
            headers['Content-Type'] = 'application/json'
            if token:
                headers['X-Maxfield-Token'] = self.config['token']
        if origin:
            headers['Origin'] = origin
        request = urllib.request.Request(self.base + path,
                                         data=json.dumps(payload).encode() if payload is not None else None,
                                         headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read()
                data = json.loads(raw) if 'application/json' in response.headers['Content-Type'] else raw
                return response.status, data
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_static_assets_and_traversal_guards(self):
        for asset in ('/', '/app.js', '/style.css', '/tokens.css', '/sample.txt'):
            self.assertEqual(self.request(asset)[0], 200)
        for path in ('/../pyproject.toml', '/%2e%2e%2fpyproject.toml', '/api/jobs/missing'):
            self.assertEqual(self.request(path)[0], 404)

    def test_mutations_require_token_and_same_origin(self):
        payload = dict(content=SAMPLE, options=OPTIONS)
        self.assertEqual(self.request('/api/jobs', payload, token=False)[0], 403)
        self.assertEqual(self.request('/api/jobs', payload, origin='https://foreign.example')[0], 403)
        self.assertEqual(self.manager.list_jobs(), [])

    def test_real_submission_downloads_zip_and_prevents_file_escape(self):
        status, job = self.request('/api/jobs', dict(filename='web.txt', content=SAMPLE,
                                                   options=OPTIONS), origin=self.base)
        self.assertEqual(status, 202)
        self.manager.monitor.join(timeout=35)
        status, detail = self.request('/api/jobs/' + job['id'])
        self.assertEqual(detail['status'], 'completed', detail['log'])
        prefix = '/api/jobs/' + job['id']
        directory = self.manager.job_directory(job['id'])
        (directory / 'frames').mkdir()
        (directory / 'frames' / 'frame_00000.png').write_bytes(b'frame')
        status, drawing = self.request(prefix + '/files/drawtools.json')
        self.assertEqual(status, 200)
        self.assertEqual(len(drawing), 3)
        self.assertEqual(self.request(prefix + '/files/job.json')[0], 404)
        self.assertEqual(self.request(prefix + '/files/..%2fjob.json')[0], 404)
        self.assertEqual(self.request(prefix + '/files/frames%2fframe_00000.png')[0], 404)
        status, raw = self.request(prefix + '/archive')
        self.assertEqual(status, 200)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            self.assertIn('drawtools.json', archive.namelist())
            self.assertNotIn('job.json', archive.namelist())
            self.assertNotIn('frames/frame_00000.png', archive.namelist())


if __name__ == '__main__':
    unittest.main()
