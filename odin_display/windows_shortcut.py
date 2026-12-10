"""Create a normal Windows Shell link via IShellLinkW and IPersistFile.

No PowerShell, policy changes, elevation, or third-party dependencies.
"""
import ctypes
import sys
from uuid import UUID


class _GUID(ctypes.Structure):
    _fields_ = [("data1", ctypes.c_uint32), ("data2", ctypes.c_uint16),
                ("data3", ctypes.c_uint16), ("data4", ctypes.c_ubyte * 8)]


def _guid(value):
    return _GUID.from_buffer_copy(UUID(value).bytes_le)


def _check(hr, operation):
    if hr < 0:
        raise OSError(f"{operation}: HRESULT 0x{hr & 0xffffffff:08X}")


def _method(interface, slot, result, *args):
    table = ctypes.cast(interface, ctypes.POINTER(
        ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *args)(table[slot])


def _release(interface):
    if interface.value:
        _method(interface, 2, ctypes.c_uint32)(interface)


def _set(interface, slot, operation, value):
    _check(_method(interface, slot, ctypes.c_int32, ctypes.c_wchar_p)(
        interface, str(value)), operation)


def create_shortcut(path, *, target, arguments, working_directory, icon, description):
    """Save a .lnk using the standard Windows COM API, respecting OS permissions."""
    if sys.platform != "win32":
        raise OSError("Atalhos .lnk disponíveis somente no Windows.")
    ole = ctypes.WinDLL("ole32")
    init = ole.CoInitializeEx
    init.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    init.restype = ctypes.c_int32
    uninit = ole.CoUninitialize
    uninit.argtypes = []
    uninit.restype = None
    hr = init(None, 2)
    if hr != -2147417850:  # RPC_E_CHANGED_MODE: existing COM apartment.
        _check(hr, "CoInitializeEx")

    link, persist = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        create = ole.CoCreateInstance
        create.argtypes = [ctypes.POINTER(_GUID), ctypes.c_void_p, ctypes.c_uint32,
                           ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
        create.restype = ctypes.c_int32
        clsid = _guid("00021401-0000-0000-C000-000000000046")
        iid_link = _guid("000214F9-0000-0000-C000-000000000046")
        _check(create(ctypes.byref(clsid), None, 1, ctypes.byref(iid_link),
                      ctypes.byref(link)), "CoCreateInstance(ShellLink)")
        if not link.value:
            raise OSError("IShellLinkW indisponível.")

        # Slots from the IShellLinkW interface, following IUnknown.
        _set(link, 20, "SetPath", target)
        _set(link, 11, "SetArguments", arguments)
        _set(link, 9, "SetWorkingDirectory", working_directory)
        _set(link, 7, "SetDescription", description)
        _check(_method(link, 17, ctypes.c_int32, ctypes.c_wchar_p, ctypes.c_int)(
            link, str(icon), 0), "SetIconLocation")

        iid_persist = _guid("0000010b-0000-0000-C000-000000000046")
        query = _method(link, 0, ctypes.c_int32, ctypes.POINTER(_GUID),
                        ctypes.POINTER(ctypes.c_void_p))
        _check(query(link, ctypes.byref(iid_persist), ctypes.byref(persist)),
               "QueryInterface(IPersistFile)")
        if not persist.value:
            raise OSError("IPersistFile indisponível.")
        # IPersistFile::Save follows IUnknown, IPersist, IsDirty and Load.
        _check(_method(persist, 6, ctypes.c_int32, ctypes.c_wchar_p, ctypes.c_int)(
            persist, str(path), 1), "IPersistFile.Save")
    finally:
        try:
            _release(persist)
            _release(link)
        finally:
            if hr >= 0:
                uninit()
