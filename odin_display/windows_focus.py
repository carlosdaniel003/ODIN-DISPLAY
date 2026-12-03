"""Windows KS focus control for the exact already-selected camera.

Uses only filter property IOCTLs, no pin creation or second video stream.
A rejected control handle or unreported range is not treated as support.
"""
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import math
import struct
import sys
from uuid import UUID

PROPERTY_SET = UUID("c6e13370-30ac-11d0-a18c-00a0c9118956").bytes_le
FOCUS_ID = 6
GET, SET, BASIC_SUPPORT = 1, 2, 0x200
AUTO, MANUAL = 1, 2
IOCTL_KS_PROPERTY = (0x2f << 16) | 3
CONTROL = struct.Struct("<16sIIiII4x")


@dataclass(frozen=True)
class FocusRange:
    minimum: int
    maximum: int
    step: int

    def raw(self, normalized):
        if not math.isfinite(normalized) or not 0 <= normalized <= 1:
            raise ValueError("Invalid normalized focus")
        steps = (self.maximum-self.minimum)//self.step
        return self.minimum + min(steps, round(normalized*steps))*self.step

    def normalized(self, value):
        span = (self.maximum-self.minimum)//self.step*self.step
        return max(0., min(1., (value-self.minimum)/span)) if span else 0.


def parse_range(data):
    # KSPROPERTY_DESCRIPTION (40 bytes), then members headers (16 bytes).
    if len(data) < 40:
        return None
    access, size = struct.unpack_from("<II",data)
    count = struct.unpack_from("<I",data,32)[0]
    if size < 40 or size > len(data) or count > 64 or not access & SET:
        return None
    offset = 40
    ranges = []
    for _ in range(count):
        if offset+16 > size:
            return None
        kind, item_size, items, _flags = struct.unpack_from("<IIII",data,offset)
        offset += 16
        end = offset + item_size*items
        if end > size:
            return None
        if kind in (1,2) and item_size == 16 and items == 1:
            step, reserved, lo, hi = struct.unpack_from("<IIii",data,offset)
            if reserved == 0 and 0 < step <= hi-lo:
                ranges.append(FocusRange(lo,hi,step))
        elif kind == 1 and item_size == 8 and items == 1:
            lo, hi = struct.unpack_from("<ii",data,offset)
            if hi > lo:
                ranges.append(FocusRange(lo,hi,1))
        offset = end
    # Do not join disjoint or contradictory ranges.
    return ranges[0] if ranges and all(r == ranges[0] for r in ranges) else None


@dataclass(frozen=True)
class FocusState:
    value: int
    mode: int
    capabilities: int


def parse_state(data):
    if len(data) < 36:
        raise OSError("KS focus GET returned incomplete data")
    _, _, _, value, mode, caps = struct.unpack_from("<16sIIiII",data)
    if mode & (AUTO|MANUAL) not in (AUTO,MANUAL):
        raise OSError("KS focus GET returned unknown mode")
    return FocusState(value,mode,caps)


