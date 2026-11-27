"""Jupyter Launcher

Starts JupyterLab or Jupyter Notebook in any Python environment and folder with a couple
of key presses.

	ENTER       starts the default (the one shown on the first screen)
	SPACE       opens the menus for the environment, folder and app
	BACKSPACE   goes back to the default
	Q           quits

It finds the environments by itself: conda (Anaconda, Miniconda, Miniforge, Mamba), venv
and virtualenv folders, pipenv, poetry, pyenv, and any Python on the PATH. The folders on
offer are your home folder, the drives and whatever you add. Your choices are saved in a
small json file (see config_dir()).

Only uses the standard library. Works on Windows, macOS and Linux.
"""

import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

OS = platform.system().lower()          # 'windows', 'darwin' or 'linux'
APPS = [('JupyterLab', 'lab'), ('Jupyter Notebook', 'notebook')]
ITEM_KEYS = '123456789abcdefghijklmnopqrstuvwxyz'      # menu items get keys in this order
SCAN_DEPTH = 3                          # folder levels searched for venvs (3 finds ~/Projects/thesis/.venv)
SCAN_SECONDS = 4.0                      # time limit per search folder, big drives are slow
UNDO_STEPS = 20                         # how many list changes U can undo
# folders that never have environments in them, or are huge, or both
SKIP_DIRS = {'node_modules', '.git', '.hg', '.svn', '__pycache__', 'site-packages', '.cache',
			 '.npm', '.cargo', '.rustup', '.gradle', '.m2', '.Trash', '$RECYCLE.BIN',
			 'System Volume Information', 'AppData', 'Library', 'Applications', 'Windows',
			 'Program Files', 'Program Files (x86)', 'ProgramData', 'proc', 'sys', 'dev'}
# usual names of a conda install folder
CONDA_BASE_NAMES = ['anaconda3', 'miniconda3', 'miniforge3', 'mambaforge', 'micromamba',
					'anaconda', 'miniconda', 'Anaconda3', 'Miniconda3', 'Miniforge3']
# venvs with these folder names are shown with the project in front, like thesis/.venv
VENV_DIR_NAMES = {'.venv', 'venv', 'env', '.env', 'virtualenv'}
BOLD, RESET = '\033[1m', '\033[0m'      # bold text in the terminal


def isfile(p):
	"""os.path.isfile. Path.is_file() is not used because it can raise PermissionError
	for folders like "System Volume Information"."""
	return os.path.isfile(p)


def isdir(p):
	"""os.path.isdir, for the same reason as isfile."""
	return os.path.isdir(p)


# ---- where things are ------------------------------------------------------------

def home():
	"""Home folder. The tests point JUPYTER_LAUNCHER_HOME to a fake one."""
	return Path(os.environ.get('JUPYTER_LAUNCHER_HOME') or Path.home())


def config_dir():
	"""Where settings.json is kept: %APPDATA%\\jupyter-launcher on Windows,
	~/Library/Application Support/jupyter-launcher on macOS and ~/.config/jupyter-launcher
	on Linux. JUPYTER_LAUNCHER_CONFIG, if set, points it to another folder."""
	if os.environ.get('JUPYTER_LAUNCHER_CONFIG'):
		return Path(os.environ['JUPYTER_LAUNCHER_CONFIG'])
	if OS == 'windows':
		base = Path(os.environ.get('APPDATA') or home() / 'AppData' / 'Roaming')
	elif OS == 'darwin':
		base = home() / 'Library' / 'Application Support'
	else:
		base = Path(os.environ.get('XDG_CONFIG_HOME') or home() / '.config')
	return base / 'jupyter-launcher'


def bin_dir(prefix):
	"""Folder with the env's executables (Scripts on Windows, bin everywhere else)."""
	if OS == 'windows':
		# some Windows envs only have bin
		return prefix / ('Scripts' if isdir(prefix / 'Scripts') or not isdir(prefix / 'bin') else 'bin')
	return prefix / 'bin'


def python_in(prefix):
	"""Path to the env's python, or None if it doesn't have one."""
	names = ['python.exe', 'Scripts/python.exe'] if OS == 'windows' else ['bin/python', 'bin/python3']
	for n in names:
		p = prefix / n
		if isfile(p):
			return p
	return None


def has_app(prefix, app):
	"""True if jupyter-lab (app='lab') or jupyter-notebook is installed in the env."""
	exe = f'jupyter-{app}' + ('.exe' if OS == 'windows' else '')
	# also accepts jupyter-lab-script.py, which some installs leave instead
	for d in (bin_dir(prefix), prefix / 'bin', prefix / 'Scripts'):
		if isfile(d / exe) or isfile(d / f'jupyter-{app}-script.py'):
			return True
	return False


# ---- finding the environments ----------------------------------------------------

