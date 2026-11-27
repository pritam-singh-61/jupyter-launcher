import os

import pytest

from conftest import Script, jl, launcher, make_conda, make_venv

ENTER, SPACE, BACK, ESC = '\r', ' ', '\x08', '\x1b'


@pytest.fixture
def setup(fake_home, tmp_path, monkeypatch):
	"""Anaconda like on my laptop: base without Jupyter, Data_Science with both apps and
	gw-py39 with only Notebook. Plus an E drive with Data_Science and Astrophysics in it."""
	monkeypatch.setattr(jl, 'OS', 'windows')
	base = make_conda(fake_home / 'anaconda3', True, apps=(), base=True)
	make_conda(base / 'envs' / 'Data_Science', True)
	make_conda(base / 'envs' / 'gw-py39', True, apps=('notebook',))
	folders = {n: tmp_path / 'E' / n for n in ('Data_Science', 'Astrophysics')}
	for f in folders.values():
		f.mkdir(parents=True)
	monkeypatch.setattr(jl, 'drives', lambda: [str(tmp_path / 'E')])
	return folders


def test_enter_default(setup, fake_home, tmp_path):
	"""Checks that ENTER starts the default and any key then closes it."""
	s = Script([ENTER, 'x'])
	launcher(s).run()
	# first run: the first environment that has JupyterLab, the home folder, JupyterLab
	assert s.started == [('Data_Science (conda)', 'lab', str(fake_home))]


def test_back_after_stop(setup, fake_home):
	"""Checks that ENTER after Jupyter stops goes back to the launcher."""
	s = Script([ENTER, ENTER, 'q'])
	launcher(s).run()
	assert len(s.started) == 1


def test_pick_all(setup, tmp_path):
	"""Picks the environment, folder and app through the menus."""
	# environments: 1 base, 2 Data_Science, 3 gw-py39; locations: 1 home, 2 E
	s = Script([SPACE, '3', '2', '2', ENTER, 'x'])
	launcher(s).run()
	assert s.started == [('gw-py39 (conda)', 'notebook', str(tmp_path / 'E'))]


def test_reselect(setup, fake_home, tmp_path):
	"""Checks SPACE (pick again) and BACKSPACE (back to the default) on the last screen."""
	s = Script([SPACE, '3', '2', '2',
	            SPACE, '2', '1', '1',          # SPACE on the confirm screen: choose again
	            BACK,                          # BACKSPACE: back to the default
	            ENTER, 'x'])
	launcher(s).run()
	assert s.started == [('Data_Science (conda)', 'lab', str(fake_home))]


def test_bad_keys(setup, fake_home, capsys, monkeypatch, tmp_path):
	"""Checks that keys that mean nothing are refused."""
	monkeypatch.setattr(jl.time, 'sleep', lambda t: None)
	s = Script(['z', SPACE, '9', '2', 'k', '1', '7', '1', 'm', ENTER, 'x'])
	launcher(s).run()
	assert capsys.readouterr().out.count('Press a valid key.') == 5
	assert s.started == [('Data_Science (conda)', 'lab', str(fake_home))]


def test_save_as_default(setup, tmp_path):
	"""Saves a choice as the default with D, then ENTER starts it."""
	s = Script([SPACE, '3', '2', '2', 'd', BACK, 'q'])
	l = launcher(s)
	l.run()
	assert s.started == []
	s2 = Script([ENTER, 'x'])
	launcher(s2, jl.Settings()).run()                 # a new start of the launcher
	assert s2.started == [('gw-py39 (conda)', 'notebook', str(tmp_path / 'E'))]


def test_custom_added(setup, tmp_path):
	"""Adds a typed folder to the list after Y."""
	path = setup['Data_Science']
	s = Script([SPACE, '2', 'c', 'y', '1', ENTER, 'x'], lines=[f'  "{path}"  '])
	launcher(s).run()
	assert s.started == [('Data_Science (conda)', 'lab', str(path))]
	assert str(path) in jl.Settings().locs()


