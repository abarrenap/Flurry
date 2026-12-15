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
elif sys.platform.startswith('linux'):
    from Xlib import display, X, error
    connection = None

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
    def frames(include_self=False):
        return []
