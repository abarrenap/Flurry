"""Read visible desktop window frames in native pixels, front to back."""
import sys
import os

if sys.platform == 'win32':
    import ctypes as c
    from ctypes import wintypes as w
    user = c.windll.user32
    dwm = c.windll.dwmapi
    callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user.EnumWindows.argtypes = [callback, w.LPARAM]
    user.GetShellWindow.restype = w.HWND
    for func in (user.IsWindowVisible, user.IsIconic):
        func.argtypes = [w.HWND]
    user.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
    dwm.DwmGetWindowAttribute.argtypes = [w.HWND, w.DWORD, c.c_void_p, w.DWORD]

    class MONITORINFOEXW(c.Structure):
        _fields_ = [('cbSize', w.DWORD), ('rcMonitor', w.RECT), ('rcWork', w.RECT),
                    ('dwFlags', w.DWORD), ('szDevice', w.WCHAR * 32)]

    monitor_proc = c.WINFUNCTYPE(w.BOOL, w.HANDLE, w.HDC, c.POINTER(w.RECT), w.LPARAM)
    user.EnumDisplayMonitors.argtypes = [w.HDC, c.c_void_p, monitor_proc, w.LPARAM]
    user.GetMonitorInfoW.argtypes = [w.HANDLE, c.POINTER(MONITORINFOEXW)]

    def monitors():
        result = []
        @monitor_proc
        def visit(hmon, _hdc, _rect, _data):
            info = MONITORINFOEXW()
            info.cbSize = c.sizeof(MONITORINFOEXW)
            if user.GetMonitorInfoW(hmon, c.byref(info)):
                r = info.rcMonitor
                result.append((info.szDevice, r.left, r.top, r.right - r.left, r.bottom - r.top))
            return True
        user.EnumDisplayMonitors(None, None, visit, 0)
        return result

    def frames(include_self=False):
        rows = []
        @callback
        def visit(hwnd, _):
            if not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd) or hwnd == user.GetShellWindow():
                return True
            pid = w.DWORD()
            user.GetWindowThreadProcessId(hwnd, c.byref(pid))
            if not include_self and pid.value == os.getpid():
                return True
            cloaked = w.DWORD()
            dwm.DwmGetWindowAttribute(hwnd, 14, c.byref(cloaked), 4)
            rect = w.RECT()
            if not cloaked.value and not dwm.DwmGetWindowAttribute(hwnd, 9, c.byref(rect), c.sizeof(rect)):
                rows.append((hwnd, rect.left, rect.top, rect.right-rect.left, rect.bottom-rect.top))
            return True
        user.EnumWindows(visit, 0)
        return rows
elif sys.platform == 'darwin':
    import Quartz as cg
    from AppKit import NSRunningApplication
    from functools import lru_cache

    @lru_cache(maxsize=256)
    def notification_owner(pid):
        app=NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        return bool(app and str(app.bundleIdentifier()).lower().startswith('com.apple.notificationcenter'))

    def monitors():
        return []

    def frames(include_self=False,notifications=None):
        # WindowServer and Qt both give top-left positions in points on macOS.
        flags = cg.kCGWindowListOptionOnScreenOnly | cg.kCGWindowListExcludeDesktopElements
        rows = []
        for info in cg.CGWindowListCopyWindowInfo(flags, cg.kCGNullWindowID) or []:
            pid=info.get('kCGWindowOwnerPID',0)
            owner=str(info.get('kCGWindowOwnerName','')).lower().replace(' ','')
            if owner.startswith('notificationcenter') or (pid and notification_owner(pid)):
                if notifications is not None and info.get('kCGWindowAlpha',1)>0:
                    box=info['kCGWindowBounds']
                    if box['Width']>=80 and box['Height']>=28:
                        notifications.append(tuple(float(box[k]) for k in ('X','Y','Width','Height')))
                continue
            if info.get('kCGWindowLayer') != 0:
                continue
            if not include_self and info.get('kCGWindowOwnerPID') == os.getpid():
                continue
            box = info['kCGWindowBounds']
            rows.append((int(info['kCGWindowNumber']), *(float(box[k]) for k in ('X','Y','Width','Height'))))
        return rows
elif sys.platform.startswith('linux'):
    from Xlib import display, X, error
    connection = None

    def monitors():
        return []

    def frames(include_self=False):
        global connection
        if connection is None:
            connection = display.Display()
        d = connection
        root = d.screen().root
        atom = d.intern_atom
        prop = root.get_full_property(atom('_NET_CLIENT_LIST_STACKING'), X.AnyPropertyType)
        rows = []
        if not prop:
            return rows
        for wid in reversed(prop.value):
            try:
                win = d.create_resource_object('window', int(wid))
                if win.get_attributes().map_state != X.IsViewable:
                    continue
                pid = win.get_full_property(atom('_NET_WM_PID'), X.AnyPropertyType)
                if not include_self and pid and pid.value[0] == os.getpid():
                    continue
                box = win.get_geometry()
                pos = root.translate_coords(win, 0, 0)
                ext = win.get_full_property(atom('_NET_FRAME_EXTENTS'), X.AnyPropertyType)
                l, r, t, b = ext.value if ext and len(ext.value)==4 else (0,0,0,0)
                rows.append((int(wid),pos.x-l,pos.y-t,box.width+l+r,box.height+t+b))
            except error.XError:
                continue
        return rows
else:
    def monitors():
        return []

    def frames(include_self=False):
        return []