def same_path(a, b):
	"""True if a and b are the same folder or file. Asks the disk first, so ~/anaconda3 and
	~/Anaconda3 count as one on macOS and Windows, where capital letters don't matter;
	falls back to the resolved text when a path is missing or can't be read."""
	try:
		return os.path.samefile(a, b)
	except OSError:
		pass
	try:
		return Path(a).resolve() == Path(b).resolve()
	except OSError:
		return str(a) == str(b)


def true_case(p):
	"""p with the capital letters its folder really has (a disk that ignores case answers
	to ~/anaconda3 when the folder is called Anaconda3)."""
	try:
		for q in p.parent.iterdir():
			if q.name.lower() == p.name.lower() and same_path(q, p):
				return q
	except OSError:
		pass
	return p


def disk_key(p):
	"""A key that is the same for every path leading to one folder: its device and inode
	numbers, or the resolved path when the disk gives no inode numbers."""
	try:
		st = os.stat(p)
		if st.st_ino:
			return f'{st.st_dev}:{st.st_ino}'
	except OSError:
		pass
	try:
		return str(Path(p).resolve())
	except OSError:
		return str(p)


class Scanner:
	"""Finds the Python environments on this computer.

	Every env ends up as a dict: name, kind (conda, venv, pyenv or system), prefix,
	python, base (for conda envs, the install whose activate script we use) and apps
	(lab, notebook or both).
	"""

	def __init__(self, extra_roots=()):
		"""extra_roots are the folders added with S, searched like the home folder."""
		self.extra_roots = [Path(r) for r in extra_roots]
		self.found = {}

	def scan(self):
		"""Searches every place an env can be and returns the sorted list."""
		# conda installs and the envs inside them
		for base in self.bases():
			self.add_conda(base, base)
			for envs_dir in (base / 'envs',):
				for p in self.children(envs_dir):
					self.add_conda(p, base)
		# envs conda knows about that live somewhere else
		for p in self.conda_txt():
			self.add_conda(p, self.base_of(p))
		for d in self.envs_dirs():
			for p in self.children(d):
				self.add_conda(p, self.base_of(p))
		# virtualenvwrapper, pipenv and poetry keep all their envs in one folder each
		for d in self.venv_dirs():
			for p in self.children(d):
				self.add_venv(p)
		# pyenv versions (pyenv-virtualenv puts real venvs in here too)
		for d in self.pyenv_dirs():
			for p in self.children(d):
				if isfile(p / 'pyvenv.cfg'):
					self.add_venv(p)
				else:
					self.add(p, 'pyenv', f'Python {p.name} (pyenv)')
		# then searches the home folder, the current folder and folders added with S
		roots = [home(), Path.cwd()] + self.extra_roots
		for r in dict.fromkeys(roots):          # dict.fromkeys drops repeats, keeps order
			self.walk(r)
		# last, Pythons on the PATH that aren't one of the envs found above
		for exe in self.path_pythons():
			prefix = exe.parent.parent if exe.parent.name in ('bin', 'Scripts') else exe.parent
			if not any(same_path(prefix, e['prefix']) for e in self.found.values()):
				self.add(prefix, 'system', f'Python {self.version(prefix, exe)} (system)', python=exe)
		return self.sorted()

	# -- conda --
	def bases(self):
		"""conda installs on this computer."""
		h = home()
		# the usual places, plus wherever the conda environment variables point
		cands = [h / n for n in CONDA_BASE_NAMES] + [h / '.local' / n for n in CONDA_BASE_NAMES]
		for root in self.sys_roots():
			cands += [root / n for n in CONDA_BASE_NAMES + ([] if OS == 'windows' else ['conda', 'base'])]
		for var in ('CONDA_EXE', 'CONDA_PYTHON_EXE', 'MAMBA_ROOT_PREFIX', 'CONDA_ROOT'):
			v = os.environ.get(var)
			if v:
				# CONDA_EXE is <install>/Scripts/conda.exe or <install>/bin/conda, so the install is two levels up
				p = Path(v)
				cands.append(p if var in ('MAMBA_ROOT_PREFIX', 'CONDA_ROOT') else p.parent.parent if p.parent.name in ('bin', 'Scripts', 'condabin') else p.parent)
		out = []
		for c in dict.fromkeys(cands):
			if self.is_conda(c):
				c = true_case(c)
				if not any(same_path(c, o) for o in out):
					out.append(c)
		return out

	@staticmethod
	def sys_roots():
		"""Places where conda gets installed for all users, outside the home folder."""
		if OS == 'windows':
			roots = [os.environ.get('LOCALAPPDATA'), os.environ.get('ProgramData'), 'C:\\ProgramData']
		else:
			roots = ['/opt', '/usr/local', '/opt/homebrew', '/opt/homebrew/Caskroom/miniforge']
		return [Path(r) for r in dict.fromkeys(roots) if r]

	def conda_txt(self):
		"""Envs conda wrote down in ~/.conda/environments.txt."""
		f = home() / '.conda' / 'environments.txt'
		out = []
		try:
			for line in f.read_text(errors='ignore').splitlines():
				line = line.strip()
				if line and not line.startswith('#'):
					out.append(Path(line))
		except OSError:
			pass
		return out

	def envs_dirs(self):
		"""~/.conda/envs plus any envs_dirs in ~/.condarc."""
		dirs = [home() / '.conda' / 'envs']
		# no yaml module in the standard library, so this reads just the envs_dirs list
		try:
			lines = (home() / '.condarc').read_text(errors='ignore').splitlines()
			inside = False
			for line in lines:
				if line.strip().startswith('envs_dirs:'):
					inside = True
				elif inside and line.strip().startswith('-'):
					dirs.append(Path(os.path.expanduser(line.strip()[1:].strip().strip('"\''))))
				elif inside and line.strip():
					inside = False
		except OSError:
			pass
		return dirs

	@staticmethod
	def is_conda(p):
		"""True if the folder is a conda install or env."""
		return isdir(p / 'conda-meta') and python_in(p) is not None

	def base_of(self, prefix):
		"""Which conda install an env belongs to, so we know whose activate script to run."""
		if isdir(prefix / 'condabin'):
			return prefix
		if prefix.parent.name == 'envs' and isdir(prefix.parent.parent / 'condabin'):
			return prefix.parent.parent
		for b in self.bases():                  # falls back to the first install found
			return b
		return None

	def add_conda(self, prefix, base):
		"""Adds a conda env. An install itself is named like "base (conda: anaconda3)"."""
		if not self.is_conda(prefix):
			return
		if base is not None and same_path(prefix, base):
			name = f'base (conda: {prefix.name})'
		else:
			name = f'{prefix.name} (conda)'
		self.add(prefix, 'conda', name, base=base)

	# -- venv, pipenv, poetry, virtualenvwrapper, pyenv --
	def venv_dirs(self):
		"""Folders where virtualenvwrapper, pipenv and poetry keep their envs."""
		h = home()
		dirs = [h / '.virtualenvs', h / '.local' / 'share' / 'virtualenvs', h / '.venvs', h / 'venvs']
		if os.environ.get('WORKON_HOME'):
			dirs.append(Path(os.path.expanduser(os.environ['WORKON_HOME'])))
		# poetry's cache folder is in a different place on each OS
		if OS == 'windows':
			local = Path(os.environ.get('LOCALAPPDATA') or h / 'AppData' / 'Local')
			dirs.append(local / 'pypoetry' / 'Cache' / 'virtualenvs')
		elif OS == 'darwin':
			dirs.append(h / 'Library' / 'Caches' / 'pypoetry' / 'virtualenvs')
		else:
			dirs.append(h / '.cache' / 'pypoetry' / 'virtualenvs')
		return dirs

	def pyenv_dirs(self):
		"""pyenv's versions folder (pyenv-win has its own)."""
		root = Path(os.environ.get('PYENV_ROOT') or home() / '.pyenv')
		return [root / 'versions', root / 'pyenv-win' / 'versions']

	@staticmethod
	def is_venv(p):
		"""True if the folder is a venv or virtualenv."""
		if isfile(p / 'pyvenv.cfg'):
			return python_in(p) is not None
		# old virtualenv versions didn't write pyvenv.cfg, the activate script gives them away
		act = p / ('Scripts' if OS == 'windows' else 'bin') / 'activate'
		return isfile(act) and python_in(p) is not None and not isdir(p / 'conda-meta')

	def add_venv(self, p):
		"""Adds a venv. Folders like .venv get the project name in front."""
		if not self.is_venv(p):
			return
		if p.name in VENV_DIR_NAMES:
			name = f'{p.parent.name}/{p.name} (venv)'
		else:
			name = f'{p.name} (venv)'
		self.add(p, 'venv', name)

	def walk(self, root, depth=0, deadline=None):
		"""Goes through the folders under root looking for venvs (and conda envs outside an install).
		Stops SCAN_DEPTH levels down, or after SCAN_SECONDS so a huge drive can't hang the launcher."""
		if deadline is None:
			deadline = time.monotonic() + SCAN_SECONDS
		if depth >= SCAN_DEPTH or time.monotonic() > deadline:
			return
		try:
			entries = list(os.scandir(root))
		except OSError:
			return
		for e in entries:
			if e.name in SKIP_DIRS:
				continue
			try:
				if not isdir(e):
					continue
				link = e.is_symlink()
			except OSError:
				continue
			p = Path(e.path)
			if self.is_venv(p):
				self.add_venv(p)
			elif self.is_conda(p):
				self.add_conda(p, self.base_of(p))
			elif not link and not (e.name.startswith('.') and e.name not in VENV_DIR_NAMES):
				# links (they can loop) and hidden folders like .git and .cache are not searched
				self.walk(p, depth + 1, deadline)

	# -- Python installations on the PATH --
	def path_pythons(self):
		"""Pythons on the PATH, plus the ones the py launcher knows about on Windows."""
		out = []
		for n in ('python', 'python3'):
			w = shutil.which(n)
			# skips the WindowsApps aliases, they only open the Store if no Store Python is installed
			if w and 'WindowsApps' not in w:
				out.append(Path(w))
		if OS == 'windows' and shutil.which('py'):
			# the py launcher can list every Python installed on the machine
			try:
				r = subprocess.run(['py', '-0p'], capture_output=True, text=True, timeout=5)
				for line in r.stdout.splitlines():      # e.g. " -V:3.12 *   C:\\...\\python.exe"
					i = line.find(':\\')
					if i > 0 and line.lower().rstrip().endswith('.exe'):
						out.append(Path(line[i - 1:].strip()))
			except (OSError, subprocess.SubprocessError, ValueError):
				pass
		uniq = []
		for p in out:
			if isfile(p) and not any(same_path(p, q) for q in uniq):
				uniq.append(p)
		return uniq

	@staticmethod
	def version(prefix, exe):
		"""Version like 3.12.1, from python --version (the folder if that doesn't work)."""
		try:
			r = subprocess.run([str(exe), '--version'], capture_output=True, text=True, timeout=5)
			v = (r.stdout or r.stderr).strip().split()
			if len(v) == 2 and v[0] == 'Python':
				return v[1]
		except (OSError, subprocess.SubprocessError):
			pass
		return str(prefix)

	# -- bookkeeping --
	@staticmethod
	def children(d):
		"""Subfolders of d, sorted. Empty if d can't be read."""
		try:
			return sorted(p for p in d.iterdir() if isdir(p))
		except OSError:
			return []

	def add(self, prefix, kind, name, base=None, python=None):
		"""Adds an env to the list. The key says which folder on the disk it is, so an env found
		twice (through a link, or under two spellings of its name) shows up once."""
		key = disk_key(prefix)
		if key in self.found:
			return
		exe = python or python_in(prefix)
		if exe is None:
			return
		self.found[key] = dict(name=name, kind=kind, prefix=str(prefix), python=str(exe),
							   base=str(base) if base else None,
							   apps=[a for _, a in APPS if has_app(prefix, a)])

	def sorted(self):
		"""The envs in menu order: conda first with base on top, then venvs, pyenv and
		the system Pythons."""
		order = {'conda': 0, 'venv': 1, 'pyenv': 2, 'system': 3}
		envs = list(self.found.values())
		envs.sort(key=lambda e: (order[e['kind']], not e['name'].startswith('base'), e['name'].lower()))
		names = {}
		for e in envs:                         # same name twice: the path is added to tell them apart
			names.setdefault(e['name'], []).append(e)
		for same in names.values():
			if len(same) > 1:
				for e in same:
					e['name'] += f" [{e['prefix']}]"
		return envs


