"""Stress tests: many environments and folders, random key presses, unusual names and paths,
damaged settings files, and large folder trees."""
import json
import os
import random
import string
import sys
import time

import pytest

from conftest import PIPE, Script, jl, launcher, make_conda, make_venv

ENTER, SPACE, BACK, ESC = '\r', ' ', '\x08', '\x1b'


@pytest.fixture(autouse=True)
def no_pauses(monkeypatch):
	"""Skips the one-second pauses."""
	monkeypatch.setattr(jl.time, 'sleep', lambda t: None)


def many_envs(home, n, apps=('lab', 'notebook')):
	"""A miniforge install with n envs in total."""
	base = make_conda(home / 'miniforge3', False, base=True, apps=apps)
	for i in range(n - 1):
		make_conda(base / 'envs' / f'env{i:03d}', False, apps=apps)


def keys_to_pick(index, reserved):
	"""Page turns and the key that select item number index in a menu."""
	keys = jl.labels(len(jl.ITEM_KEYS), reserved)
	page, pos = divmod(index, len(keys))
	return ['>'] * page + [keys[pos]]


@pytest.mark.parametrize('n', [9, 10, 33, 34, 50, 120])
def test_many_envs(fake_home, monkeypatch, n):
	"""Picks every position in lists of up to 120 envs."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	many_envs(fake_home, n)
	envs = launcher(Script([])).envs
	assert len(envs) == n
	for i in sorted(i for i in {0, 8, 9, n // 2, n - 2, n - 1} if i < n):
		s = Script([SPACE] + keys_to_pick(i, 'rs') + ['1', '1', ENTER, 'x'])
		launcher(s, jl.Settings()).run()
		assert s.started[0][0] == envs[i]['name'], (n, i)


def test_page_wrap(fake_home, monkeypatch):
	"""Checks that < on the first page goes to the last page."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	many_envs(fake_home, 50)
	envs = launcher(Script([])).envs
	s = Script([SPACE, '<', '1', '1', '1', ENTER, 'x'])          # from page 1 back to the last page
	launcher(s, jl.Settings()).run()
	per = len(jl.labels(len(jl.ITEM_KEYS), 'rs'))
	assert s.started[0][0] == envs[per]['name']


def test_item_keys():
	"""Checks that an item key never does an action, however long the list."""
	for reserved in ('', 'rs', 'cdux', 'abcdefghijklmnopqrstuvwxyz'):
		keys = jl.labels(len(jl.ITEM_KEYS), reserved)
		assert not set(keys) & set(reserved)
		assert not set(keys) & set('<>,. \r\x08\x1b')
		assert len(keys) == len(set(keys))


def test_many_locs(fake_home, tmp_path, monkeypatch):
	"""Picks and deletes folders in a list of 81, on several pages."""
	monkeypatch.setattr(jl, 'OS', 'linux')       # the venv below has the Linux layout
	st = jl.Settings()
	folders = []
	for i in range(80):
		d = tmp_path / 'data' / f'run{i:02d}'
		d.mkdir(parents=True)
		st.add_loc(str(d))
		folders.append(str(d))
	make_venv(fake_home / 'p' / '.venv', False)
	locs = st.locs()
	assert len(locs) == 81                                          # home + 80
	for i in (0, 30, 31, 60, 80):
		s = Script([SPACE, '1'] + keys_to_pick(i, 'cdux') + ['1', ENTER, 'x'])
		launcher(s, jl.Settings()).run()
		assert s.started[0][2] == locs[i], i
	# deletes the folder at position 65 (third page), then undoes it
	s = Script([SPACE, '1', 'd'] + keys_to_pick(65, '') + ['u', 'd', BACK, '1', '1', ENTER, 'x'])
	launcher(s, jl.Settings()).run()
	assert jl.Settings().locs() == locs                        # deleted and restored
	s = Script([SPACE, '1', 'd'] + keys_to_pick(65, '') + [BACK, 'x'])
	launcher(s, jl.Settings()).run()
	assert locs[65] not in jl.Settings().locs() and len(jl.Settings().locs()) == 80


