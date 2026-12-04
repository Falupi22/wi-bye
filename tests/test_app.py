import ctypes
import sys

import pytest

from wibye.__main__ import APP_ID, asset, set_windows_app_id


@pytest.mark.skipif(sys.platform != "win32", reason="Windows taskbar only")
def test_taskbar_uses_wibyes_own_app_id_so_it_shows_wibyes_icon():
    set_windows_app_id()
    value = ctypes.c_wchar_p()
    assert ctypes.windll.shell32.GetCurrentProcessExplicitAppUserModelID(ctypes.byref(value)) == 0
    assert value.value == APP_ID
    ctypes.windll.ole32.CoTaskMemFree(value)


def test_icon_file_is_packaged_with_the_app():
    assert asset("app_icon.ico").is_file()
