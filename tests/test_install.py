import os
import stat
import subprocess
import sys

import pytest

import install
from conftest import jl, make_conda, touch


@pytest.fixture
def inst(fake_home, monkeypatch):
	"""install.py with the fake home, and with external programs recorded instead of run."""
	calls = []
	real_run = subprocess.run

	def fake_run(cmd, *a, **k):
		"""Records the command. PowerShell's desktop question gets the OneDrive desktop."""
		calls.append(cmd)
		if cmd[:3] == ['powershell', '-NoProfile', '-Command']:          # the desktop folder
			return subprocess.CompletedProcess(cmd, 0, stdout=str(fake_home / 'OneDrive' / 'Desktop') + '\n')
		if cmd[0] in ('powershell', 'osascript', 'gio', 'xdg-user-dir'):
			return subprocess.CompletedProcess(cmd, 0, stdout='')
		return real_run(cmd, *a, **k)
	monkeypatch.setattr(install.subprocess, 'run', fake_run)
	monkeypatch.setattr(install.shutil, 'which', lambda n: '/usr/bin/' + n if n == 'gio' else None)
	return calls


def set_os(monkeypatch, name):
	"""Pretends to be on another system, in install.py and the launcher."""
	monkeypatch.setattr(install, 'OS', name)
	monkeypatch.setattr(jl, 'OS', name)


def test_install_linux(fake_home, inst, monkeypatch):
	"""Installs and uninstalls the shortcut on Linux."""
	set_os(monkeypatch, 'linux')
	(fake_home / 'Desktop').mkdir()
	env = make_conda(fake_home / 'miniforge3', False, base=True)
	icon = touch(env / 'share' / 'icons' / 'hicolor' / 'scalable' / 'apps' / 'jupyterlab.svg', '<svg/>')
	install.main(['--python', '/usr/bin/python3'])
	menu = fake_home / '.local' / 'share' / 'applications' / 'jupyter-launcher.desktop'
	desk = fake_home / 'Desktop' / 'jupyter-launcher.desktop'
	for f in (menu, desk):
		text = f.read_text()
		assert f'Exec="/usr/bin/python3" "{install.LAUNCHER}"' in text
		assert f'Icon={icon}' in text and 'Terminal=true' in text
		assert os.name == 'nt' or f.stat().st_mode & stat.S_IXUSR
	assert ['gio', 'set', str(desk), 'metadata::trusted', 'true'] in inst
	install.main(['--uninstall'])
	assert not menu.exists() and not desk.exists()


def test_install_windows(fake_home, inst, monkeypatch, tmp_path):
	"""Checks the .bat file and the desktop shortcut on Windows."""
	set_os(monkeypatch, 'windows')
	monkeypatch.setattr(install, 'HERE', tmp_path / 'E' / 'jupyter launcher')
	monkeypatch.setattr(install, 'LAUNCHER', install.HERE / 'jupyter_launcher.py')
	(fake_home / 'OneDrive' / 'Desktop').mkdir(parents=True)
	env = make_conda(fake_home / 'anaconda3', True, base=True)
	ico = touch(env / 'Lib' / 'site-packages' / 'jupyter_server' / 'static' / 'favicon.ico')
	install.main(['--python', 'C:\\Users\\x\\anaconda3\\python.exe'])
	bat = install.HERE / 'Jupyter Launcher.bat'
	assert bat.read_bytes() == (b'@echo off\r\n"C:\\Users\\x\\anaconda3\\python.exe" "'
	                            + str(install.LAUNCHER).encode() + b'" %*\r\nif errorlevel 1 pause\r\n')
	ps = [c for c in inst if c[0] == 'powershell' and '-ExecutionPolicy' in c][0][-1]
	lnk = fake_home / 'OneDrive' / 'Desktop' / 'Jupyter Launcher.lnk'
	assert f"CreateShortcut('{lnk}')" in ps and f"TargetPath = '{bat}'" in ps
	assert f"IconLocation = '{ico},0'" in ps and "WorkingDirectory = '" in ps


def test_win_quotes(fake_home, inst, monkeypatch, tmp_path):
	"""Checks the Windows commands with quotes and spaces in the paths."""
	set_os(monkeypatch, 'windows')
	monkeypatch.setattr(install, 'HERE', tmp_path / "Pritam's tools")
	monkeypatch.setattr(install, 'LAUNCHER', install.HERE / 'jupyter_launcher.py')
	install.main(['--icon', str(touch(tmp_path / 'my.ico'))])
	ps = [c for c in inst if '-ExecutionPolicy' in c][0][-1]
	assert "Pritam''s tools" in ps                               # quote doubled for PowerShell


def test_install_macos(fake_home, inst, monkeypatch, tmp_path):
	"""Checks the .command file and its icon on macOS."""
	set_os(monkeypatch, 'darwin')
	(fake_home / 'Desktop').mkdir()
	icon = touch(tmp_path / 'jupyter.png')
	install.main(['--icon', str(icon), '--python', '/opt/homebrew/bin/python3'])
	cmd = fake_home / 'Desktop' / 'Jupyter Launcher.command'
	assert cmd.read_text() == f'#!/bin/bash\nexec "/opt/homebrew/bin/python3" "{install.LAUNCHER}" "$@"\n'
	assert os.name == 'nt' or cmd.stat().st_mode & stat.S_IXUSR
	js = [c for c in inst if c[0] == 'osascript'][0][-1]
	assert str(icon) in js and str(cmd) in js and 'setIconForFileOptions' in js


def test_dry_run(fake_home, inst, monkeypatch, capsys):
	"""Checks --dry-run, and an install with no icon found."""
	set_os(monkeypatch, 'linux')
	install.main(['--dry-run'])
	assert not (fake_home / '.local').exists()
	assert 'none found' in capsys.readouterr().out               # no Jupyter installed: no icon
	with pytest.raises(SystemExit):
		install.main(['--icon', str(fake_home / 'nope.ico')])


def test_shortcut_runs(fake_home, monkeypatch):
	"""The Exec line written for Linux runs the launcher (it shows its first screen)."""
	set_os(monkeypatch, 'linux')
	install.main(['--python', sys.executable])
	text = (fake_home / '.local' / 'share' / 'applications' / 'jupyter-launcher.desktop').read_text()
	exec_line = [l for l in text.splitlines() if l.startswith('Exec=')][0][5:]
	r = subprocess.run(exec_line + ' --help', shell=True, capture_output=True, text=True)
	assert r.returncode == 0 and 'ENTER' in r.stdout
