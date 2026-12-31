"""PyInstaller runtime hook for Linux builds.

sounddevice looks for PortAudio with ctypes.util.find_library(), which cannot see the copy that is
shipped inside the bundle (the spec puts it there). Point it at that copy when it exists.
"""

import ctypes.util
import os
import sys

_bundled = os.path.join(sys._MEIPASS, "libportaudio.so.2")
_find_library = ctypes.util.find_library


def _find_with_bundled(name, *args, **kwargs):
    if name == "portaudio" and os.path.exists(_bundled):
        return _bundled
    return _find_library(name, *args, **kwargs)


ctypes.util.find_library = _find_with_bundled
