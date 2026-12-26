"""
Atajos globales seguros mediante la API estándar de Windows (RegisterHotKey)
y simulación local de Ctrl+C (SendInput x64 con scan codes) para evaluar y tasar
cualquier objeto en 1 solo botón (poniendo únicamente el cursor encima y pulsando F9).

Incluye activación contextual inteligente: F9 / Ctrl+D solo se captura cuando Path of Exile 2
(o PoE 2 Companion) está en primer plano, para no interferir nunca con F9 en otros juegos o programas.
"""
from __future__ import annotations

import ctypes
import os
import sys
import time
from ctypes import wintypes
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QByteArray

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000

VK_CONTROL = 0x11
VK_ALT = 0x12
VK_SPACE = 0x20
VK_C = 0x43
VK_D = 0x44
VK_E = 0x45
VK_H = 0x48
VK_P = 0x50
VK_F2 = 0x71
VK_F4 = 0x73
VK_F5 = 0x74
VK_F6 = 0x75
VK_F7 = 0x76
VK_F8 = 0x77
VK_F9 = 0x78
VK_F10 = 0x79
VK_F11 = 0x7A

HOTKEY_ID_TOGGLE_OVERLAY = 9101
HOTKEY_ID_CLICK_THROUGH = 9102
HOTKEY_ID_PRICE_CHECK = 9103
HOTKEY_ID_EQUIP_REGISTER = 9104
HOTKEY_ID_TOGGLE_FULL_APP = 9105
HOTKEY_ID_HIDEOUT = 9106

HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SW_RESTORE = 9

PRICE_CHECK_KEY_OPTIONS: dict[str, tuple[int, int]] = {
    "F9": (0, VK_F9),
    "F6": (0, VK_F6),
    "Ctrl+D": (MOD_CONTROL, VK_D),
}

EQUIP_KEY_OPTIONS: dict[str, tuple[int, int]] = {
    "F10": (0, VK_F10),
    "F11": (0, VK_F11),
    "Ctrl+E": (MOD_CONTROL, VK_E),
    "Alt+E": (MOD_ALT, VK_E),
}

FULL_APP_KEY_OPTIONS: dict[str, tuple[int, int]] = {
    "Alt+P": (MOD_ALT, VK_P),
    "F4": (0, VK_F4),
    "Ctrl+Space": (MOD_CONTROL, VK_SPACE),
}

HIDEOUT_KEY_OPTIONS: dict[str, tuple[int, int] | None] = {
    "F5": (0, VK_F5),
    "F2": (0, VK_F2),
    "Alt+H": (MOD_ALT, VK_H),
    "Desactivado": None,
}

PALETTE_KEY_OPTIONS: tuple[str, ...] = ("Ctrl+K", "Ctrl+Shift+F", "Alt+K", "Desactivado")


def format_hotkey_conflict_status(
    registered_labels: list[str],
    issues: list[str],
    palette_key: str = "Ctrl+K",
) -> tuple[bool, str]:
    """Devuelve (hay_conflicto, mensaje_legible) para el badge de estado de atajos en Ajustes."""
    clean_issues = [str(i).strip() for i in (issues or []) if str(i).strip()]
    if clean_issues:
        return (
            True,
            "⚠️ Conflicto detectado: " + " · ".join(clean_issues),
        )
    parts = [str(lbl).strip() for lbl in (registered_labels or []) if str(lbl).strip()]
    pk = str(palette_key or "Ctrl+K").strip()
    if pk and pk.lower() != "desactivado":
        parts.append(f"Buscador {pk}")
    summary = ", ".join(parts) if parts else "ninguno activo"
    return (False, f"✅ Todos los atajos registrados sin conflictos ({summary})")

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
ULONG_PTR = wintypes.WPARAM


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


def _send_key_event(vk: int, key_up: bool = False) -> int:
    user32 = ctypes.windll.user32
    scan = user32.MapVirtualKeyW(vk, 0)
    flags = KEYEVENTF_KEYUP if key_up else 0
    inp = INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUT_UNION(
            ki=KEYBDINPUT(
                wVk=vk,
                wScan=scan,
                dwFlags=flags,
                time=0,
                dwExtraInfo=0,
            )
        ),
    )
    return int(user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)))


_WIN32_SIGS_DONE = False


