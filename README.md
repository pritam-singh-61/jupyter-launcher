A desktop launcher for Jupyter. Double-click it, press ENTER, and JupyterLab opens in your usual environment and folder. Press SPACE instead to pick any Python environment on the computer, any folder or drive, and Jupyter Notebook or JupyterLab, one key press each.

![tests](https://github.com/pritam-singh-61/jupyter-launcher/actions/workflows/tests.yml/badge.svg)

It works on Windows, macOS and Linux, needs only the Python standard library, and finds the environments by itself: conda (Anaconda, Miniconda, Miniforge, Mamba), venv and virtualenv folders, pipenv, poetry, virtualenvwrapper and pyenv environments, and the Python installations on the PATH.

## Setup

```
git clone https://github.com/pritam-singh-61/jupyter-launcher
cd jupyter-launcher
python install.py
```

That puts a "Jupyter Launcher" shortcut with the Jupyter icon on the desktop. Use any Python 3.9 or later to run `install.py`; the launcher will run with that Python, and Jupyter can be in any environment. On Windows with Anaconda, run it from the Anaconda Prompt, or as `C:\Users\you\anaconda3\python.exe install.py`. A `python` typed in a plain Command Prompt may be the Microsoft Store Python, which keeps the launcher's settings in its own folder (see Details).

`python install.py --icon path/to/icon.ico` uses your own icon (Windows needs a `.ico` file; macOS and Linux also take `.png` and `.svg`). Without `--icon`, the icon is taken from a Jupyter installation on the computer. `python install.py --uninstall` removes the shortcut, and `--dry-run` shows what would be done without doing it.

### What install.py does, if you prefer to do it by hand

On Windows:

1. Make a file `Jupyter Launcher.bat` in the repository folder with these lines, using the path of your Python and of this folder:
   ```
   @echo off
   "C:\Users\you\anaconda3\python.exe" "C:\path\to\jupyter-launcher\jupyter_launcher.py" %*
   if errorlevel 1 pause
   ```
2. Right-click the desktop, New, Shortcut, and choose the `.bat` file. Name it Jupyter Launcher.
3. Right-click the shortcut, Properties, Change Icon, and choose a Jupyter `.ico` file (for example `anaconda3\Lib\site-packages\jupyter_server\static\favicon.ico`).

On macOS: make `~/Desktop/Jupyter Launcher.command` containing the two lines below, run `chmod +x` on it, and to change its icon, copy an image, select the file, press Cmd+I and paste onto the small icon.
```
#!/bin/bash
exec "/path/to/python3" "/path/to/jupyter-launcher/jupyter_launcher.py" "$@"
```

On Linux: make `~/.local/share/applications/jupyter-launcher.desktop` (and a copy on the desktop) with the lines below, then `chmod +x` both. On GNOME, right-click the desktop copy and choose Allow Launching.
```
[Desktop Entry]
Type=Application
Name=Jupyter Launcher
Exec="/usr/bin/python3" "/path/to/jupyter-launcher/jupyter_launcher.py"
Icon=/path/to/jupyter-icon.svg
Terminal=true
Categories=Development;Science;
```

Or start it from a terminal: `python jupyter_launcher.py`.

## Using it

The pictures below are the launcher's own output on a made-up Windows computer with 40 environments, four drives and five added folders.

The first screen shows what ENTER starts:

<img src="docs/first-screen.png" width="560" alt="First screen: Terminal is launching JupyterLab, Data_Science (conda) in E:\Data_Science">

SPACE goes through three menus, with one key press each:

| menu | keys |
|---|---|
| Select the environment | the number of an environment (each shows whether it has JupyterLab and Notebook); R searches again; S adds a folder to search, for environments kept outside your home folder |
| Select the location | the number of your home folder, a drive or a folder you added; C types or pastes another folder, then asks whether to add it to the list; D deletes a folder from the list; U undoes the last change to the list; X goes back to the default list |
| Select the application | 1 JupyterLab, 2 Jupyter Notebook |

Items get the keys 1 to 9 and then the letters that are not used for an action in that menu, so pressing an item's key never does an action (R and S are skipped in the environment menu below). Long lists are split into pages: `>` shows the next page and `<` the previous one (`.` and `,` work too, without Shift), so 50 or 500 environments or folders are all reachable.

<img src="docs/environments.png" width="100%" alt="The environment menu with 40 environments on two pages">

The location menu, and C with a folder typed in:

<img src="docs/locations.png" width="100%" alt="The location menu, and a custom folder with the question whether to add it to the list">

The last screen asks again: ENTER starts Jupyter, SPACE chooses again, BACKSPACE goes back to the first screen, and D makes this choice the default that ENTER starts from then on. BACKSPACE or ESC in the environment, location and application menus also goes back to the first screen; in the list of folders to delete (after D) it cancels the deletion.

If the environment does not have the application, the launcher installs nothing: it shows the commands that would install it (`conda install ...` for conda environments, `python -m pip install ...` for any environment) and goes back when you press a key. The next start of the launcher notices the new installation.

<img src="docs/missing-jupyter.png" width="560" alt="JupyterLab is not installed in r-bridge (conda), with the conda and pip commands that would install it">

When Jupyter stops (Ctrl+C in the window and y, or Shut Down in Jupyter's File menu), ENTER goes back to the launcher and any other key closes it.

On the first start the default is the first environment that has JupyterLab and your home folder. Choose your usual environment and folder once, press D, and ENTER starts them from then on.

## Details

The location list starts with your home folder and the drives: every drive letter from C: on Windows, the volumes in `/Volumes` on macOS, and `/` plus the drives mounted in `/mnt`, `/media/<user>` and `/run/media/<user>` on Linux. Folders you add with C come after them.

Environments are found in the places conda, pipenv, poetry, virtualenvwrapper and pyenv keep them, in `~/.conda/environments.txt` and in the `envs_dirs` of `~/.condarc`, and by looking up to three folder levels below your home folder (`~/Projects/thesis/.venv` is found), the folder the launcher starts in, and any folders added with S. The list is saved, so later starts are instant. It is made again when an environment has gone, or when you press R; press R after making a new environment.

conda environments start through conda's activate script, as in the Anaconda Prompt, so packages that need activation (GDAL and others) work. venv environments get their folder first on the PATH, as their activate script does.

The settings (the default, the added and deleted folders, the undo history and the list of environments) are in `%APPDATA%\jupyter-launcher\settings.json` on Windows, `~/Library/Application Support/jupyter-launcher/settings.json` on macOS and `~/.config/jupyter-launcher/settings.json` on Linux. Delete the file to start afresh. When the launcher runs with the Microsoft Store Python, Windows keeps the file under that Python's own folder, for example `%LOCALAPPDATA%\Packages\PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0\LocalCache\Roaming\jupyter-launcher` for Python 3.13.

## Tests

The tests need pytest, which Anaconda already has. With another Python, install it first:

```
python -m pip install pytest
python -m pytest
```

There are 82 tests: finding every kind of environment in Windows, macOS and Linux folder layouts, how deep the search goes, every key of every screen, adding, deleting, undoing and resetting folders, the default, a missing application, starting Jupyter through a real venv and through a conda-style activate script, a whole session in a real terminal (raw key presses, arrow keys, BACKSPACE and Ctrl+C as the terminal sends them), and the shortcuts on all three systems. The stress tests choose every position in lists of up to 120 environments and 81 folders, press 32,000 random keys (letters, digits, punctuation, ENTER, SPACE, BACKSPACE, ESC, arrow and other special keys) and check that only real environments, folders and apps are ever started, read damaged settings files, use names with spaces, &, quotes, accents and Chinese characters (and | on macOS and Linux, where folder names may contain it), and search a tree of 3,600 folders with 300 venvs. On Windows, the five tests that need a Unix terminal, shell scripts or Unix folder permissions are skipped, and so is the test that makes a file link when Windows does not allow links. GitHub Actions runs the tests on Windows, macOS and Linux with Python 3.9 and 3.12 on every push.

MIT licence. Pritam Singh.