def test_custom_not_added(setup):
	"""Starts in a typed folder without adding it to the list (N)."""
	path = setup['Astrophysics']
	s = Script([SPACE, '2', 'c', 'n', '1', ENTER, 'x'], lines=[str(path)])
	launcher(s).run()
	assert s.started[0][2] == str(path) and str(path) not in jl.Settings().locs()


def test_custom_retry(setup, tmp_path, capsys):
	"""Asks again after C until the typed folder exists."""
	f = tmp_path / 'notes.txt'
	f.write_text('x')
	path = setup['Astrophysics']
	s = Script([SPACE, '2', 'c', 'n', '1', ENTER, 'x'],
	           lines=[str(tmp_path / 'missing'), str(f), str(path)])
	launcher(s).run()
	out = capsys.readouterr().out
	assert 'is not a folder that exists' in out and 'is a file, not a folder' in out
	assert s.started[0][2] == str(path)


def test_custom_cancel(setup, fake_home, tmp_path):
	"""Checks that an empty line after C goes back to the list."""
	s = Script([SPACE, '2', 'c', '1', '1', ENTER, 'x'], lines=[''])
	launcher(s).run()
	assert s.started[0][2] == str(fake_home)            # empty line: back to the list


def test_delete_undo_reset(setup, fake_home, tmp_path, monkeypatch):
	"""Deletes folders through the menus, then undoes and resets."""
	monkeypatch.setattr(jl.time, 'sleep', lambda t: None)
	st = jl.Settings()
	st.add_loc(str(setup['Data_Science']))
	st.add_loc(str(setup['Astrophysics']))
	# list: 1 home, 2 E, 3 Data_Science, 4 Astrophysics
	s = Script([SPACE, '2', 'd', '3', 'd', '1',          # deletes Data_Science, then home
	            'u',                                     # undo: home is back
	            'x',                                     # reset: only home and E
	            '2', '1', ENTER, 'x'])
	launcher(s, st).run()
	assert s.started == [('Data_Science (conda)', 'lab', str(tmp_path / 'E'))]
	assert jl.Settings().locs() == [str(fake_home), str(tmp_path / 'E')]
	assert jl.Settings().undo()                          # the reset itself can be undone
	assert str(setup['Astrophysics']) in jl.Settings().locs()


def test_delete_cancel(setup, fake_home, monkeypatch):
	"""Checks that BACKSPACE in the delete list cancels the deletion."""
	monkeypatch.setattr(jl.time, 'sleep', lambda t: None)
	s = Script([SPACE, '2', 'd', 'z', BACK, '1', '1', ENTER, 'x'])   # z: not a location; BACKSPACE cancels
	launcher(s).run()
	assert len(jl.Settings().locs()) == 2 and len(s.started) == 1


def test_missing_jupyter(setup, fake_home, tmp_path, capsys):
	"""Checks that a missing app only shows the install commands."""
	s = Script([SPACE, '1', '1', '2', ENTER, 'z',            # base has no Jupyter
	            ENTER, 'x'])                               # back on the first screen: the default
	launcher(s).run()
	out = capsys.readouterr().out
	base = fake_home / 'anaconda3'
	assert 'Jupyter Notebook is not installed in base (conda: anaconda3)' in out
	assert f'conda install -p "{base}" -c conda-forge notebook' in out
	assert f'"{base / "python.exe"}" -m pip install notebook' in out
	assert s.started == [('Data_Science (conda)', 'lab', str(fake_home))]   # nothing installed or started for base


def test_installed_later(setup, fake_home, tmp_path):
	"""Notices Jupyter installed into an env after the search."""
	launcher(Script([]))                                       # saves the list of environments
	from conftest import touch
	touch(fake_home / 'anaconda3' / 'Scripts' / 'jupyter-lab.exe')
	l = launcher(Script([]), jl.Settings())
	assert l.envs[0]['name'] == 'base (conda: anaconda3)' and l.envs[0]['apps'] == ['lab']