def _ensure_win32_signatures() -> None:
    """Configura argtypes/restype de 64 bits para evitar truncamiento de HWND/HANDLE en Windows x64."""
    global _WIN32_SIGS_DONE
    if _WIN32_SIGS_DONE or sys.platform != "win32":
        return
    try:
        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        u.GetForegroundWindow.argtypes = []
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u.GetWindowTextLengthW.restype = ctypes.c_int
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowTextW.restype = ctypes.c_int
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.IsWindowVisible.restype = wintypes.BOOL
        u.IsIconic.argtypes = [wintypes.HWND]
        u.IsIconic.restype = wintypes.BOOL
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.ShowWindow.restype = wintypes.BOOL
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.SetForegroundWindow.restype = wintypes.BOOL
        u.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
        u.AllowSetForegroundWindow.restype = wintypes.BOOL
        u.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        u.RegisterHotKey.restype = wintypes.BOOL
        u.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        u.UnregisterHotKey.restype = wintypes.BOOL
        u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u.GetAsyncKeyState.restype = ctypes.c_short
        u.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
        u.MapVirtualKeyW.restype = wintypes.UINT
        u.SendInput.argtypes = [wintypes.UINT, ctypes.c_void_p, ctypes.c_int]
        u.SendInput.restype = wintypes.UINT
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.OpenProcess.restype = wintypes.HANDLE
        k.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        k.QueryFullProcessImageNameW.restype = wintypes.BOOL
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle.restype = wintypes.BOOL
    except Exception:
        pass
    _WIN32_SIGS_DONE = True