class WindowsFocus:
    def __init__(self, device_path):
        # Do not substitute an index, name, arbitrary file, or another camera.
        if sys.platform != "win32" or not isinstance(device_path,str) or not device_path.lower().startswith("\\\\?\\usb#") or "\x00" in device_path:
            raise OSError("Selected camera has no supported USB KS symbolic link")
        self.path = device_path
        self.range = None
        self.state = None
        self.error = None
        self.range_queries = []
        self._kernel = ctypes.WinDLL("kernel32",use_last_error=True)
        self._kernel.CreateFileW.argtypes = [wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
        self._kernel.CreateFileW.restype = wintypes.HANDLE
        self._kernel.DeviceIoControl.argtypes = [wintypes.HANDLE,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(wintypes.DWORD),ctypes.c_void_p]
        self._kernel.DeviceIoControl.restype = wintypes.BOOL
        self._kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self._kernel.CloseHandle.restype = wintypes.BOOL

    def _open(self):
        handle = self._kernel.CreateFileW(self.path,0xc0000000,3,None,3,0,None)
        if handle is None or handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def _io(self,handle,request,output_size,initial=None):
        inp = ctypes.create_string_buffer(request,len(request))
        out = ctypes.create_string_buffer(output_size)
        if initial:
            ctypes.memmove(out,initial,len(initial))
        returned = wintypes.DWORD()
        ok = self._kernel.DeviceIoControl(handle,IOCTL_KS_PROPERTY,inp,len(request),out,output_size,ctypes.byref(returned),None)
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())
        return out.raw[:min(returned.value,output_size)]

    def _get(self,handle):
        request = CONTROL.pack(PROPERTY_SET,FOCUS_ID,GET,0,0,0)
        return parse_state(self._io(handle,request,CONTROL.size))

    def _query_range(self,handle):
        self.range_queries = []
        # Some drivers require the full camera control structure, others
        # accept just KSPROPERTY. Try both with the documented size negotiation.
        requests = [
            ("property", struct.pack("<16sII",PROPERTY_SET,FOCUS_ID,BASIC_SUPPORT)),
            ("camera_control", CONTROL.pack(PROPERTY_SET,FOCUS_ID,BASIC_SUPPORT,0,0,0)),
        ]
        for name,request in requests:
            sizes = [40, 4096]
            attempted = set()
            while sizes:
                size = sizes.pop(0)
                if size in attempted:
                    continue
                attempted.add(size)
                entry = {"request":name,"buffer_size":size}
                self.range_queries.append(entry)
                try:
                    data = self._io(handle,request,size)
                    entry["returned"] = len(data)
                    entry["hex"] = data[:256].hex()
                    if len(data) >= 8:
                        declared = struct.unpack_from("<I",data,4)[0]
                        if 40 < declared <= 65536 and declared not in attempted:
                            sizes.insert(0,declared)
                    result = parse_range(data)
                    if result is not None:
                        return result
                except OSError as exc:
                    entry["winerror"] = getattr(exc,"winerror",None)
        return None

    def probe(self):
        handle = self._open()
        try:
            self.state = self._get(handle)
            self.range = self._query_range(handle)
            self.error = None
        finally:
            self._kernel.CloseHandle(handle)
        return self

    @property
    def auto(self):
        return bool(self.state and self.state.capabilities & AUTO)

    @property
    def manual(self):
        return bool(self.state and self.state.capabilities & MANUAL)

    def apply(self,mode,distance=None,raw=None):
        if mode == "auto" and self.auto:
            flag = AUTO
        elif mode == "manual" and self.manual:
            flag = MANUAL
        else:
            raise OSError("Requested KS focus mode is not supported")
        handle = self._open()
        try:
            current = self._get(handle)
            if flag == AUTO:
                value = current.value
            elif raw is not None:
                if type(raw) is not int or not -(2**31) <= raw < 2**31:
                    raise ValueError("Invalid raw focus")
                if self.range and (not self.range.minimum <= raw <= self.range.maximum
                                   or (raw-self.range.minimum)%self.range.step):
                    raise ValueError("Focus outside reported range")
                # When the range is unknown, only accept the value read back
                # from the driver, or a one-unit operator-requested step.
                if not self.range and abs(raw-current.value)>1:
                    raise ValueError("Unknown focus range: only adjacent values allowed")
                value = raw
            elif self.range:
                value = self.range.raw(distance)
            else:
                value = current.value
            data = CONTROL.pack(PROPERTY_SET,FOCUS_ID,SET,value,flag,0)
            self._io(handle,data,CONTROL.size,initial=data)
            self.state = self._get(handle)
            if self.state.mode & (AUTO|MANUAL) != flag:
                raise OSError("Driver did not confirm requested focus mode")
            if flag == MANUAL and self.state.value != value:
                raise OSError("Driver did not confirm requested focus value")
            self.error = None
        finally:
            self._kernel.CloseHandle(handle)
        return self.state

    def controls(self):
        state = self.state
        r = self.range
        return {
            "auto_focus": self.auto, "manual_focus": self.manual,
            "focus_auto": bool(state and state.mode & AUTO),
            "focus_distance": r.normalized(state.value) if r and state else 0.,
            "focus_target_supported": False, "focus_backend": "Windows KS",
            "focus_raw": state.value if state else None,
            "focus_range": [r.minimum,r.maximum,r.step] if r else None,
            "focus_capabilities": state.capabilities if state else None,
            "focus_range_queries": self.range_queries,
        }