# ---- folders -----------------------------------------------------------------------

def drives():
	"""Drive letters on Windows, volumes on macOS, / and mounted disks on Linux."""
	out = []
	if OS == 'windows':
		try:
			import ctypes
			mask = ctypes.windll.kernel32.GetLogicalDrives()       # bit 0 is A:, bit 1 is B:, ...
			letters = [chr(65 + i) for i in range(26) if mask >> i & 1]
		except (AttributeError, OSError):
			letters = [c for c in 'CDEFGHIJKLMNOPQRSTUVWXYZ' if os.path.isdir(f'{c}:\\')]
		out = [f'{c}:\\' for c in letters if c not in 'AB' and os.path.isdir(f'{c}:\\')]   # A, B: floppies
	elif OS == 'darwin':
		out = [str(p) for p in Scanner.children(Path('/Volumes'))] or ['/']
	else:
		user = os.environ.get('USER', '')
		out = ['/']
		for root in (Path('/mnt'), Path('/media') / user, Path('/run/media') / user):
			out += [str(p) for p in Scanner.children(root)                  # not WSL's own mounts
			        if p.name not in ('wsl', 'wslg') and not p.name.startswith('.')]
	return out


def default_locs():
	"""Folders shown before you add any: the home folder and the drives."""
	return [str(home())] + drives()


