import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import jl, make_conda, make_venv, touch

# a stand-in for Jupyter: records how it was started
STUB = '''import json, os, sys
with open(os.environ['STUB_OUT'], 'w') as f:
    json.dump({'argv': sys.argv[1:], 'cwd': os.getcwd(), 'prefix': sys.prefix,
               'VIRTUAL_ENV': os.environ.get('VIRTUAL_ENV'), 'CONDA_PREFIX': os.environ.get('CONDA_PREFIX'),
               'ACTIVATED': os.environ.get('ACTIVATED'), 'PATH0': os.environ['PATH'].split(os.pathsep)[0]}, f)
'''


def env_of(prefix, kind, base=None):
	"""An env dict for a folder, as the scanner makes it."""
	py = jl.python_in(prefix)
	return dict(name=prefix.name, kind=kind, prefix=str(prefix), python=str(py),
	            base=str(base) if base else None, apps=['lab'])


def test_activate_bat(tmp_path, monkeypatch):
	"""Checks that conda envs on Windows start through activate.bat."""
	monkeypatch.setattr(jl, 'OS', 'windows')
	base = make_conda(tmp_path / 'anaconda3', True, base=True)
	env = make_conda(base / 'envs' / 'Data_Science', True)
	args, _ = jl.launch_cmd(env_of(env, 'conda', base), 'lab')
	act = base / 'Scripts' / 'activate.bat'
	assert args == f'cmd /s /c ""{act}" "{env}" && "{env / "python.exe"}" -m jupyter lab"'


def test_unix_activate(tmp_path, monkeypatch):
	"""Checks that conda envs on macOS and Linux start through bin/activate."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	monkeypatch.setattr(jl.shutil, 'which', lambda n: '/bin/bash' if n == 'bash' else None)
	base = make_conda(tmp_path / 'miniconda3', False, base=True)
	env = make_conda(base / 'envs' / 'astro', False)
	args, _ = jl.launch_cmd(env_of(env, 'conda', base), 'notebook')
	assert args[1:3] == ['-c', 'source "$1" "$2" && exec "$3" -m jupyter "$4"']
	assert args[4:] == [str(base / 'bin' / 'activate'), str(env), str(env / 'bin' / 'python'), 'notebook']


@pytest.mark.parametrize('os_name', ['windows', 'linux'])
def test_no_activate(tmp_path, monkeypatch, os_name):
	"""Starts venv and conda envs that have no activate script."""
	monkeypatch.setattr(jl, 'OS', os_name)
	monkeypatch.setenv('PYTHONHOME', '/somewhere')
	win = os_name == 'windows'
	v = make_venv(tmp_path / 'proj' / '.venv', win)
	args, vars_ = jl.launch_cmd(env_of(v, 'venv'), 'lab')
	assert args[1:] == ['-m', 'jupyter', 'lab'] and vars_['VIRTUAL_ENV'] == str(v)
	assert vars_['PATH'].split(os.pathsep)[0] == str(v / ('Scripts' if win else 'bin'))
	assert 'PYTHONHOME' not in vars_
	c = make_conda(tmp_path / 'lonely_env', win)
	if win:
		(c / 'Library' / 'bin').mkdir(parents=True)
	args, vars_ = jl.launch_cmd(env_of(c, 'conda'), 'lab')
	assert vars_['CONDA_PREFIX'] == str(c)
	path = vars_['PATH'].split(os.pathsep)
	if win:
		assert path[:3] == [str(c), str(c / 'Library' / 'bin'), str(c / 'Scripts')]
	else:
		assert path[0] == str(c / 'bin')


@pytest.fixture(scope='module')
def real_venv(tmp_path_factory):
	"""A real venv with the Jupyter stand-in installed as the module 'jupyter'."""
	d = tmp_path_factory.mktemp('real') / 'venv'
	subprocess.run([sys.executable, '-m', 'venv', '--without-pip', str(d)], check=True)
	py = jl.python_in(d)
	site = subprocess.run([str(py), '-c', 'import sysconfig; print(sysconfig.get_paths()["purelib"])'],
	                      capture_output=True, text=True, check=True).stdout.strip()
	Path(site, 'jupyter.py').write_text(STUB)
	touch(py.parent / ('jupyter-lab.exe' if os.name == 'nt' else 'jupyter-lab'))
	return d


def test_start_venv(real_venv, tmp_path, monkeypatch):
	"""Starts the Jupyter stand-in through a real venv."""
	out = tmp_path / 'out.json'
	monkeypatch.setenv('STUB_OUT', str(out))
	folder = tmp_path / 'my notebooks'
	folder.mkdir()
	env = env_of(real_venv, 'venv')
	assert jl.run_jupyter(env, 'lab', str(folder)) == 0
	r = json.loads(out.read_text())
	assert r['argv'] == ['lab'] and r['cwd'] == str(folder)
	assert Path(r['prefix']).resolve() == real_venv.resolve() and r['VIRTUAL_ENV'] == str(real_venv)


@pytest.mark.skipif(os.name == 'nt', reason='bash activation is for macOS and Linux')
def test_start_conda(real_venv, tmp_path, monkeypatch):
	"""A conda-style installation whose activate script must run before Jupyter."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	base = make_conda(tmp_path / 'miniforge3', False, base=True)
	(base / 'bin' / 'activate').write_text(
		'export CONDA_PREFIX="$1"\nexport ACTIVATED=yes\nexport PATH="$1/bin:$PATH"\n')
	env = make_conda(base / 'envs' / 'astro', False)
	py = env / 'bin' / 'python'
	py.write_text(f'#!/bin/sh\nexec "{real_venv / "bin" / "python"}" "$@"\n')
	py.chmod(0o755)
	out = tmp_path / 'out.json'
	monkeypatch.setenv('STUB_OUT', str(out))
	assert jl.run_jupyter(env_of(env, 'conda', base), 'notebook', str(tmp_path)) == 0
	r = json.loads(out.read_text())
	assert r['argv'] == ['notebook'] and r['ACTIVATED'] == 'yes'
	assert r['CONDA_PREFIX'] == str(env) and r['PATH0'] == str(env / 'bin')


def test_start_fails(tmp_path, capsys):
	"""Checks that a failed start is reported and not a crash."""
	env = dict(name='x', kind='system', prefix=str(tmp_path), python=str(tmp_path / 'nope'), base=None, apps=[])
	assert jl.run_jupyter(env, 'lab', str(tmp_path)) == 1
	assert 'Could not start Jupyter' in capsys.readouterr().out
