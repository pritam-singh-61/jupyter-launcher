import os

import pytest

from conftest import jl, make_conda, make_venv, touch


def names(envs):
	"""The names of the envs."""
	return [e['name'] for e in envs]


def test_my_setup(fake_home, monkeypatch):
	"""Anaconda with Data_Science and gw-py39, like on my laptop."""
	monkeypatch.setattr(jl, 'OS', 'windows')
	base = make_conda(fake_home / 'anaconda3', True, base=True)
	make_conda(base / 'envs' / 'Data_Science', True)
	make_conda(base / 'envs' / 'gw-py39', True, apps=())
	envs = jl.Scanner().scan()
	assert names(envs) == ['base (conda: anaconda3)', 'Data_Science (conda)', 'gw-py39 (conda)']
	ds = envs[1]
	assert ds['base'] == str(base) and ds['python'].endswith('python.exe')
	assert ds['apps'] == ['lab', 'notebook'] and envs[2]['apps'] == []


def test_all_kinds(fake_home, os_name, monkeypatch):
	"""Finds every kind of env in Windows, macOS and Linux layouts."""
	win = os_name == 'windows'
	h = fake_home
	make_conda(h / 'miniforge3', win, base=True)
	make_conda(h / 'miniforge3' / 'envs' / 'astro', win)
	other = make_conda(h / 'elsewhere' / 'conda_envs' / 'listed', win)
	touch(h / '.conda' / 'environments.txt', f'{h / "miniforge3"}\n{other}\n# comment\n\n{h / "gone"}\n')
	make_conda(h / '.conda' / 'envs' / 'user_env', win)
	rc_dir = h / 'rc_envs'
	make_conda(rc_dir / 'from_condarc', win)
	touch(h / '.condarc', f'channels:\n  - conda-forge\nenvs_dirs:\n  - {rc_dir}\nauto_activate_base: false\n')
	make_venv(h / 'Projects' / 'thesis' / '.venv', win)                 # depth 3: found
	make_venv(h / '.virtualenvs' / 'wrapper_env', win)                  # virtualenvwrapper
	make_venv(h / '.local' / 'share' / 'virtualenvs' / 'pipenv-abc123', win)
	if os_name == 'windows':
		monkeypatch.setenv('LOCALAPPDATA', str(h / 'AppData' / 'Local'))
		poetry = h / 'AppData' / 'Local' / 'pypoetry' / 'Cache' / 'virtualenvs'
	elif os_name == 'darwin':
		poetry = h / 'Library' / 'Caches' / 'pypoetry' / 'virtualenvs'
	else:
		poetry = h / '.cache' / 'pypoetry' / 'virtualenvs'
	make_venv(poetry / 'proj-xyz-py3.11', win)
	make_venv(h / '.pyenv' / 'versions' / 'pyenv-venv', win)
	touch(h / '.pyenv' / 'versions' / '3.12.1' / ('python.exe' if win else 'bin/python'))
	make_venv(h / 'Projects' / 'web' / 'node_modules' / 'pkg' / '.venv', win)   # skipped folder
	make_venv(h / 'a' / 'b' / 'c' / 'd' / 'e' / 'deep', win)                   # too deep
	got = names(jl.Scanner().scan())
	assert got[:5] == ['base (conda: miniforge3)', 'astro (conda)', 'from_condarc (conda)',
	                   'listed (conda)', 'user_env (conda)']
	for n in ['thesis/.venv (venv)', 'wrapper_env (venv)', 'pipenv-abc123 (venv)',
	          'proj-xyz-py3.11 (venv)', 'pyenv-venv (venv)', 'Python 3.12.1 (pyenv)']:
		assert n in got, (n, got)
	assert not any('node_modules' in n or 'deep' in n or 'pkg' in n for n in got)