def clean_path(text):
	"""Tidies up a typed or pasted folder: strips quotes and spaces, expands ~, $VAR and %VAR%."""
	t = text.strip().strip('"\'').strip()
	if not t:
		return ''
	if OS == 'windows' and len(t) == 2 and t[1] == ':':
		return t + '\\'                         # 'E:' alone means the current folder on E:
	if os.path.exists(t):
		return t                                # a folder really called $HOME stays as it is
	if t == '~' or t.startswith(('~/', '~\\')):
		t = str(home()) + t[1:]
	return os.path.expandvars(os.path.expanduser(t))


# ---- settings ----------------------------------------------------------------------

class Settings:
	"""Everything kept between runs: the default, added and removed folders, the undo
	history, extra search folders and the envs found by the last search."""

	def __init__(self, path=None):
		"""Reads the settings file. A missing or broken file gives empty settings."""
		self.path = Path(path) if path else config_dir() / 'settings.json'
		empty = {'default': {}, 'added': [], 'hidden': [], 'undo': [], 'envs': [], 'search': []}
		self.data = dict(empty)
		# the file may be damaged or edited by hand, so only entries of the right type are kept
		try:
			saved = json.loads(self.path.read_text(encoding='utf-8'))
		except (OSError, ValueError):
			saved = {}
		if isinstance(saved, dict):
			for k, v in saved.items():
				if k in empty and type(v) is type(empty[k]):
					self.data[k] = v
		for k in ('added', 'hidden', 'search'):
			self.data[k] = [p for p in self.data[k] if isinstance(p, str)]
		self.data['default'] = {k: v for k, v in self.data['default'].items()
								if k in ('env', 'location', 'app') and isinstance(v, str)}
		self.data['undo'] = [u for u in self.data['undo'] if isinstance(u, dict)
							 and isinstance(u.get('added'), list) and isinstance(u.get('hidden'), list)]

	def save(self):
		"""Writes the settings file."""
		try:
			self.path.parent.mkdir(parents=True, exist_ok=True)
			# writes a temp file and swaps it in, so a crash never leaves half a file
			tmp = self.path.with_suffix('.tmp')
			tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False), encoding='utf-8')
			os.replace(tmp, self.path)
		except OSError as e:
			print(f'(could not save the settings to {self.path}: {e})')

	# -- folder list --
	# default folders you delete go in 'hidden', folders you add go in 'added'
	def locs(self):
		"""The folder list: the default folders that weren't deleted, then the added
		ones."""
		hidden = set(self.data['hidden'])
		locs = [p for p in default_locs() if p not in hidden]
		locs += [p for p in self.data['added'] if p not in locs]
		return locs

	def _snapshot(self):
		"""Saves the list as it is now, for U."""
		self.data['undo'].append({'added': list(self.data['added']), 'hidden': list(self.data['hidden'])})
		self.data['undo'] = self.data['undo'][-UNDO_STEPS:]

	def add_loc(self, path):
		"""Adds a folder to the list. False if it was already there."""
		if path in self.locs():
			return False
		self._snapshot()
		if path in self.data['hidden']:
			self.data['hidden'].remove(path)
		else:
			self.data['added'].append(path)
		self.save()
		return True

	def del_loc(self, path):
		"""Deletes a folder from the list (and from the default, if it was the default
		folder)."""
		self._snapshot()
		if path in self.data['added']:
			self.data['added'].remove(path)
		else:
			self.data['hidden'].append(path)
		if self.data['default'].get('location') == path:
			self.data['default'].pop('location')
		self.save()

	def undo(self):
		"""Puts back the list from before the last change. False if there's nothing to
		undo."""
		if not self.data['undo']:
			return False
		self.data.update(self.data['undo'].pop())
		self.save()
		return True

	def reset_locs(self):
		"""Goes back to the default folders. This can be undone too."""
		self._snapshot()
		self.data['added'], self.data['hidden'] = [], []
		self.save()


