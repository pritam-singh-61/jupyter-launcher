import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import jupyter_launcher as jl   # noqa: E402


# characters Windows does not allow in folder names are only used on macOS and Linux
PIPE = '' if os.name == 'nt' else ' |'


def touch(p, text=''):
	"""Makes a file, and its folders."""
	p.parent.mkdir(parents=True, exist_ok=True)
	p.write_text(text)
	return p


def make_conda(prefix, windows, apps=('lab', 'notebook'), base=False):
	"""A folder that looks like a conda installation or environment."""
	(prefix / 'conda-meta').mkdir(parents=True, exist_ok=True)
	if windows:
		touch(prefix / 'python.exe')
		for a in apps:
			touch(prefix / 'Scripts' / f'jupyter-{a}.exe')
		if base:
			(prefix / 'condabin').mkdir(exist_ok=True)
			touch(prefix / 'Scripts' / 'activate.bat')
	else:
		touch(prefix / 'bin' / 'python')
		for a in apps:
			touch(prefix / 'bin' / f'jupyter-{a}')
		if base:
			(prefix / 'condabin').mkdir(exist_ok=True)
			touch(prefix / 'bin' / 'activate')
	return prefix


def make_venv(prefix, windows, apps=('lab',), cfg=True):
	"""A folder that looks like a venv."""
	if cfg:
		touch(prefix / 'pyvenv.cfg', 'home = /usr/bin\nversion = 3.11.4\n')
	d = prefix / ('Scripts' if windows else 'bin')
	touch(d / ('python.exe' if windows else 'python'))
	touch(d / 'activate')
	for a in apps:
		touch(d / (f'jupyter-{a}.exe' if windows else f'jupyter-{a}'))
	return prefix


@pytest.fixture
def fake_home(tmp_path, monkeypatch):
	"""An empty home folder, no Python on the PATH, settings in a temporary folder."""
	h = tmp_path / 'home'
	h.mkdir()
	monkeypatch.setenv('JUPYTER_LAUNCHER_HOME', str(h))
	monkeypatch.setenv('JUPYTER_LAUNCHER_CONFIG', str(tmp_path / 'config'))
	monkeypatch.setenv('PATH', str(tmp_path / 'emptybin'))
	for v in ('CONDA_EXE', 'CONDA_PYTHON_EXE', 'MAMBA_ROOT_PREFIX', 'CONDA_ROOT', 'WORKON_HOME',
	          'PYENV_ROOT', 'LOCALAPPDATA', 'ProgramData', 'APPDATA', 'XDG_CONFIG_HOME'):
		monkeypatch.delenv(v, raising=False)
	monkeypatch.setattr(jl, 'drives', lambda: [])
	# a conda installed for all users (C:\\ProgramData, /opt) must not get into the tests
	monkeypatch.setattr(jl.Scanner, 'sys_roots', staticmethod(lambda: []))
	monkeypatch.chdir(h)
	return h


@pytest.fixture(params=['windows', 'linux', 'darwin'])
def os_name(request, monkeypatch):
	"""Runs a test once for each system."""
	monkeypatch.setattr(jl, 'OS', request.param)
	return request.param


class Script:
	"""Key presses and typed lines for the launcher, and a record of what it started."""

	def __init__(self, keys, lines=()):
		"""keys and lines are used up in order."""
		self.keys, self.lines = list(keys), list(lines)
		self.started = []

	def key(self):
		"""The next key. An exception class in the list is raised instead (Ctrl+C)."""
		if not self.keys:
			raise EOFError
		k = self.keys.pop(0)
		if isinstance(k, type) and issubclass(k, BaseException):
			raise k
		return k

	def line(self, prompt=''):
		"""The next typed line."""
		if not self.lines:
			raise EOFError
		return self.lines.pop(0)

	def start(self, env, app, folder):
		"""Records what would have been started."""
		self.started.append((env['name'], app, folder))
		return 0


def launcher(script, settings=None):
	"""A Launcher driven by a Script."""
	return jl.Launcher(settings=settings, keys=script.key, lines=script.line, start=script.start)
