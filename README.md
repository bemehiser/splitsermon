<p align="center">
  <img src="icon/splitservice.png" alt="SplitService" width="128">
</p>

# SplitService

Record an entire church service and split it into separate tracks for the sermonette, announcements, sermon and so on.

## Documentation

- **Using & running the app:** [`User Guide`](docs/user-guide.md)
- **Developing & building:** [`Developer Guide`](docs/developer-guide.md)
- **All docs:** [`docs/`](docs/README.md)

## Build and run on macOS

SplitService is a desktop app (PySide6/Qt) that runs from source. There is no separate build step: installing the project into a virtual environment is the build. ffmpeg is bundled through `imageio-ffmpeg`, so you don't need to install it.

1. Install [Homebrew](https://brew.sh) if you don't have it, then install `uv`, which manages Python and the virtual environment:

   ```
   brew install uv
   ```

2. Clone the repository and go into it:

   ```
   git clone <repository-url> splitservice
   cd splitservice
   ```

3. Create the environment and install the project with its dev dependencies. `uv` downloads Python 3.11 to 3.13 if you don't have a suitable version:

   ```
   uv sync --extra dev
   ```

4. Run the app:

   ```
   uv run splitservice
   ```

   `python -m splitservice` also works from inside the environment (`source .venv/bin/activate`).

5. Run the tests (optional):

   ```
   QT_QPA_PLATFORM=offscreen uv run pytest
   ```

   `QT_QPA_PLATFORM=offscreen` runs the Qt tests without opening windows.

### Microphone access

The first time you record, macOS asks whether the app that launched SplitService (Terminal, iTerm, VS Code and so on) may use the microphone. Choose **Allow**. If you chose **Don't Allow**, or recording captures only silence, enable the app under **System Settings > Privacy & Security > Microphone** and restart it.

### The icon

The icon is drawn in code (`src/splitservice/icon.py`) and is also the splash screen. After changing it, regenerate the files used by the launchers and installers (`.ico`, `.icns`, Linux PNGs) and commit them:

```
QT_QPA_PLATFORM=offscreen uv run python tools/make_icons.py
```

## Build installers

Each script bundles the app with PyInstaller (ffmpeg included) and then makes the installer for its platform. The results go in `dist/`. Build on the platform you are targeting; PyInstaller can't cross-compile. All three need `uv`.

| Platform | Command | Result | Also needs |
| --- | --- | --- | --- |
| macOS | `platforms/macos/build.sh` | `SplitService-<version>-macos-<arch>.dmg` | nothing (uses the built-in `hdiutil`) |
| Linux | `platforms/linux/build.sh` | `.deb`, `.rpm` and an AppImage | `libportaudio2` (or `portaudio`) to bundle, [`fpm`](https://fpm.readthedocs.io) for `.deb`/`.rpm`, [`appimagetool`](https://github.com/AppImage/appimagetool) for the AppImage. A package whose tool is missing is skipped. |
| Windows | `platforms\windows\build.ps1` (PowerShell) | `SplitService-<version>-windows-setup.exe` | [Inno Setup 6](https://jrsoftware.org/isinfo.php), with `iscc` on the PATH |

The macOS build has been run and checked. The Linux and Windows scripts are written but haven't been run yet.

The installers are not signed or notarized, so the operating system warns the first time you open the app:

- **macOS:** right-click the app and choose **Open**. The app asks for microphone access the first time you record.
- **Windows:** in the SmartScreen warning, choose **More info > Run anyway**.

Your projects live in your home folder, not the install folder, so installing a newer version over an older one keeps them. SplitService doesn't update itself.

### Where files go

- Recordings are saved in a project folder. The default is `~/SplitService`. You can change the folder in the app, and SplitService reopens the last one you used.
- Recordings in progress are written to the project's temp folder, so the app can offer to recover them after a crash.

## License

GPL-3.0-or-later. See [`LICENSE`](LICENSE).