# ---- keys and screen ---------------------------------------------------------------

def read_key():
	"""Waits for one key and returns it: '\\r' ENTER, '\\x08' BACKSPACE, '\\x1b' ESC, ' ' SPACE.
	Arrow and function keys come back as '' so they do nothing."""
	if not sys.stdin.isatty():                  # input from a pipe or file is read as it is
		ch = sys.stdin.read(1)
		if ch == '':
			raise EOFError
		return '\r' if ch == '\n' else ch
	if OS == 'windows':
		import msvcrt
		ch = msvcrt.getwch()
		if ch in ('\x00', '\xe0'):              # arrow and F keys send two codes, the second is skipped
			msvcrt.getwch()
			return ''
		if ch == '\x03':                        # getwch doesn't raise on Ctrl+C by itself
			raise KeyboardInterrupt
		return ch
	import select
	import termios
	import tty
	fd = sys.stdin.fileno()
	old = termios.tcgetattr(fd)
	try:
		tty.setraw(fd, termios.TCSADRAIN)       # raw mode gives the key without waiting for ENTER; keys typed ahead stay
		ch = os.read(fd, 1).decode(errors='ignore')
		if ch == '\x1b':                        # ESC alone, or the start of an arrow key sequence
			if select.select([fd], [], [], 0.05)[0]:
				os.read(fd, 16)
				return ''
	finally:
		termios.tcsetattr(fd, termios.TCSADRAIN, old)
	if ch == '\x03':
		raise KeyboardInterrupt
	if ch == '\x7f':                            # most terminals send DEL for BACKSPACE
		return '\x08'
	if ch == '\n':
		return '\r'
	return ch


def clear_screen():
	"""Clears the terminal (not when the output goes to a file)."""
	if sys.stdout.isatty():
		os.system('cls' if OS == 'windows' else 'clear')


def set_title(text):
	"""Sets the window title. On Windows this goes through the console API and not the
	title command, because cmd would treat | or & in a folder name as a new command."""
	if not sys.stdout.isatty():
		return
	if OS == 'windows':
		try:
			import ctypes
			ctypes.windll.kernel32.SetConsoleTitleW(str(text))
			return
		except (AttributeError, OSError):
			pass
	sys.stdout.write(f'\033]0;{text}\007')
	sys.stdout.flush()