def test_backspace_esc(setup, fake_home, tmp_path):
	"""Checks BACKSPACE and ESC in every menu."""
	s = Script([SPACE, BACK, SPACE, '2', ESC, SPACE, '2', '1', BACK, ENTER, 'x'])
	launcher(s).run()
	assert s.started == [('Data_Science (conda)', 'lab', str(fake_home))]


def test_quit_keys(setup):
	"""Checks Q, ESC, Ctrl+C and the end of input on the first screen."""
	for keys in (['q'], [ESC], ['Q'], [KeyboardInterrupt], [], [SPACE, '2', KeyboardInterrupt]):
		s = Script(keys)
		launcher(s).run()                                    # returns without an error
		assert s.started == []


def test_loc_letters(setup, tmp_path, capsys):
	"""Checks that folders after the ninth get letters, skipping the action keys."""
	st = jl.Settings()
	for i in range(12):
		d = tmp_path / f'f{i:02d}'
		d.mkdir()
		st.add_loc(str(d))
	# 14 folders: keys 1-9 then a, b, e, f, g (c and d are actions)
	assert jl.labels(14, 'cdux') == list('123456789abefg')
	s = Script([SPACE, '2', 'e', '1', ENTER, 'x'])
	launcher(s, st).run()
	assert s.started[0][2] == str(tmp_path / 'f09')
	assert f'{jl.BOLD}e.{jl.RESET} ' in capsys.readouterr().out


def test_search_folder(setup, tmp_path, monkeypatch):
	"""Checks S (search another folder) and R (search again)."""
	monkeypatch.setattr(jl.time, 'sleep', lambda t: None)
	make_venv(tmp_path / 'W' / 'proj' / '.venv', True, apps=('lab',))
	s = Script([SPACE, 's', '4', '1', '1', ENTER, 'x'], lines=[str(tmp_path / 'W')])
	launcher(s).run()
	assert s.started[0][0] == 'proj/.venv (venv)'
	assert jl.Settings().data['search'] == [str(tmp_path / 'W')]
	make_conda(tmp_path / 'home' / 'anaconda3' / 'envs' / 'new_env', True)
	s2 = Script([SPACE, 'r', '4', '1', '1', ENTER, 'x'])
	launcher(s2, jl.Settings()).run()
	assert s2.started[0][0] == 'new_env (conda)'


def test_envs_saved(setup, fake_home, monkeypatch):
	"""Checks that the env list is saved and only searched again when needed."""
	calls = []
	real = jl.Scanner.scan
	monkeypatch.setattr(jl.Scanner, 'scan', lambda self: calls.append(1) or real(self))
	launcher(Script([]))
	launcher(Script([]), jl.Settings())
	assert len(calls) == 1                                    # the second start uses the saved list
	os.remove(fake_home / 'anaconda3' / 'envs' / 'gw-py39' / 'python.exe')
	launcher(Script([]), jl.Settings())
	assert len(calls) == 2                                    # an environment is gone: search again


def test_default_gone(setup, fake_home, tmp_path):
	"""Falls back to the home folder when the default folder is gone."""
	st = jl.Settings()
	st.data['default'] = {'location': str(fake_home / 'gone'), 'app': 'notebook'}
	s = Script([ENTER, 'x'])
	launcher(s, st).run()
	assert s.started == [('Data_Science (conda)', 'notebook', str(fake_home))]


def test_no_envs(fake_home, capsys):
	"""Checks the launcher with no Python environment at all."""
	s = Script([ENTER, 'q'])
	launcher(s).run()
	assert 'No Python environment was found' in capsys.readouterr().out and s.started == []


def test_window_title(monkeypatch):
	"""A title such as 'JupyterLab [base | S:\\]' must not run 'S:\\]' as a command."""
	monkeypatch.setattr(jl.sys.stdout, 'isatty', lambda: True)
	shell = []
	monkeypatch.setattr(jl.os, 'system', lambda cmd: shell.append(cmd))
	for os_name in ('windows', 'linux', 'darwin'):
		monkeypatch.setattr(jl, 'OS', os_name)
		jl.set_title('JupyterLab [Data_Science (conda) | S:\\] & echo hi')
	assert shell == []
