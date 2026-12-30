# SplitSermon

Record an entire church service and split it into separate tracks for the sermonette, announcements, sermon and so on.

- Design spec: [`design.md`](design.md)
- Implementation plan: [`docs/plan.md`](docs/plan.md)

## Build and run on macOS

SplitSermon is a desktop app (PySide6/Qt) that runs from source. There is no separate build step: installing the project into a virtual environment is the build. ffmpeg is bundled through `imageio-ffmpeg`, so you don't need to install it.

1. Install [Homebrew](https://brew.sh) if you don't have it, then install `uv`, which manages Python and the virtual environment:

   ```
   brew install uv
   ```

2. Clone the repository and go into it:

   ```
   git clone <repository-url> splitsermon
   cd splitsermon
   ```

3. Create the environment and install the project with its dev dependencies. `uv` downloads Python 3.11 to 3.13 if you don't have a suitable version:

   ```
   uv sync --extra dev
   ```

4. Run the app:

   ```
   uv run splitsermon
   ```

   `python -m splitsermon` also works from inside the environment (`source .venv/bin/activate`).

5. Run the tests (optional):

   ```
   QT_QPA_PLATFORM=offscreen uv run pytest
   ```

   `QT_QPA_PLATFORM=offscreen` runs the Qt tests without opening windows.

### Microphone access

The first time you record, macOS asks whether the app that launched SplitSermon (Terminal, iTerm, VS Code and so on) may use the microphone. Choose **Allow**. If you chose **Don't Allow**, or recording captures only silence, enable the app under **System Settings > Privacy & Security > Microphone** and restart it.

### Where files go

- Recordings are saved in a project folder. The default is `~/Documents/SplitSermon`. You can change the folder in the app, and SplitSermon reopens the last one you used.
- Recordings in progress are written to the project's temp folder, so the app can offer to recover them after a crash.

## License

GPL-3.0-or-later. See [`LICENSE`](LICENSE).