def labels(n, reserved=''):
	"""Keys for n menu items: 1-9, then the letters the actions don't use."""
	keys = [k for k in ITEM_KEYS if k not in reserved.lower()]
	return keys[:n]


# ---- starting Jupyter ----------------------------------------------------------------

def launch_cmd(env, app):
	"""Command and environment variables that start jupyter lab or notebook in env.

	conda envs are activated with their install's activate script, like the Anaconda
	Prompt does, so DLL folders and conda's variables are set up properly. Other envs just
	get their Scripts or bin folder put first on the PATH, which is what activating them does.
	"""
	prefix = Path(env['prefix'])
	py = env['python']
	vars_ = dict(os.environ)
	vars_.pop('PYTHONHOME', None)               # a PYTHONHOME left from another Python would break it
	if env['kind'] == 'conda' and env.get('base'):
		base = Path(env['base'])
		if OS == 'windows':
			act = base / 'Scripts' / 'activate.bat'
			if isfile(act):
				# cmd /s /c "..." keeps every inner quote, so spaces and & in paths are fine
				return f'cmd /s /c ""{act}" "{prefix}" && "{py}" -m jupyter {app}"', vars_
		else:
			act = base / 'bin' / 'activate'
			bash = shutil.which('bash')
			if isfile(act) and bash:
				# the paths go in as $1 to $4 so bash never reads anything inside them
				return [bash, '-c', 'source "$1" "$2" && exec "$3" -m jupyter "$4"', 'jupyter-launcher',
						str(act), str(prefix), py, app], vars_
	# without an activate script, the PATH is set the way activating would set it
	if OS == 'windows' and env['kind'] == 'conda':
		dirs = [prefix, prefix / 'Library' / 'mingw-w64' / 'bin', prefix / 'Library' / 'usr' / 'bin',
				prefix / 'Library' / 'bin', prefix / 'Scripts', prefix / 'bin']
	elif OS == 'windows':
		dirs = [prefix / 'Scripts', prefix]
	else:
		dirs = [prefix / 'bin']
	dirs = [str(d) for d in dirs if isdir(d)] or [str(Path(py).parent)]
	vars_['PATH'] = os.pathsep.join(dirs + [vars_.get('PATH', '')])
	if env['kind'] == 'conda':
		vars_['CONDA_PREFIX'] = str(prefix)
	elif env['kind'] == 'venv':
		vars_['VIRTUAL_ENV'] = str(prefix)
	return [py, '-m', 'jupyter', app], vars_


def run_jupyter(env, app, folder):
	"""Runs Jupyter in the folder and waits for it to stop."""
	args, vars_ = launch_cmd(env, app)
	try:
		p = subprocess.Popen(args, cwd=folder, env=vars_)
	except OSError as e:
		print(f'Could not start Jupyter: {e}')
		return 1
	while True:
		try:
			return p.wait()
		except KeyboardInterrupt:
			continue                            # Ctrl+C is for Jupyter (it asks to shut down), not us


def install_cmds(env, app):
	"""Commands we show when an env doesn't have the app. We never run them ourselves."""
	package = 'jupyterlab' if app == 'lab' else 'notebook'
	cmds = []
	if env['kind'] == 'conda':
		cmds.append(f'conda install -p "{env["prefix"]}" -c conda-forge {package}')
	cmds.append(f'"{env["python"]}" -m pip install {package}')
	return cmds


# ---- the launcher -------------------------------------------------------------------

def valid_env(e):
	"""Checks that a saved env still has all the fields used here (people edit settings files)."""
	return (isinstance(e, dict) and all(isinstance(e.get(k), str) for k in ('name', 'kind', 'prefix', 'python'))
			and e['kind'] in ('conda', 'venv', 'pyenv', 'system') and isinstance(e.get('apps'), list))


class Back(Exception):
	"""Raised for BACKSPACE or ESC in a menu, to jump back to the first screen."""


