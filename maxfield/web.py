"""Local Web UI and bounded background-job API, using the standard library."""

import argparse
import json
import mimetypes
import os
import platform
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .maxfield import read_plan_file


STATIC = Path(__file__).with_name('static')
MAX_REQUEST = 2 * 1024 * 1024
INTEGER_OPTIONS = {
    'num_agents': (1, 16), 'num_cpus': (1, 64),
    'num_field_iterations': (1, 10000), 'splitter_beam_width': (0, 64),
    'topology_search_runtime': (0, 1650), 'max_route_runtime': (1, 300),
    'prefer_key_portal': (0, 100000),
}


def validated_options(options):
    if not isinstance(options, dict):
        raise ValueError('规划参数格式错误')
    unknown = set(options) - set(INTEGER_OPTIONS) - {'res_colors'}
    if unknown:
        raise ValueError('存在不支持的规划参数')
    result = {}
    for name, (minimum, maximum) in INTEGER_OPTIONS.items():
        value = options.get(name)
        if value is None:
            continue
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError('{0} 必须在 {1} 至 {2} 之间'.format(name, minimum, maximum))
        result[name] = value
    if 'res_colors' in options:
        if type(options['res_colors']) is not bool:
            raise ValueError('res_colors 必须为布尔值')
        result['res_colors'] = options['res_colors']
    return result


class JobManager:
    def __init__(self, root, recover=True):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.jobs = {}
        self.process = None
        self.active = None
        self.monitor = None
        if recover:
            self.recover_history()

    def recover_history(self):
        for path in self.root.glob('*/job.json'):
            if path.is_symlink() or path.parent.is_symlink():
                continue
            try:
                job = json.loads(path.read_text(encoding='utf-8'))
                if job.get('directory') != path.parent.name:
                    continue
                if job['status'] == 'running':
                    job.update(status='failed', error='服务重启，任务已中断', finished=time.time())
                    self._save(job)
                self.jobs[job['id']] = job
            except (ValueError, KeyError, OSError):
                continue

    def _save(self, job):
        path = self.root / job['directory'] / 'job.json'
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(job, ensure_ascii=False), encoding='utf-8')
        temporary.replace(path)

    def submit(self, payload):
        if not isinstance(payload, dict):
            raise ValueError('请求格式错误')
        content = payload.get('content', '')
        filename = payload.get('filename', 'plan.txt')
        if not isinstance(content, str) or not content.strip():
            raise ValueError('请上传或粘贴 Portal 数据')
        if not isinstance(filename, str) or len(filename) > 255:
            raise ValueError('规划名称过长')
        options = validated_options(payload.get('options', {}))
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / 'portals.txt'
            source.write_text(content, encoding='utf-8')
            portals, retained = read_plan_file(source)
        if len(portals) < 3:
            raise ValueError('规划至少需要 3 个有效 Portal')
        preferred = options.get('prefer_key_portal')
        if preferred is not None and preferred >= len(portals):
            raise ValueError('优先 Key 的 Portal ID 不在规划列表中')
        name = re.sub(r'[^\w .+\-]', '_', Path(filename.replace('\\', '/')).stem)
        name = name.strip(' .')[:60] or 'plan'
        with self.lock:
            if self.active is not None:
                raise RuntimeError('已有规划正在计算，请等待完成或先停止它')
            identity = secrets.token_hex(8)
            directory = self.root / (name + '-' + identity)
            directory.mkdir()
            source = directory / 'input.txt'
            source.write_text(content, encoding='utf-8')
            job = dict(id=identity, name=name, directory=directory.name,
                       status='running', created=time.time(), finished=None,
                       portals=len(portals), existing_links=len(retained), error=None)
            self.jobs[identity] = job
            self._save(job)
            config = dict(options, filename=str(source), outdir=str(directory),
                          output_csv=True, verbose=True)
            process_options = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                                   errors='replace', env=dict(os.environ, PYTHONUNBUFFERED='1', PYTHONUTF8='1',
                                                              PYTHONIOENCODING='utf-8'))
            if os.name == 'nt':
                process_options['creationflags'] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
            else:
                process_options['start_new_session'] = True
            try:
                self.process = subprocess.Popen(
                    [sys.executable, '-u', '-m', 'maxfield.web_worker'], **process_options)
                self.active = identity
                self.process.stdin.write(json.dumps(config))
                self.process.stdin.close()
            except (OSError, BrokenPipeError):
                job.update(status='failed', error='无法启动规划进程', finished=time.time())
                self._save(job)
                if self.process is not None:
                    self.process.kill()
                    self.process.wait()
                self.active = None
                raise RuntimeError(job['error'])
            self.monitor = threading.Thread(target=self._watch,
                                            args=(identity, self.process), daemon=True)
            self.monitor.start()
            return dict(job)

    def _watch(self, identity, process):
        job = self.jobs[identity]
        directory = self.root / job['directory']
        try:
            with (directory / 'progress.log').open('w', encoding='utf-8') as log:
                for line in process.stdout:
                    log.write(line)
                    log.flush()
            code = process.wait()
            with self.lock:
                if job['status'] != 'cancelled':
                    job['status'] = 'completed' if code == 0 and (directory / 'plan.json').is_file() else 'failed'
                    if job['status'] == 'failed':
                        job['error'] = '规划未完成，请查看运行日志中的错误信息'
        finally:
            process.stdout.close()
            with self.lock:
                if job['status'] == 'running':
                    job.update(status='failed', error='规划进程意外退出')
                job['finished'] = time.time()
                self._save(job)
                self.active = None
                self.process = None

    def cancel(self, identity):
        with self.lock:
            job = self.jobs.get(identity)
            if job is None:
                raise KeyError(identity)
            if self.active != identity or job['status'] != 'running':
                return
            process = self.process
            job.update(status='cancelled', finished=time.time())
            self._save(job)
        if process.poll() is None:
            if os.name == 'nt':
                subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                               capture_output=True, timeout=15,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()

    def close(self):
        if self.active is not None:
            self.cancel(self.active)
        if self.monitor is not None:
            self.monitor.join(timeout=10)

    def list_jobs(self):
        with self.lock:
            return [dict(job) for job in sorted(self.jobs.values(),
                                               key=lambda job: job['created'], reverse=True)][:100]

    def job_directory(self, identity):
        with self.lock:
            return self.root / self.jobs[identity]['directory']

    def detail(self, identity):
        with self.lock:
            job = dict(self.jobs[identity])
        directory = self.job_directory(identity)
        log = directory / 'progress.log'
        job['log'] = ''
        if log.exists():
            with log.open('rb') as source:
                source.seek(max(0, log.stat().st_size - 32000))
                job['log'] = source.read().decode('utf-8', errors='replace')
        job['files'] = [path.name for path in sorted(directory.iterdir())
                        if path.is_file() and not path.is_symlink() and path.name != 'job.json'
                        and directory.resolve() in path.resolve().parents
                        and path.suffix in ('.txt', '.csv', '.json', '.log')]
        job['result'] = None
        if job['status'] == 'completed':
            job['result'] = json.loads((directory / 'plan.json').read_text(encoding='utf-8'))
        return job


