"""Puts a Jupyter Launcher shortcut with the Jupyter icon on the desktop.

	python install.py                       shortcut on the desktop (and in the app menu on Linux)
	python install.py --icon my_icon.ico    use your own icon
	python install.py --uninstall           remove what install.py made
	python install.py --dry-run             only show what would be done

Windows: "Jupyter Launcher.bat" next to jupyter_launcher.py, and a desktop shortcut to it.
macOS:   "Jupyter Launcher.command" on the desktop (opens in Terminal).
Linux:   jupyter-launcher.desktop in ~/.local/share/applications and on the desktop.

The launcher will run with whatever Python runs install.py (3.9 or later, nothing else
needed). Jupyter itself can be in any environment. The icon is taken from a Jupyter
install on this computer unless you give one with --icon.
"""

import argparse
import os
import platform
import shutil
import stat
import subprocess
import sys
from pathlib import Path

OS = platform.system().lower()
HERE = Path(__file__).resolve().parent
LAUNCHER = HERE / 'jupyter_launcher.py'
NAME = 'Jupyter Launcher'
ICON_FILES = ['share/icons/hicolor/scalable/apps/jupyterlab.svg',
			  'share/icons/hicolor/scalable/apps/notebook.svg',
			  'share/jupyter/lab/static/favicon.ico']
ICON_PACKAGE_FILES = ['jupyter_server/static/favicon.ico', 'notebook/static/favicon.ico',
					  'jupyter_server/static/favicons/favicon.ico']


def home():
	"""Home folder. The tests point JUPYTER_LAUNCHER_HOME to a fake one."""
	return Path(os.environ.get('JUPYTER_LAUNCHER_HOME') or Path.home())


def desktop():
	"""Finds the desktop folder. It isn't always ~/Desktop (OneDrive moves it, for one)."""
	if OS == 'windows':
		# asks Windows where it is
		try:
			r = subprocess.run(['powershell', '-NoProfile', '-Command',
								"[Environment]::GetFolderPath('Desktop')"],
							   capture_output=True, text=True, timeout=20)
			if r.stdout.strip():
				return Path(r.stdout.strip())
		except (OSError, subprocess.SubprocessError):
			pass
		for p in (home() / 'OneDrive' / 'Desktop', home() / 'Desktop'):
			if p.is_dir():
				return p
		return home() / 'Desktop'
	# xdg-user-dir knows the desktop's name in other languages too (Schreibtisch, Bureau...),
	# but the tests use a fake home, so it isn't used then
	if OS == 'linux' and shutil.which('xdg-user-dir') and 'JUPYTER_LAUNCHER_HOME' not in os.environ:
		try:
			r = subprocess.run(['xdg-user-dir', 'DESKTOP'], capture_output=True, text=True, timeout=5)
			if r.stdout.strip():
				return Path(r.stdout.strip())
		except (OSError, subprocess.SubprocessError):
			pass
	return home() / 'Desktop'


def find_icon():
	"""Looks for a Jupyter icon in the environments on this computer (Windows needs an .ico)."""
	sys.path.insert(0, str(HERE))
	from jupyter_launcher import Scanner
	want_ico = OS == 'windows'
	found = []
	for env in Scanner().scan():
		prefix = Path(env['prefix'])
		cands = [prefix / f for f in ICON_FILES]
		for sp in list(prefix.glob('Lib/site-packages')) + list(prefix.glob('lib/python3*/site-packages')):
			cands += [sp / f for f in ICON_PACKAGE_FILES]
		found += [c for c in cands if c.is_file()]
	if want_ico:
		found = [f for f in found if f.suffix == '.ico']
	found.sort(key=lambda f: (f.suffix != '.svg', 'lab' not in str(f)))    # svg first, JupyterLab's icon first
	return found[0] if found else None


def run(cmd, dry):
	"""Prints a command and runs it (with --dry-run it only prints it)."""
	print('  run:', cmd if isinstance(cmd, str) else ' '.join(str(c) for c in cmd))
	if not dry:
		subprocess.run(cmd, check=False)


def write(path, text, dry, executable=False):
	"""Writes a file (with --dry-run it only prints the name)."""
	print(f'  write: {path}')
	if dry:
		return
	path.parent.mkdir(parents=True, exist_ok=True)
	with open(path, 'w', newline='\r\n' if path.suffix == '.bat' else '\n') as f:     # .bat wants CRLF
		f.write(text)
	if executable:
		path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def targets():
	"""Every file install.py makes here. --uninstall removes exactly these."""
	if OS == 'windows':
		return [HERE / f'{NAME}.bat', desktop() / f'{NAME}.lnk']
	if OS == 'darwin':
		return [desktop() / f'{NAME}.command']
	return [home() / '.local' / 'share' / 'applications' / 'jupyter-launcher.desktop',
			desktop() / 'jupyter-launcher.desktop']