def send_ctrl_c_to_active_window(include_alt: bool = False) -> None:
    """
    Envía Ctrl+C (o Ctrl+Alt+C si include_alt=True para leer Prefijos/Sufijos y Tiers exactos)
    local a Path of Exile 2 con cadencia de ~18ms entre eventos para máxima fiabilidad en DirectX.
    Espera brevemente a que se suelte la tecla disparadora (F10/F9/F6/F11/Alt/D/E)
    para evitar que PoE 2 ignore el atajo.
    """
    if sys.platform != "win32":
        return
    _ensure_win32_signatures()
    user32 = ctypes.windll.user32
    trigger_vks = (VK_F6, VK_F9, VK_F10, VK_F11, VK_ALT, VK_D, VK_E)
    for _ in range(10):
        if any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in trigger_vks):
            time.sleep(0.012)
        else:
            break

    ctrl_already_down = bool(user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
    alt_already_down = bool(user32.GetAsyncKeyState(VK_ALT) & 0x8000) if include_alt else False
    pressed_ctrl = False
    pressed_alt = False

    try:
        if not ctrl_already_down:
            _send_key_event(VK_CONTROL, key_up=False)
            pressed_ctrl = True
            time.sleep(0.018)
        elif not bool(user32.GetAsyncKeyState(VK_CONTROL) & 0x8000):
            ctrl_already_down = False
            _send_key_event(VK_CONTROL, key_up=False)
            pressed_ctrl = True
            time.sleep(0.018)

        if include_alt and not alt_already_down:
            _send_key_event(VK_ALT, key_up=False)
            pressed_alt = True
            time.sleep(0.018)

        _send_key_event(VK_C, key_up=False)
        time.sleep(0.018)
        _send_key_event(VK_C, key_up=True)
        time.sleep(0.010)
    finally:
        if pressed_alt:
            _send_key_event(VK_ALT, key_up=True)
            time.sleep(0.008)
        if pressed_ctrl:
            _send_key_event(VK_CONTROL, key_up=True)


def get_foreground_window_title() -> str:
    if sys.platform != "win32":
        return ""
    _ensure_win32_signatures()
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value or ""


_FG_PROC_CACHE: tuple[int, int, str] = (0, 0, "")
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _query_process_image_name_win32(pid: int) -> str:
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return ""
    try:
        buf_len = wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(buf_len.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
            return os.path.basename(buf.value or "").lower()
    finally:
        kernel32.CloseHandle(handle)
    return ""


def get_foreground_window_process_name() -> str:
    global _FG_PROC_CACHE
    try:
        user32 = ctypes.windll.user32
        hwnd = int(user32.GetForegroundWindow() or 0)
        if not hwnd:
            return ""
        if hwnd == _FG_PROC_CACHE[0]:
            return _FG_PROC_CACHE[2]
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value:
            if pid.value == _FG_PROC_CACHE[1] and _FG_PROC_CACHE[2]:
                _FG_PROC_CACHE = (hwnd, int(pid.value), _FG_PROC_CACHE[2])
                return _FG_PROC_CACHE[2]
            pname = _query_process_image_name_win32(int(pid.value))
            if not pname:
                import psutil

                pname = (psutil.Process(pid.value).name() or "").lower()
            _FG_PROC_CACHE = (hwnd, int(pid.value), pname)
            return pname
    except Exception:
        pass
    return ""


def is_poe2_foreground(title: str = "") -> bool:
    pname = get_foreground_window_process_name()
    if pname:
        return pname.startswith("pathofexile")
    t = (title or get_foreground_window_title()).strip().lower()
    return t in ("path of exile 2", "path of exile")


def find_poe2_window_hwnd() -> int:
    """Localiza el HWND de la ventana principal visible de Path of Exile 2 (no-op fuera de Windows)."""
    if sys.platform != "win32":
        return 0
    try:
        import psutil

        user32 = ctypes.windll.user32
        matched: list[int] = []

        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _enum_cb(hwnd: int, _lparam: int) -> bool:
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                length = user32.GetWindowTextLengthW(hwnd)
                title_low = ""
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    title_low = (buf.value or "").strip().lower()
                if title_low in ("path of exile 2", "path of exile"):
                    matched.append(int(hwnd))
                    return False
                pid = wintypes.DWORD(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value:
                    try:
                        pname = (psutil.Process(pid.value).name() or "").lower()
                    except Exception:
                        pname = ""
                    if pname.startswith("pathofexile") and length > 0:
                        matched.append(int(hwnd))
                        return False
            except Exception:
                pass
            return True

        cb = WNDENUMPROC(_enum_cb)
        user32.EnumWindows(cb, 0)
        return matched[0] if matched else 0
    except Exception:
        return 0


def focus_poe2_window() -> bool:
    """Devuelve el foco del teclado/ratón a Path of Exile 2 sin necesitar Alt-Tab."""
    if sys.platform != "win32":
        return False
    try:
        hwnd = find_poe2_window_hwnd()
        if not hwnd:
            return False
        user32 = ctypes.windll.user32
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        try:
            user32.AllowSetForegroundWindow(-1)
        except Exception:
            pass
        return bool(user32.SetForegroundWindow(hwnd))
    except Exception:
        return False


def send_poe2_chat_command(command: str) -> bool:
    """
    Envía UN comando legal de chat a PoE 2 por clic del usuario (1 clic = 1 acción, 100% ToS).
    Pega mediante portapapeles (Enter -> Ctrl+V -> Enter) y devuelve False si PoE 2 no está abierto.
    """
    cmd = (command or "").strip()
    if not cmd or sys.platform != "win32":
        return False
    try:
        import time as _time
        from PySide6.QtWidgets import QApplication

        if not focus_poe2_window():
            return False
        app = QApplication.instance()
        if app is None:
            return False
        cb = app.clipboard()
        prev_clip = cb.text() or ""
        cb.setText(cmd)
        _time.sleep(0.05)

        user32 = ctypes.windll.user32
        VK_RETURN = 0x0D
        VK_CONTROL = 0x11
        VK_V = 0x56
        KEYEVENTF_KEYUP = 0x0002

        def _tap(vk: int) -> None:
            user32.keybd_event(vk, 0, 0, 0)
            _time.sleep(0.015)
            user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)

        _tap(VK_RETURN)
        _time.sleep(0.03)
        user32.keybd_event(VK_CONTROL, 0, 0, 0)
        _time.sleep(0.012)
        _tap(VK_V)
        _time.sleep(0.012)
        user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
        _time.sleep(0.03)
        _tap(VK_RETURN)
        _time.sleep(0.06)
        cb.setText(prev_clip)
        return True
    except Exception:
        return False


def force_window_topmost(hwnd: int, topmost: bool) -> bool:
    """Refuerza HWND_TOPMOST / HWND_NOTOPMOST de forma segura en Windows x64."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        set_pos = user32.SetWindowPos
        set_pos.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        set_pos.restype = wintypes.BOOL
        insert_after = ctypes.c_void_p(HWND_TOPMOST if topmost else HWND_NOTOPMOST)
        return bool(
            set_pos(
                ctypes.c_void_p(int(hwnd)),
                insert_after,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
        )
    except Exception:
        return False


class WinHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callbacks: dict[int, Callable[[], None]]) -> None:
        super().__init__()
        self.callbacks = callbacks
        self._registered_ids: set[int] = set()
        self._price_key_label: str = "F9"
        self._equip_key_label: str = "F10"
        self._full_app_key_label: str = "Alt+P"
        self._hideout_key_label: str = "F5"
        self.registration_issues: list[str] = []
        self.registered_labels: list[str] = []

    def is_registered(self, hk_id: int) -> bool:
        return hk_id in self._registered_ids

    def register_defaults(
        self,
        price_key_label: str = "F9",
        equip_key_label: str = "F10",
        full_app_key_label: str = "Alt+P",
        hideout_key_label: str = "F5",
    ) -> list[str]:
        self.unregister_all()
        self.registration_issues = []
        price_key_label = price_key_label if price_key_label in PRICE_CHECK_KEY_OPTIONS else "F9"
        self._price_key_label = price_key_label
        self._equip_key_label = equip_key_label if equip_key_label in EQUIP_KEY_OPTIONS else "F10"
        self._full_app_key_label = (full_app_key_label or "").strip()
        self._hideout_key_label = hideout_key_label if hideout_key_label in HIDEOUT_KEY_OPTIONS else "F5"
        if sys.platform != "win32":
            self.registered_labels = []
            return []
        _ensure_win32_signatures()
        user32 = ctypes.windll.user32

        active_labels: list[str] = []
        for hk_id, mods, vk, label in (
            (HOTKEY_ID_TOGGLE_OVERLAY, MOD_NOREPEAT, VK_F7, "F7"),
            (HOTKEY_ID_CLICK_THROUGH, MOD_NOREPEAT, VK_F8, "F8"),
        ):
            if user32.RegisterHotKey(None, hk_id, mods, vk):
                self._registered_ids.add(hk_id)
                active_labels.append(label)
            else:
                self.registration_issues.append(f"{label} (en uso por otra app)")

        if self._full_app_key_label in FULL_APP_KEY_OPTIONS:
            fa_mods, fa_vk = FULL_APP_KEY_OPTIONS[self._full_app_key_label]
            if user32.RegisterHotKey(None, HOTKEY_ID_TOGGLE_FULL_APP, fa_mods | MOD_NOREPEAT, fa_vk):
                self._registered_ids.add(HOTKEY_ID_TOGGLE_FULL_APP)
                active_labels.append(self._full_app_key_label)
            else:
                self.registration_issues.append(f"{self._full_app_key_label} (en uso por otra app)")

        if self.set_price_hotkey_enabled(True):
            active_labels.append(price_key_label)
        elif price_key_label:
            self.registration_issues.append(f"{price_key_label} (en uso por otra app)")
        if HOTKEY_ID_EQUIP_REGISTER in self._registered_ids:
            active_labels.append(self._equip_key_label)
        elif sys.platform == "win32":
            self.registration_issues.append(f"{self._equip_key_label} (en uso por otra app)")
        if HOTKEY_ID_HIDEOUT in self._registered_ids:
            active_labels.append(f"{self._hideout_key_label} (/hideout)")
        elif HIDEOUT_KEY_OPTIONS.get(self._hideout_key_label) is not None:
            self.registration_issues.append(f"{self._hideout_key_label} (en uso por otra app)")

        self.registered_labels = active_labels
        return active_labels

    def set_price_hotkey_enabled(self, enabled: bool) -> bool:
        if sys.platform != "win32":
            return False
        _ensure_win32_signatures()
        user32 = ctypes.windll.user32
        if not enabled:
            for hid in (HOTKEY_ID_PRICE_CHECK, HOTKEY_ID_EQUIP_REGISTER, HOTKEY_ID_HIDEOUT):
                if hid in self._registered_ids:
                    user32.UnregisterHotKey(None, hid)
                    self._registered_ids.discard(hid)
            return False

        ok = HOTKEY_ID_PRICE_CHECK in self._registered_ids
        if not ok:
            p_mods, p_vk = PRICE_CHECK_KEY_OPTIONS.get(self._price_key_label, (0, VK_F9))
            if user32.RegisterHotKey(None, HOTKEY_ID_PRICE_CHECK, p_mods | MOD_NOREPEAT, p_vk):
                self._registered_ids.add(HOTKEY_ID_PRICE_CHECK)
                ok = True

        if HOTKEY_ID_EQUIP_REGISTER not in self._registered_ids:
            e_mods, e_vk = EQUIP_KEY_OPTIONS.get(self._equip_key_label, (0, VK_F10))
            if user32.RegisterHotKey(None, HOTKEY_ID_EQUIP_REGISTER, e_mods | MOD_NOREPEAT, e_vk):
                self._registered_ids.add(HOTKEY_ID_EQUIP_REGISTER)

        ho_spec = HIDEOUT_KEY_OPTIONS.get(self._hideout_key_label)
        if ho_spec is not None and HOTKEY_ID_HIDEOUT not in self._registered_ids:
            ho_mods, ho_vk = ho_spec
            if user32.RegisterHotKey(None, HOTKEY_ID_HIDEOUT, ho_mods | MOD_NOREPEAT, ho_vk):
                self._registered_ids.add(HOTKEY_ID_HIDEOUT)

        return ok

    def unregister_all(self) -> None:
        if sys.platform != "win32":
            self._registered_ids.clear()
            return
        _ensure_win32_signatures()
        user32 = ctypes.windll.user32
        for hk_id in list(self._registered_ids):
            try:
                user32.UnregisterHotKey(None, hk_id)
            except Exception:
                pass
        self._registered_ids.clear()

    def nativeEventFilter(self, eventType: QByteArray | bytes, message: int) -> tuple[bool, int]:
        try:
            ev_name = bytes(eventType)
            if b"windows" in ev_name:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    hk_id = int(msg.wParam)
                    cb = self.callbacks.get(hk_id)
                    if cb:
                        cb()
                        return True, 0
        except Exception:
            pass
        return False, 0
