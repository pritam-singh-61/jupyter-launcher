"""The launcher in a real terminal (pseudo-terminal): raw key presses, arrow keys,
BACKSPACE as the terminal sends it, and a real start of the Jupyter stand-in."""
import json
import os
import select
import sys
import time
from pathlib import Path

import pytest

from test_launch import real_venv  # noqa: F401  (fixture)

pty = pytest.importorskip('pty', reason='pseudo-terminals exist on macOS and Linux only')

ROOT = Path(__file__).resolve().parent.parent


def session(home, config, out, steps):
	"""Runs the launcher in a pseudo-terminal; steps are (text to wait for, keys to type)."""
	pid, fd = pty.fork()
	if pid == 0:
		os.environ.update(JUPYTER_LAUNCHER_HOME=str(home), JUPYTER_LAUNCHER_CONFIG=str(config),
		                  STUB_OUT=str(out), PATH='/usr/bin:/bin', TERM='xterm')
		os.chdir(home)
		os.execv(sys.executable, [sys.executable, str(ROOT / 'jupyter_launcher.py')])
	seen = ''
	try:
		for wait_for, keys in steps:
			end = time.time() + 20
			while wait_for not in seen:
				if time.time() > end:
					raise AssertionError(f'never saw {wait_for!r}; screen so far:\n{seen[-1500:]}')
				if select.select([fd], [], [], 0.2)[0]:
					try:
						seen += os.read(fd, 4096).decode(errors='ignore')
					except OSError:
						break
			seen = seen[seen.index(wait_for) + len(wait_for):]
			time.sleep(0.4)                    # the program is back to reading keys by now
			os.write(fd, keys.encode())
		# the program's last screen has to be read while waiting, a full terminal buffer
		# (small on macOS) would stop the program from exiting
		end = time.time() + 20
		while True:
			done, status = os.waitpid(pid, os.WNOHANG)
			if done:
				return status
			if time.time() > end:
				os.kill(pid, 9)
				os.waitpid(pid, 0)
				raise AssertionError(f'the launcher did not exit; screen so far:\n{seen[-1500:]}')
			if select.select([fd], [], [], 0.1)[0]:
				try:
					seen += os.read(fd, 4096).decode(errors='ignore')
				except OSError:
					time.sleep(0.05)
	finally:
		try:
			os.close(fd)
		except OSError:
			pass


def test_terminal_session(real_venv, tmp_path):
	"""Runs a whole session in a real terminal."""
	home = tmp_path / 'home'
	(home / 'work').mkdir(parents=True)
	(home / 'proj').mkdir()
	os.symlink(real_venv, home / 'proj' / '.venv')
	out = tmp_path / 'out.json'
	status = session(home, tmp_path / 'cfg', out, [
		('for more options', '\x1b[A'),            # an arrow key does nothing
		('for more options', ' '),
		('Select the environment', '1'),
		('Select the location', 'c'),
		('Enter the location', str(home / 'work') + '\r'),
		('Add this location to the list', 'y'),
		('Select the application', '1'),
		('to restart(default)', 'd'),               # makes this the default
		('Saved as the default', ''),
		('to restart(default)', '\x7f'),            # BACKSPACE as a terminal sends it
		('for more options', '\r'),                 # ENTER starts the new default
		('Jupyter has stopped', 'q'),
	])
	assert os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0
	r = json.loads(out.read_text())
	assert r['argv'] == ['lab'] and r['cwd'] == str(home / 'work')
	assert Path(r['VIRTUAL_ENV']).name == '.venv'
	saved = json.loads((tmp_path / 'cfg' / 'settings.json').read_text())
	assert saved['added'] == [str(home / 'work')]


def test_ctrl_c(tmp_path):
	"""Checks that Ctrl+C closes the launcher."""
	home = tmp_path / 'home'
	home.mkdir()
	status = session(home, tmp_path / 'cfg', tmp_path / 'o.json', [('Press', '\x03')])
	assert os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0
