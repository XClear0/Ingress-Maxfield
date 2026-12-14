import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import start


class LauncherTests(unittest.TestCase):
    def test_reuses_installed_environment_and_refreshes_on_metadata_change(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            metadata = root / 'pyproject.toml'
            metadata.write_text('[project]\nname="maxfield"\n', encoding='utf-8')
            directory = root / 'venv'
            python = start.environment_python(directory)
            python.parent.mkdir(parents=True)
            python.touch()
            with patch.object(start, 'ROOT', root), \
                    patch('start.subprocess.run') as install:
                self.assertEqual(start.prepare_environment(directory), python)
                start.prepare_environment(directory)
                install.assert_called_once_with(
                    [str(python), '-m', 'pip', 'install', '-e', str(root)],
                    cwd=root, check=True)
                metadata.write_text('[project]\nname="maxfield"\nversion="1"\n', encoding='utf-8')
                start.prepare_environment(directory)
                self.assertEqual(install.call_count, 2)
                start.prepare_environment(directory, reinstall=True)
                self.assertEqual(install.call_count, 3)

    def test_rejects_nonempty_incompatible_environment(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / 'pyvenv.cfg').touch()
            with self.assertRaisesRegex(RuntimeError, 'virtual environment'):
                start.prepare_environment(directory)

    def test_default_environment_is_platform_specific(self):
        with patch('start.sys.platform', 'linux'), patch('start.os.name', 'posix'):
            self.assertEqual(start.default_environment().name, '.venv-linux')


if __name__ == '__main__':
    unittest.main()