def test_random_keys(fake_home, tmp_path, monkeypatch):
	"""Throws thousands of random keys at it, special keys too. It must never crash, and
	whatever it starts has to be a real env, folder and app."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	many_envs(fake_home, 40, apps=('lab',))
	make_conda(fake_home / 'miniforge3' / 'envs' / 'zz_nojupyter', False, apps=())
	for i in range(45):
		(tmp_path / 'f' / f'd{i}').mkdir(parents=True)
	pool = list(string.ascii_letters + string.digits + string.punctuation) + \
	       [ENTER, SPACE, BACK, ESC, '', '\t', 'é', '\x00'] * 6
	lines = [str(tmp_path / 'f' / 'd3'), str(tmp_path / 'missing'), '', '  "' + str(tmp_path / 'f') + '"  ',
	         '~', '$HOME', 'C:', 'no\\such\\folder', 'ünïcødé', str(tmp_path / 'f' / 'd7') + '/']
	for seed in range(8):
		rng = random.Random(seed)
		s = Script([rng.choice(pool) for _ in range(4000)], [rng.choice(lines) for _ in range(400)])
		l = launcher(s, jl.Settings())
		l.run()                                                      # ends at the end of the keys
		names = {e['name'] for e in l.envs}
		for env, app, folder in s.started:
			assert env in names and app in ('lab', 'notebook') and os.path.isdir(folder)
			assert env != 'zz_nojupyter (conda)'                    # never started without Jupyter
		st = jl.Settings()
		assert all(isinstance(p, str) for p in st.locs())
		assert len(st.data['undo']) <= jl.UNDO_STEPS


@pytest.mark.parametrize('content', ['', 'null', '[]', '"text"', '42', '{"envs": "x"}',
                                     '{"envs": [1, {"name": 2}], "added": [3, null, "ok"], "default": [],'
                                     ' "undo": [5, {"added": 1}], "search": {"a": 1}}',
                                     '{"default": {"env": 5, "location": ["x"], "app": "lab"}}',
                                     '\x00\x01binary', '{"envs": [{"name": "a", "kind": "venv", '
                                     '"prefix": "/nope", "python": "/nope/bin/python", "apps": []}]}'])
def test_damaged_settings(fake_home, tmp_path, monkeypatch, content):
	"""Reads settings files with wrong types and junk in them."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	make_venv(fake_home / 'p' / '.venv', False)
	p = tmp_path / 'config' / 'settings.json'
	p.parent.mkdir(parents=True, exist_ok=True)
	p.write_text(content)
	s = Script([ENTER, 'x'])
	launcher(s).run()
	assert s.started == [('p/.venv (venv)', 'lab', str(fake_home))]
	json.loads(p.read_text())                                        # rewritten as valid JSON