def install_windows(python, icon, dry):
	"""Makes "Jupyter Launcher.bat" and a desktop shortcut to it."""
	bat, lnk = targets()
	# the pause keeps the window open if the launcher crashes, so the error can be read
	write(bat, '@echo off\n'
			   f'"{python}" "{LAUNCHER}" %*\n'
			   'if errorlevel 1 pause\n', dry)
	# PowerShell makes the .lnk. Single quotes in paths are doubled for PowerShell, and
	# ',0' means the first icon in the file
	ps = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}'); "
		  "$s.TargetPath = '{bat}'; $s.WorkingDirectory = '{here}'; "
		  "$s.Description = 'Start Jupyter Notebook or JupyterLab'; "
		  "{icon}$s.Save()").format(lnk=str(lnk).replace("'", "''"), bat=str(bat).replace("'", "''"),
									 here=str(HERE).replace("'", "''"),
									 icon=f"$s.IconLocation = '{str(icon).replace(chr(39), chr(39) * 2)},0'; " if icon else '')
	run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ps], dry)


def install_macos(python, icon, dry):
	"""Makes "Jupyter Launcher.command" on the desktop."""
	(cmd,) = targets()
	# a .command file opens in Terminal when double-clicked
	write(cmd, '#!/bin/bash\n'
			   f'exec "{python}" "{LAUNCHER}" "$@"\n', dry, executable=True)
	if icon:
		# setting a file's icon needs AppKit, so it's done in JavaScript for Automation
		js = ('ObjC.import("AppKit"); var img = $.NSImage.alloc.initWithContentsOfFile("{icon}"); '
			  '$.NSWorkspace.sharedWorkspace.setIconForFileOptions(img, "{cmd}", 0);').format(icon=icon, cmd=cmd)
		run(['osascript', '-l', 'JavaScript', '-e', js], dry)


def install_linux(python, icon, dry):
	"""Makes a .desktop file in the app menu and on the desktop."""
	menu, desk = targets()
	text = ('[Desktop Entry]\n'
			'Type=Application\n'
			f'Name={NAME}\n'
			'Comment=Start Jupyter Notebook or JupyterLab in any environment and folder\n'
			f'Exec="{python}" "{LAUNCHER}"\n'
			f'Path={HERE}\n'
			+ (f'Icon={icon}\n' if icon else 'Icon=utilities-terminal\n') +
			'Terminal=true\n'
			'Categories=Development;Science;\n')
	write(menu, text, dry, executable=True)
	if desk.parent.is_dir() or dry:
		write(desk, text, dry, executable=True)
		if shutil.which('gio'):                 # otherwise GNOME asks whether to trust it
			run(['gio', 'set', str(desk), 'metadata::trusted', 'true'], dry)


def uninstall(dry):
	"""Removes the files install.py made."""
	for p in targets():
		if p.exists():
			print(f'  remove: {p}')
			if not dry:
				p.unlink()


def main(argv=None):
	"""Reads the options, then installs or uninstalls."""
	a = argparse.ArgumentParser(description='Put a Jupyter Launcher shortcut on the desktop.')
	a.add_argument('--icon', help='icon file (.ico on Windows; .png, .svg or .ico elsewhere)')
	a.add_argument('--python', default=sys.executable, help='Python that runs the launcher')
	a.add_argument('--uninstall', action='store_true', help='remove the shortcut')
	a.add_argument('--dry-run', action='store_true', help='only show what would be done')
	args = a.parse_args(argv)
	if sys.version_info < (3, 9):
		sys.exit('The launcher needs Python 3.9 or later.')
	if args.uninstall:
		print('Removing the Jupyter Launcher shortcut:')
		uninstall(args.dry_run)
		return
	icon = Path(args.icon).resolve() if args.icon else find_icon()
	if args.icon and not icon.is_file():
		sys.exit(f'{icon} not found.')
	print(f'Installing {NAME} ({OS}), run by {args.python}')
	print(f'  icon: {icon if icon else "none found (pass --icon to choose one)"}')
	{'windows': install_windows, 'darwin': install_macos}.get(OS, install_linux)(args.python, icon, args.dry_run)
	print(f'Done. Double-click "{NAME}" on the desktop to start it.')


if __name__ == '__main__':
	main()
