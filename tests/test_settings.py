import json
import os

from conftest import jl


def test_home_drives(fake_home, tmp_path, monkeypatch):
	"""Checks that the home folder and the drives are listed."""
	(fake_home / 'Desktop').mkdir()
	(fake_home / 'Documents').mkdir()
	monkeypatch.setattr(jl, 'drives', lambda: ['C:\\', 'E:\\', 'S:\\'])
	assert jl.default_locs() == [str(fake_home), 'C:\\', 'E:\\', 'S:\\']
	assert jl.Settings().locs() == [str(fake_home), 'C:\\', 'E:\\', 'S:\\']


def test_list_edits(fake_home, tmp_path, monkeypatch):
	"""Adds, deletes, undoes and resets folders in the list."""
	monkeypatch.setattr(jl, 'drives', lambda: ['C:\\', 'E:\\'])
	s = jl.Settings()
	start = s.locs()
	assert start == [str(fake_home), 'C:\\', 'E:\\']
	assert s.add_loc('E:\\Data_Science') and not s.add_loc('E:\\Data_Science')
	s.add_loc('E:\\Astrophysics')
	s.del_loc('C:\\')                                # a default folder: hidden
	s.del_loc('E:\\Data_Science')                    # an added folder: removed
	assert s.locs() == [str(fake_home), 'E:\\', 'E:\\Astrophysics']
	assert jl.Settings().locs() == s.locs()        # kept in the settings file
	assert s.undo() and 'E:\\Data_Science' in s.locs()
	assert s.undo() and 'C:\\' in s.locs()
	s.reset_locs()
	assert s.locs() == start
	assert s.undo() and s.locs() == [str(fake_home), 'C:\\', 'E:\\', 'E:\\Data_Science', 'E:\\Astrophysics']
	s.del_loc('C:\\')
	s.add_loc('C:\\')                                   # adding a hidden default shows it again
	assert s.locs().count('C:\\') == 1
	while s.undo():
		pass
	assert s.locs() == start and not s.undo()


def test_undo_limit(fake_home):
	"""Checks that the undo history keeps only the last UNDO_STEPS changes."""
	s = jl.Settings()
	for i in range(jl.UNDO_STEPS + 10):
		s.add_loc(f'/folder{i}')
	assert len(s.data['undo']) == jl.UNDO_STEPS


def test_delete_default(fake_home):
	"""Checks that deleting the default folder clears it from the default."""
	s = jl.Settings()
	s.add_loc('/data')
	s.data['default'] = {'location': '/data'}
	s.del_loc('/data')
	assert 'location' not in s.data['default']


def test_broken_settings(fake_home, tmp_path):
	"""Checks that a broken settings file is ignored."""
	p = tmp_path / 'config' / 'settings.json'
	p.parent.mkdir(parents=True)
	p.write_text('{not json')
	s = jl.Settings()
	assert s.data['added'] == [] and s.locs() == [str(fake_home)]
	s.add_loc('/x')
	assert json.loads(p.read_text())['added'] == ['/x']


def test_clean_path(fake_home, monkeypatch):
	"""Checks quotes, spaces, ~ and variables in typed folders."""
	monkeypatch.setenv('PROJ', '/work')
	assert os.path.normpath(jl.clean_path('  "~/Thesis"  ')) == str(fake_home / 'Thesis')
	assert jl.clean_path("'$PROJ/run 1'") == '/work/run 1'
	assert jl.clean_path('   ') == ''
	odd = fake_home / 'cost $HOME %PATH%'
	odd.mkdir()
	assert jl.clean_path(str(odd)) == str(odd)              # an existing folder is taken as typed
	monkeypatch.setattr(jl, 'OS', 'windows')
	assert jl.clean_path('E:') == 'E:\\'
	assert jl.clean_path('"E:\\Data Science"') == 'E:\\Data Science'


def test_config_dir(monkeypatch, tmp_path):
	"""Checks the settings folder on each system."""
	monkeypatch.delenv('JUPYTER_LAUNCHER_CONFIG', raising=False)
	monkeypatch.setenv('JUPYTER_LAUNCHER_HOME', str(tmp_path))
	monkeypatch.setenv('APPDATA', str(tmp_path / 'Roaming'))
	monkeypatch.delenv('XDG_CONFIG_HOME', raising=False)
	for os_name, expect in [('windows', tmp_path / 'Roaming' / 'jupyter-launcher'),
	                        ('darwin', tmp_path / 'Library' / 'Application Support' / 'jupyter-launcher'),
	                        ('linux', tmp_path / '.config' / 'jupyter-launcher')]:
		monkeypatch.setattr(jl, 'OS', os_name)
		assert jl.config_dir() == expect