def test_odd_names(fake_home, tmp_path, monkeypatch):
	"""Spaces, &, | (not on Windows), parentheses, quotes, unicode and very long names."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	odd = fake_home / f'Données & Analysis (2026){PIPE} test' / "Pritam's ñ 分析"
	make_venv(odd / '.venv', False)
	long_name = 'x' * (100 if os.name == 'nt' else 200)      # Windows paths stay under 260 characters
	make_venv(fake_home / long_name, False)
	folder = tmp_path / 'E' / f'Data & Science{PIPE} (copy) %PATH% $HOME'
	folder.mkdir(parents=True)
	envs = launcher(Script([])).envs
	assert {e['name'] for e in envs} == {"Pritam's ñ 分析/.venv (venv)", f'{long_name} (venv)'}
	odd_i = [e['name'] for e in envs].index("Pritam's ñ 分析/.venv (venv)")
	s = Script([SPACE, str(odd_i + 1), 'c', 'y', '1', ENTER, 'x'], lines=[str(folder)])
	launcher(s, jl.Settings()).run()
	assert s.started == [("Pritam's ñ 分析/.venv (venv)", 'lab', str(folder))]
	assert str(folder) in jl.Settings().locs()                 # saved and read back (UTF-8)


def test_win_special_chars(tmp_path, monkeypatch):
	"""Checks the Windows command with & | ( ) ^ in the paths."""
	monkeypatch.setattr(jl, 'OS', 'windows')
	base = make_conda(tmp_path / 'Ana conda & co', True, base=True)
	env = make_conda(base / 'envs' / 'a&b (x) ^', True)
	args, _ = jl.launch_cmd(dict(name='e', kind='conda', prefix=str(env), python=str(env / 'python.exe'),
	                                 base=str(base), apps=['lab']), 'lab')
	# every path is inside double quotes, so cmd reads & | ( ) ^ in them as plain text
	inner = args[len('cmd /s /c "'):-1]
	assert inner == f'"{base / "Scripts" / "activate.bat"}" "{env}" && "{env / "python.exe"}" -m jupyter lab'


def test_start_odd_folder(tmp_path, monkeypatch):
	"""Starts Jupyter in a folder with &, | and accents in its name."""
	from test_launch import STUB
	import subprocess
	d = tmp_path / 'v env & (1)'
	subprocess.run([sys.executable, '-m', 'venv', '--without-pip', str(d)], check=True)
	py = jl.python_in(d)
	site = subprocess.run([str(py), '-c', 'import sysconfig; print(sysconfig.get_paths()["purelib"])'],
	                      capture_output=True, text=True, check=True).stdout.strip()
	open(os.path.join(site, 'jupyter.py'), 'w').write(STUB)
	folder = tmp_path / f'Données & notes{PIPE} (2026)'
	folder.mkdir()
	out = tmp_path / 'out.json'
	monkeypatch.setenv('STUB_OUT', str(out))
	env = dict(name='v', kind='venv', prefix=str(d), python=str(py), base=None, apps=['lab'])
	assert jl.run_jupyter(env, 'notebook', str(folder)) == 0
	r = json.loads(out.read_text())
	assert r['cwd'] == str(folder) and r['argv'] == ['notebook']


def test_big_tree(fake_home, monkeypatch):
	"""Searches a tree of 3,600 folders with 300 venvs in it."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	for i in range(300):                                            # 300 projects with a venv each
		make_venv(fake_home / 'projects' / f'p{i:03d}' / '.venv', False)
	for i in range(60):                                             # and 3,600 other folders
		for j in range(60):
			(fake_home / 'data' / f'a{i}' / f'b{j}').mkdir(parents=True)
	t = time.monotonic()
	envs = jl.Scanner().scan()
	assert len(envs) == 300 and time.monotonic() - t < jl.SCAN_SECONDS + 2


def test_time_limit(fake_home, monkeypatch):
	"""Checks that the search stops at SCAN_SECONDS."""
	monkeypatch.setattr(jl, 'OS', 'linux')
	monkeypatch.setattr(jl, 'SCAN_SECONDS', 0.3)
	for i in range(40):
		for j in range(40):
			(fake_home / f'a{i}' / f'b{j}' / 'c').mkdir(parents=True)
	slow = jl.Scanner.is_venv

	def is_venv_slowly(p):
		"""is_venv, but 1 ms slower per folder."""
		time.sleep(0.001)
		return slow(p)
	monkeypatch.setattr(jl.Scanner, 'is_venv', staticmethod(is_venv_slowly))
	t = time.monotonic()
	jl.Scanner().scan()
	assert time.monotonic() - t < 2.5                               # home and cwd: two limits at most


def test_long_undo(fake_home):
	"""Runs long chains of adds, deletes and undos."""
	st = jl.Settings()
	rng = random.Random(1)
	for step in range(500):
		action = rng.choice(['add', 'remove', 'undo', 'reset'])
		if action == 'add':
			st.add_loc(f'/data/{rng.randint(0, 30)}')
		elif action == 'remove' and st.locs():
			st.del_loc(rng.choice(st.locs()))
		elif action == 'undo':
			st.undo()
		else:
			st.reset_locs()
		locs = st.locs()
		assert len(locs) == len(set(locs)) and len(st.data['undo']) <= jl.UNDO_STEPS
	assert jl.Settings().locs() == st.locs()