def test_depth(fake_home, monkeypatch):
	"""As the README says: three folder levels below the home folder, no further."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	make_venv(fake_home / 'one', False)
	make_venv(fake_home / 'a' / 'two', False)
	make_venv(fake_home / 'a' / 'b' / 'three', False)
	make_venv(fake_home / 'a' / 'b' / 'c' / 'four', False)
	assert names(jl.Scanner().scan()) == ['one (venv)', 'three (venv)', 'two (venv)']


def test_extra_folder(fake_home, tmp_path, monkeypatch):
	"""Finds the envs in a folder added for searching."""
	monkeypatch.setattr(jl, 'OS', 'windows')
	outside = make_venv(tmp_path / 'E_drive' / 'Data_Science' / 'venv', True)
	assert names(jl.Scanner().scan()) == []
	got = jl.Scanner([tmp_path / 'E_drive']).scan()
	assert names(got) == ['Data_Science/venv (venv)'] and got[0]['prefix'] == str(outside)


def test_old_virtualenv(fake_home, monkeypatch):
	"""Finds old virtualenvs without pyvenv.cfg, and counts each env once."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	make_venv(fake_home / 'old_env', False, cfg=False)
	base = make_conda(fake_home / 'anaconda3', False, base=True)
	(base / 'bin' / 'activate').write_text('')             # conda base has bin/activate too
	got = jl.Scanner().scan()
	assert names(got) == ['base (conda: anaconda3)', 'old_env (venv)']


@pytest.mark.skipif(os.name == 'nt', reason='uses a shell script as the system Python')
def test_path_python(fake_home, tmp_path, monkeypatch):
	"""Finds a Python on the PATH as a system Python."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	b = tmp_path / 'sys' / 'bin'
	py = touch(b / 'python3', '#!/bin/sh\necho Python 3.10.12\n')
	py.chmod(0o755)
	monkeypatch.setenv('PATH', str(b))
	got = jl.Scanner().scan()
	assert len(got) == 1 and got[0]['kind'] == 'system' and got[0]['python'] == str(py)
	assert got[0]['name'] == 'Python 3.10.12 (system)'


def test_same_names(fake_home, monkeypatch):
	"""Checks that envs with the same name get their path added."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	make_venv(fake_home / 'p1' / 'proj' / 'venv', False)
	make_venv(fake_home / 'p2' / 'proj' / 'venv', False)
	got = names(jl.Scanner().scan())
	assert len(got) == 2 and got[0] != got[1] and all(n.startswith('proj/venv (venv) [') for n in got)


@pytest.mark.skipif(os.name == 'nt', reason='folder permissions work differently on Windows')
def test_unreadable(fake_home, monkeypatch):
	"""Checks that folders it cannot read do not stop the search."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	locked = fake_home / 'locked'
	locked.mkdir()
	make_venv(fake_home / 'ok' / '.venv', False)
	os.chmod(locked, 0)
	try:
		assert names(jl.Scanner().scan()) == ['ok/.venv (venv)']
	finally:
		os.chmod(locked, 0o755)


def test_no_access(fake_home, monkeypatch):
	"""Like System Volume Information on Windows, or folders of other users: every look
	inside them fails with a permission error, even as an administrator."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	make_venv(fake_home / 'ok' / '.venv', False)
	(fake_home / 'System Volume Information').mkdir()
	(fake_home / 'private' / 'deeper').mkdir(parents=True)
	private = str(fake_home / 'private')          # the test's own folder, not any /private/var on macOS
	real_stat, real_scandir = os.stat, os.scandir

	def stat(p, *a, **k):
		"""os.stat that fails inside the private folder."""
		if str(p).startswith(private) and str(p) != private:
			raise PermissionError(13, 'Permission denied', str(p))
		return real_stat(p, *a, **k)

	def scandir(p='.'):
		"""os.scandir that fails for the private folder and System Volume Information."""
		if str(p).startswith(private) or 'System Volume' in str(p):
			raise PermissionError(13, 'Permission denied', str(p))
		return real_scandir(p)
	monkeypatch.setattr(os, 'stat', stat)
	monkeypatch.setattr(os, 'scandir', scandir)
	assert names(jl.Scanner().scan()) == ['ok/.venv (venv)']


def test_same_folder_two_spellings(fake_home, monkeypatch):
	"""A disk that ignores case finds ~/anaconda3 and ~/Anaconda3 as one folder, which a
	link to it stands in for here."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	base = make_conda(fake_home / 'Anaconda3', False, base=True)
	make_conda(base / 'envs' / 'astro', False)
	try:
		os.symlink(base, fake_home / 'anaconda3')
	except (OSError, NotImplementedError):
		pytest.skip('no links on this system')
	got = names(jl.Scanner().scan())
	assert len(got) == 2 and got[0].startswith('base (conda: ') and got[1] == 'astro (conda)'
