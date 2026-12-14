#!/usr/bin/env python3
"""Start Maxfield from a checkout on Windows, Linux, or macOS."""

import argparse
import hashlib
import os
import subprocess
import sys
import venv
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def default_environment():
    # A checkout shared by Windows and WSL must never share their interpreters.
    name = '.venv' if os.name == 'nt' else '.venv-' + sys.platform
    return ROOT / name


def environment_python(directory):
    if os.name == 'nt':
        return directory / 'Scripts' / 'python.exe'
    return directory / 'bin' / 'python'


def prepare_environment(directory, reinstall=False):
    python = environment_python(directory)
    if not python.is_file():
        if directory.exists() and any(directory.iterdir()):
            raise RuntimeError('Incompatible or broken virtual environment: {0}. '
                               'Choose another directory with --venv.'.format(directory))
        print('Creating virtual environment: {0}'.format(directory), flush=True)
        venv.EnvBuilder(with_pip=True).create(str(directory))

    # Install once, or when package metadata changes. Editable installation
    # keeps subsequent source edits available without rebuilding a wheel.
    signature = hashlib.sha256((ROOT / 'pyproject.toml').read_bytes()).hexdigest()
    marker = directory / '.maxfield-install'
    installed = marker.read_text(encoding='utf-8').strip() if marker.is_file() else ''
    if reinstall or installed != signature:
        print('Installing Maxfield and its Python dependencies...', flush=True)
        subprocess.run([str(python), '-m', 'pip', 'install', '-e', str(ROOT)],
                       cwd=ROOT, check=True)
        marker.write_text(signature + '\n', encoding='utf-8')
    return python


def main(argv=None):
    parser = argparse.ArgumentParser(description='Start the local Maxfield Web UI')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8765,
                        help='HTTP port; use 0 to choose a free port automatically')
    parser.add_argument('--outdir', type=Path, default=ROOT / 'output',
                        help='Result directory (default: output/ in the project)')
    parser.add_argument('--venv', type=Path, default=default_environment(),
                        help='Virtual environment directory')
    parser.add_argument('--reinstall', action='store_true',
                        help='Refresh the project installation and dependencies')
    parser.add_argument('--no-browser', action='store_true',
                        help='Print the URL without opening a browser')
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error('--port must be between 0 and 65535')
    if sys.version_info < (3, 9):
        parser.error('Python 3.9 or newer is required; Python 3.12 is recommended')

    try:
        python = prepare_environment(args.venv.resolve(), args.reinstall)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print('Unable to prepare Maxfield: {0}'.format(error), file=sys.stderr)
        return 1

    command = [str(python), '-m', 'maxfield.web', '--host', args.host,
               '--port', str(args.port), '--outdir', str(args.outdir.resolve())]
    if not args.no_browser:
        command.append('--open-browser')
    print('Starting Maxfield. Press Ctrl+C to stop.', flush=True)
    os.chdir(ROOT)
    if os.name != 'nt':
        # Replace the launcher so signals reach the actual Web server.
        os.execv(str(python), command)

    # Windows console Ctrl+C reaches the parent and child. Give the Web server
    # time to cancel and reap its planning subprocesses before exiting.
    with subprocess.Popen(command) as process:
        try:
            return process.wait()
        except KeyboardInterrupt:
            return process.wait()


if __name__ == '__main__':
    sys.exit(main())