def make_server(host, port, manager):
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_headers(self, size, mime, status=200):
            self.send_response(status)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(size))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'")
            self.end_headers()

        def send_bytes(self, data, mime='application/json; charset=utf-8', status=200):
            self.send_headers(len(data), mime, status)
            self.wfile.write(data)

        def send_json(self, value, status=200):
            self.send_bytes(json.dumps(value, ensure_ascii=False).encode('utf-8'), status=status)

        def do_GET(self):
            parts = [unquote(part) for part in urlsplit(self.path).path.strip('/').split('/')]
            try:
                if parts == ['api', 'config']:
                    return self.send_json(dict(token=token, cpus=os.cpu_count(), version='4.0', output=str(manager.root)))
                if parts == ['api', 'jobs']:
                    return self.send_json(manager.list_jobs())
                if len(parts) >= 3 and parts[:2] == ['api', 'jobs']:
                    identity = parts[2]
                    directory = manager.job_directory(identity)
                    if len(parts) == 3:
                        return self.send_json(manager.detail(identity))
                    if len(parts) == 5 and parts[3] == 'files':
                        path = (directory / parts[4]).resolve()
                        if directory.resolve() not in path.parents or parts[4] not in manager.detail(identity)['files']:
                            return self.send_json({'error': '文件不存在'}, 404)
                        self.send_headers(path.stat().st_size, mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
                        with path.open('rb') as source:
                            shutil.copyfileobj(source, self.wfile)
                        return
                    if len(parts) == 4 and parts[3] == 'archive':
                        with tempfile.TemporaryFile() as archive:
                            with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as bundle:
                                for name in manager.detail(identity)['files']:
                                    bundle.write(directory / name, name)
                            self.send_headers(archive.tell(), 'application/zip')
                            archive.seek(0)
                            shutil.copyfileobj(archive, self.wfile)
                            return
                name = 'index.html' if parts == [''] else '/'.join(parts)
                path = (STATIC / name).resolve()
                if path.parent == STATIC.resolve() and path.is_file():
                    return self.send_bytes(path.read_bytes(), mimetypes.guess_type(name)[0] or 'text/plain')
                self.send_json({'error': '页面不存在'}, 404)
            except (KeyError, FileNotFoundError):
                self.send_json({'error': '任务或文件不存在'}, 404)

        def do_POST(self):
            origin = self.headers.get('Origin')
            if (self.headers.get('X-Maxfield-Token') != token or
                    (origin and origin != 'http://' + self.headers.get('Host', ''))):
                return self.send_json({'error': '请刷新页面后重试'}, 403)
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= MAX_REQUEST:
                    return self.send_json({'error': '输入文件最大支持 2 MB'}, 413)
                if self.headers.get_content_type() != 'application/json':
                    return self.send_json({'error': '请使用 JSON 请求'}, 415)
                payload = json.loads(self.rfile.read(size))
                parts = urlsplit(self.path).path.strip('/').split('/')
                if parts == ['api', 'jobs']:
                    return self.send_json(manager.submit(payload), 202)
                if len(parts) == 4 and parts[:2] == ['api', 'jobs'] and parts[3] == 'cancel':
                    manager.cancel(parts[2])
                    return self.send_json({'ok': True})
                self.send_json({'error': '接口不存在'}, 404)
            except (ValueError, UnicodeError) as error:
                self.send_json({'error': str(error)}, 400)
            except RuntimeError as error:
                self.send_json({'error': str(error)}, 409)
            except KeyError:
                self.send_json({'error': '任务不存在'}, 404)

    return ThreadingHTTPServer((host, port), Handler)


def open_browser(url):
    """Open the user's browser, including the Windows host browser in WSL."""
    try:
        if (sys.platform.startswith('linux') and
                'microsoft' in platform.release().lower() and
                not os.environ.get('BROWSER')):
            opener = shutil.which('wslview')
            command = [opener, url] if opener else None
            if command is None:
                opener = shutil.which('rundll32.exe')
                if opener:
                    command = [opener, 'url.dll,FileProtocolHandler', url]
            if command is not None:
                subprocess.Popen(command, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
                return
        if (sys.platform.startswith('linux') and not any(os.environ.get(name)
                for name in ('DISPLAY', 'WAYLAND_DISPLAY', 'BROWSER'))):
            print('No desktop browser detected. Open {0} manually.'.format(url), flush=True)
        elif not webbrowser.open(url, new=2):
            print('Open {0} manually.'.format(url), flush=True)
    except (OSError, webbrowser.Error) as error:
        print('Unable to open browser ({0}). Open {1} manually.'.format(error, url), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Maxfield local planning Web UI')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--outdir', default='output',
                        help='Output root, relative to the working directory (default: output)')
    parser.add_argument('--open-browser', action='store_true',
                        help='Open the browser once the HTTP server is listening')
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error('--port must be between 0 and 65535')
    # Bind before loading and possibly changing persisted job state. An
    # occupied port must not interrupt another running instance's history.
    try:
        manager = JobManager(args.outdir, recover=False)
        server = make_server(args.host, args.port, manager)
    except OSError as error:
        parser.error('Unable to start Web UI: {0}'.format(error))
    manager.recover_history()
    browser_host = '127.0.0.1' if args.host in ('0.0.0.0', '') else args.host
    url = 'http://{0}:{1}/'.format(browser_host, server.server_port)
    print('Maxfield Web UI: {0}'.format(url), flush=True)
    print('Output directory: {0}'.format(manager.root), flush=True)
    if args.open_browser:
        threading.Thread(target=open_browser, args=(url,), daemon=True).start()
    def stop_server(signum, frame):
        raise KeyboardInterrupt

    # systemd, shells and other process supervisors may use SIGTERM instead
    # of Ctrl+C. Run the same cleanup path in both cases.
    previous_handler = signal.signal(signal.SIGTERM, stop_server)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGTERM, previous_handler)
        server.server_close()
        manager.close()


if __name__ == '__main__':
    main()