class Launcher:
	"""All the screens. keys, lines and start can be swapped out, that's how the tests drive it."""

	def __init__(self, settings=None, keys=read_key, lines=input, start=run_jupyter, rescan=False):
		"""Loads the saved env list, or searches if it's missing or out of date."""
		self.settings = settings or Settings()
		self.key, self.line, self.start = keys, lines, start
		self.envs = self.settings.data['envs']
		# searches again if there's no saved list yet or a saved env has gone
		if rescan or not self.envs or not all(valid_env(e) and isfile(e['python']) for e in self.envs):
			self.scan()
		else:
			for e in self.envs:                 # Jupyter may have been installed or removed since last time
				e['apps'] = [a for _, a in APPS if has_app(Path(e['prefix']), a)]
		self.choice = None

	# -- data --
	def scan(self):
		"""Searches for envs and saves the list."""
		print('Looking for Python environments ...', flush=True)
		self.envs = Scanner(self.settings.data['search']).scan()
		self.settings.data['envs'] = self.envs
		self.settings.save()

	def env_of(self, python):
		"""The env with this python, or None."""
		for e in self.envs:
			if e['python'] == python:
				return e
		return None

	def default(self):
		"""What ENTER starts: the saved default, or else the first env with JupyterLab
		in the home folder."""
		d = self.settings.data['default']
		env = self.env_of(d.get('env', ''))
		if env is None:
			with_lab = [e for e in self.envs if 'lab' in e['apps']]
			with_any = [e for e in self.envs if e['apps']]
			env = (with_lab or with_any or self.envs or [None])[0]
		loc = d.get('location')
		if not loc or not os.path.isdir(loc):
			loc = str(home())
		app = d.get('app') if d.get('app') in [a for _, a in APPS] else 'lab'
		return env, loc, app

	# -- helpers --
	def app_name(self, app):
		"""JupyterLab or Jupyter Notebook, for 'lab' or 'notebook'."""
		return dict((a, n) for n, a in APPS)[app]

	def pause(self, text):
		"""Shows a short message for a second."""
		print(text)
		time.sleep(1)

	def menu(self, title, items, actions=(), cancel=False):
		"""Shows a menu and waits for a valid key.

		Returns ('item', index) or ('action', key). BACKSPACE or ESC raise Back, or with
		cancel=True return ('cancel', None).

		actions is a list of (letter, text). Items get 1-9 and then whatever letters the
		actions don't use, so an item's key can never trigger an action. Long lists go on
		pages, turned with > and < (or . and , so you don't need Shift).
		"""
		reserved = ''.join(k for k, _ in actions).lower()
		keys = labels(len(ITEM_KEYS), reserved)
		pages = max(1, -(-len(items) // len(keys)))     # rounded up
		page = 0
		while True:
			first = page * len(keys)
			shown = items[first:first + len(keys)]
			print(f'\n{title}' + (f'  (page {page + 1} of {pages})' if pages > 1 else ''))
			for k, text in zip(keys, shown):
				print(f' {BOLD}{k}.{RESET} {text}')
			if pages > 1:
				print(f' {BOLD}>{RESET}  next page    {BOLD}<{RESET}  previous page')
			for k, text in actions:
				print(f' {BOLD}{k.upper()}{RESET}  {text}')
			print(f' {BOLD}BACKSPACE{RESET}  ' + ('cancel' if cancel else 'back to the default'))
			k = self.key().lower()
			if k in ('\x08', '\x1b'):
				if cancel:
					return 'cancel', None
				raise Back
			if pages > 1 and k in ('>', '.', '<', ','):
				page = (page + (1 if k in ('>', '.') else -1)) % pages
				clear_screen()
				continue
			if k and k in keys[:len(shown)]:
				i = first + keys.index(k)
				print(f'\nSelected: {items[i]}')
				return 'item', i
			if k and k in reserved:
				return 'action', k
			self.pause('\nPress a valid key.')

	# -- screens --
	def run(self):
		"""Shows the first screen again and again until Q."""
		set_title('Jupyter Launcher')
		try:
			while True:
				if self.prompt() == 'quit':
					return
		except (KeyboardInterrupt, EOFError):
			print()

	def prompt(self):
		"""The first screen: ENTER starts the default, SPACE opens the menus, Q quits."""
		env, loc, app = self.default()
		clear_screen()
		if env is None:
			print('No Python environment was found. Install Python or Anaconda, or press S in the '
				  'environment menu to search another folder.')
		else:
			print(f'{BOLD}Terminal is launching {self.app_name(app)}...{RESET}\n'
				  f'[{env["name"]} | {loc}]\n\n'
				  f'Press {BOLD}ENTER{RESET} to continue \n'
				  f'Press {BOLD}SPACE{RESET} for more options...\n'
				  f'Press {BOLD}Q{RESET} to quit')
		k = self.key().lower()
		if k == '\r' and env is not None:
			return self.go(env, loc, app)
		if k == ' ' or (k == '\r' and env is None):     # no env at all: ENTER opens the menus (S is there)
			try:
				self.pick()
				return self.reprompt()
			except Back:
				return
		if k in ('q', '\x1b'):
			return 'quit'
		self.pause('\nPress a valid key.')

	def pick(self):
		"""The three menus: environment, folder and app."""
		clear_screen()
		env = self.pick_env()
		loc = self.pick_loc()
		app = self.pick_app(env)
		self.choice = (env, loc, app)

	def pick_env(self):
		"""Environment menu, with R (search again) and S (search another folder)."""
		while True:
			items = []
			for e in self.envs:
				have = ', '.join(self.app_name(a) for a in e['apps']) or 'no Jupyter'
				items.append(f'{e["name"]}  [{have}]')
			kind, v = self.menu('Select the environment:', items,
								[('r', 'search again for environments'),
								 ('s', 'search another folder for environments')])
			if kind == 'item':
				return self.envs[v]
			if v == 'r':
				self.scan()
			else:
				folder = clean_path(self.line('\nFolder to search (ENTER to cancel): '))
				if folder and os.path.isdir(folder):
					if folder not in self.settings.data['search']:
						self.settings.data['search'].append(folder)
					self.scan()
				elif folder:
					self.pause(f'{folder} is not a folder.')
			clear_screen()

	def pick_loc(self):
		"""Folder menu, with C (custom), D (delete), U (undo) and X (default list)."""
		while True:
			locs = self.settings.locs()
			kind, v = self.menu('Select the location:', locs,
								[('c', 'custom location'), ('d', 'delete a location from the list'),
								 ('u', 'undo the last change to the list'),
								 ('x', 'go back to the default list')])
			if kind == 'item':
				return locs[v]
			if v == 'c':
				loc = self.custom()
				if loc:
					return loc
			elif v == 'd':
				self.delete_loc(locs)
			elif v == 'u':
				self.pause('Last change undone.' if self.settings.undo() else 'Nothing to undo.')
			elif v == 'x':
				self.settings.reset_locs()
				self.pause('The list is back to the default folders (U undoes this).')

	def custom(self):
		"""Asks for a folder (C), and whether to add it to the list."""
		while True:
			loc = clean_path(self.line('\nEnter the location (ENTER to go back): '))
			if not loc:
				return None
			if os.path.isdir(loc):
				break
			print(f'{loc} is not a folder that exists. Try again.' if not os.path.exists(loc)
				  else f'{loc} is a file, not a folder. Try again.')
		loc = os.path.abspath(loc)
		print(f'\nSelected: {loc}')
		if loc not in self.settings.locs():
			print(f'Add this location to the list? ({BOLD}Y{RESET}/{BOLD}N{RESET})')
			while True:
				k = self.key().lower()
				if k == 'y':
					self.settings.add_loc(loc)
					print('Added.')
					break
				if k in ('n', '\r', '\x1b'):    # N, ENTER and ESC all mean don't add it
					break
		return loc

	def delete_loc(self, locs):
		"""Asks which folder to delete from the list."""
		kind, v = self.menu('Select the location to delete:', locs, cancel=True)
		if kind == 'item':
			self.settings.del_loc(locs[v])
			self.pause(f'Deleted {locs[v]} (U undoes this).')

	def pick_app(self, env):
		"""App menu: JupyterLab or Jupyter Notebook."""
		items = []
		for name, a in APPS:
			items.append(name + ('' if a in env['apps'] else '  (not installed)'))
		kind, v = self.menu('Select the application:', items)
		return APPS[v][1]

	def reprompt(self):
		"""The last screen: ENTER starts, SPACE picks again, BACKSPACE goes back, D saves
		the default."""
		while True:
			env, loc, app = self.choice
			clear_screen()
			# same wording as my old launcher
			print(f'{BOLD}Terminal is launching {self.app_name(app)}...{RESET}\n'
				  f'[{env["name"]} | {loc}]\n\n'
				  f'Press {BOLD}ENTER{RESET} to continue \n'
				  f'Press {BOLD}SPACE{RESET} to reselect \n'
				  f'Press {BOLD}BACKSPACE{RESET} to restart(default)...\n'
				  f'Press {BOLD}D{RESET} to make this the default')
			k = self.key().lower()
			if k == '\r':
				return self.go(env, loc, app)
			if k == ' ':
				try:
					self.pick()
				except Back:
					return
			elif k in ('\x08', '\x1b'):
				return
			elif k == 'd':
				self.settings.data['default'] = {'env': env['python'], 'location': loc, 'app': app}
				self.settings.save()
				self.pause('Saved as the default.')
			else:
				self.pause('\nPress a valid key.')

	def go(self, env, loc, app):
		"""Starts Jupyter. If the env doesn't have the app, shows the install commands instead
		(it never installs anything itself). When Jupyter stops, ENTER goes back to the
		launcher and any other key closes it."""
		if app not in env['apps']:
			print(f'\n{self.app_name(app)} is not installed in {env["name"]}.\n'
				  f'To install it, run one of these in a terminal, then start the launcher again:\n')
			for c in install_cmds(env, app):
				print(f'    {c}')
			print('\nPress any key to go back.')
			self.key()
			return
		text = f'{self.app_name(app)} [{env["name"]} | {loc}]'
		clear_screen()
		print(text)
		set_title(text)
		self.start(env, app, loc)
		print(f'\nJupyter has stopped. Press {BOLD}ENTER{RESET} to go back to the launcher, '
			  f'any other key to close.')
		set_title('Jupyter Launcher')
		return None if self.key() == '\r' else 'quit'


def main(argv=None):
	"""Runs the launcher. --rescan searches for envs again, -h shows the help."""
	argv = sys.argv[1:] if argv is None else argv
	if argv and argv[0] in ('-h', '--help'):
		print(__doc__)
		return
	if OS == 'windows':
		os.system('')                           # odd, but this turns on bold text in the Windows console
	Launcher(rescan='--rescan' in argv).run()


if __name__ == '__main__':
	main()
