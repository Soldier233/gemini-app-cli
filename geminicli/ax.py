"""Thin, dependency-free bindings for macOS Accessibility (AX) and CGEvent.

Everything is loaded through ctypes so the tool works with the stock
system Python 3 (no pyobjc, no compiled extension).
"""

from __future__ import annotations

import ctypes
import re
import time

# --------------------------------------------------------------------------
# Frameworks
# --------------------------------------------------------------------------

_cf = ctypes.CDLL(
    "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
)
_hiservices = ctypes.CDLL(
    "/System/Library/Frameworks/ApplicationServices.framework"
    "/Frameworks/HIServices.framework/HIServices"
)
_cg = ctypes.CDLL(
    "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
)

CFTypeRef = ctypes.c_void_p

_kCFStringEncodingUTF8 = 0x08000100

# --- CoreFoundation -------------------------------------------------------

_cf.CFStringCreateWithCString.restype = CFTypeRef
_cf.CFStringCreateWithCString.argtypes = [CFTypeRef, ctypes.c_char_p, ctypes.c_uint32]

_cf.CFStringGetCString.restype = ctypes.c_bool
_cf.CFStringGetCString.argtypes = [CFTypeRef, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]

_cf.CFGetTypeID.restype = ctypes.c_ulong
_cf.CFGetTypeID.argtypes = [CFTypeRef]

_cf.CFRetain.restype = CFTypeRef
_cf.CFRetain.argtypes = [CFTypeRef]

_cf.CFRelease.restype = None
_cf.CFRelease.argtypes = [CFTypeRef]

_cf.CFArrayGetCount.restype = ctypes.c_long
_cf.CFArrayGetCount.argtypes = [CFTypeRef]

_cf.CFArrayGetValueAtIndex.restype = CFTypeRef
_cf.CFArrayGetValueAtIndex.argtypes = [CFTypeRef, ctypes.c_long]

_cf.CFArrayCreate.restype = CFTypeRef
_cf.CFArrayCreate.argtypes = [CFTypeRef, ctypes.c_void_p, ctypes.c_long, CFTypeRef]

_cf.CFNumberCreate.restype = CFTypeRef
_cf.CFNumberCreate.argtypes = [CFTypeRef, ctypes.c_int, ctypes.c_void_p]

_cf.CFStringGetTypeID.restype = ctypes.c_ulong
_cf.CFArrayGetTypeID.restype = ctypes.c_ulong
_cf.CFBooleanGetTypeID.restype = ctypes.c_ulong

_kCFNumberDoubleType = 13

_cf.CFBooleanGetValue.restype = ctypes.c_bool
_cf.CFBooleanGetValue.argtypes = [CFTypeRef]

_STRING_TYPE = _cf.CFStringGetTypeID()
_ARRAY_TYPE = _cf.CFArrayGetTypeID()
_BOOL_TYPE = _cf.CFBooleanGetTypeID()


def _cfstr(text: str):
    return _cf.CFStringCreateWithCString(None, text.encode("utf-8"), _kCFStringEncodingUTF8)


def _cfstr_to_py(ref) -> str | None:
    buf = ctypes.create_string_buffer(1 << 20)
    if _cf.CFStringGetCString(ref, buf, len(buf), _kCFStringEncodingUTF8):
        return buf.value.decode("utf-8", "replace")
    return None


# --- HIServices / AX ------------------------------------------------------

_hiservices.AXIsProcessTrusted.restype = ctypes.c_bool

_hiservices.AXUIElementCreateApplication.restype = CFTypeRef
_hiservices.AXUIElementCreateApplication.argtypes = [ctypes.c_int]

_hiservices.AXUIElementGetTypeID.restype = ctypes.c_ulong
_AX_TYPE = _hiservices.AXUIElementGetTypeID()

_hiservices.AXUIElementCopyAttributeValue.restype = ctypes.c_int32
_hiservices.AXUIElementCopyAttributeValue.argtypes = [
    CFTypeRef, CFTypeRef, ctypes.POINTER(CFTypeRef)
]

_hiservices.AXUIElementSetAttributeValue.restype = ctypes.c_int32
_hiservices.AXUIElementSetAttributeValue.argtypes = [CFTypeRef, CFTypeRef, CFTypeRef]

_hiservices.AXUIElementPerformAction.restype = ctypes.c_int32
_hiservices.AXUIElementPerformAction.argtypes = [CFTypeRef, CFTypeRef]

_hiservices.AXUIElementCopyAttributeNames.restype = ctypes.c_int32
_hiservices.AXUIElementCopyAttributeNames.argtypes = [CFTypeRef, ctypes.POINTER(CFTypeRef)]

_hiservices.AXUIElementCopyActionNames.restype = ctypes.c_int32
_hiservices.AXUIElementCopyActionNames.argtypes = [CFTypeRef, ctypes.POINTER(CFTypeRef)]

_hiservices.AXIsProcessTrustedWithOptions.restype = ctypes.c_bool
_hiservices.AXIsProcessTrustedWithOptions.argtypes = [CFTypeRef]

_hiservices.AXUIElementCopyMultipleAttributeValues.restype = ctypes.c_int32
_hiservices.AXUIElementCopyMultipleAttributeValues.argtypes = [
    CFTypeRef, CFTypeRef, ctypes.c_uint32, ctypes.POINTER(CFTypeRef)
]

_hiservices.AXUIElementIsAttributeSettable.restype = ctypes.c_int32
_hiservices.AXUIElementIsAttributeSettable.argtypes = [
    CFTypeRef, CFTypeRef, ctypes.POINTER(ctypes.c_ubyte)
]

_hiservices.AXUIElementSetMessagingTimeout.restype = ctypes.c_int32
_hiservices.AXUIElementSetMessagingTimeout.argtypes = [CFTypeRef, ctypes.c_float]

# --- CGEvent --------------------------------------------------------------

_cg.CGEventCreateKeyboardEvent.restype = CFTypeRef
_cg.CGEventCreateKeyboardEvent.argtypes = [CFTypeRef, ctypes.c_uint16, ctypes.c_bool]

_cg.CGEventPost.restype = None
_cg.CGEventPost.argtypes = [ctypes.c_uint32, CFTypeRef]

_cg.CGEventSetFlags.restype = None
_cg.CGEventSetFlags.argtypes = [CFTypeRef, ctypes.c_uint64]

class CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class CGSize(ctypes.Structure):
    _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]


_cg.CGEventSetIntegerValueField.restype = None
_cg.CGEventSetIntegerValueField.argtypes = [CFTypeRef, ctypes.c_int32, ctypes.c_int64]
_cg.CGEventCreateMouseEvent.restype = CFTypeRef
_cg.CGEventCreateMouseEvent.argtypes = [CFTypeRef, ctypes.c_uint32, CGPoint, ctypes.c_uint32]

_hiservices.AXValueGetType.restype = ctypes.c_int32
_hiservices.AXValueGetType.argtypes = [CFTypeRef]
_hiservices.AXValueGetValue.restype = ctypes.c_bool
_hiservices.AXValueGetValue.argtypes = [CFTypeRef, ctypes.c_int32, ctypes.c_void_p]

_cg.CGEventCreate.restype = CFTypeRef
_cg.CGEventCreate.argtypes = [CFTypeRef]

_cg.CGEventKeyboardSetUnicodeString.restype = None
_cg.CGEventKeyboardSetUnicodeString.argtypes = [
    CFTypeRef, ctypes.c_ulong, ctypes.POINTER(ctypes.c_uint16)
]

kCGHIDEventTap = 0
kCGSessionEventTap = 1

kAXValueCGPointType = 1
kAXValueCGSizeType = 2

kCGEventLeftMouseDown = 1
kCGEventLeftMouseUp = 2
kCGEventMouseMoved = 5
kCGMouseEventClickState = 1

kCGEventFlagMaskShift = 1 << 17
kCGEventFlagMaskControl = 1 << 18
kCGEventFlagMaskAlternate = 1 << 19
kCGEventFlagMaskCommand = 1 << 20

# Virtual key codes
KEY_RETURN = 36
KEY_ESCAPE = 53
KEY_G = 5
KEY_UP = 126


# --------------------------------------------------------------------------
# Helpers used by the Element wrapper
# --------------------------------------------------------------------------

_MISSING = object()


def _ref_array(refs):
    """Build a C array of CFTypeRefs from a python list."""
    arr = (ctypes.c_void_p * len(refs))()
    for i, ref in enumerate(refs):
        arr[i] = ref
    return arr


def _to_python(ref):
    """Convert one CF value from AX into a python value."""
    if not ref:
        return None
    type_id = _cf.CFGetTypeID(ref)
    if type_id == _STRING_TYPE:
        return _cfstr_to_py(ref)
    if type_id == _BOOL_TYPE:
        return _cf.CFBooleanGetValue(ref)
    if type_id == _AX_TYPE:
        return Element(ref)
    if type_id == _ARRAY_TYPE:
        n = _cf.CFArrayGetCount(ref)
        items = []
        for i in range(n):
            child = _cf.CFArrayGetValueAtIndex(ref, i)
            if child and _cf.CFGetTypeID(child) == _AX_TYPE:
                items.append(Element(child))
        return items
    return None


# --------------------------------------------------------------------------
# Element wrapper
# --------------------------------------------------------------------------


_default_timeout = 2.0


def set_default_timeout(seconds: float):
    """Bound AX messaging for every element created afterwards."""
    global _default_timeout
    _default_timeout = float(seconds)


class Element:
    """Owns one retained AXUIElementRef."""

    __slots__ = ("ref", "_released", "_cache")

    def __init__(self, ref, owns: bool = False):
        self.ref = ref
        self._released = False
        self._cache = {}
        if not owns:
            _cf.CFRetain(ref)
        if _default_timeout:
            _hiservices.AXUIElementSetMessagingTimeout(ref, ctypes.c_float(_default_timeout))

    # -- lifecycle ---------------------------------------------------------
    def release(self):
        if not self._released and self.ref:
            _cf.CFRelease(self.ref)
            self._released = True

    def __del__(self):
        try:
            self.release()
        except Exception:
            pass

    def __repr__(self):
        return f"<AX {self.role} {self.title!r}>"

    # -- attributes --------------------------------------------------------
    def raw_attr(self, name: str):
        """Return a retained CF ref for an attribute, or None."""
        out = ctypes.c_void_p()
        key = _cfstr(name)
        try:
            err = _hiservices.AXUIElementCopyAttributeValue(
                self.ref, key, ctypes.byref(out)
            )
        finally:
            _cf.CFRelease(key)
        if err != 0 or not out.value:
            return None
        return out

    #: attributes that never change for a given element
    _STATIC = frozenset({
        "AXRole", "AXSubrole", "AXRoleDescription", "AXIdentifier",
        "AXTitle", "AXDescription", "AXHelp",
    })

    def get(self, name: str):
        """Attribute value as Python: str | bool | list[Element] | None."""
        if name in self._STATIC:
            cached = self._cache.get(name, _MISSING)
            if cached is not _MISSING:
                return cached
        ref = self.raw_attr(name)
        value = _to_python(ref) if ref else None
        if name in self._STATIC:
            self._cache[name] = value
        return value

    def fetch(self, names) -> dict:
        """Read several attributes in a single IPC round-trip."""
        keys = [_cfstr(n) for n in names]
        try:
            arr = _cf.CFArrayCreate(
                None, ctypes.cast(_ref_array(keys), ctypes.c_void_p),
                len(keys), None,
            )
            out = ctypes.c_void_p()
            err = _hiservices.AXUIElementCopyMultipleAttributeValues(
                self.ref, arr, 0, ctypes.byref(out)
            )
            _cf.CFRelease(arr)
            if err != 0 or not out.value:
                return {n: self.get(n) for n in names}
            result = {}
            try:
                for i, name in enumerate(names):
                    if i >= _cf.CFArrayGetCount(out):
                        break
                    ref = _cf.CFArrayGetValueAtIndex(out, i)
                    result[name] = _to_python(ref) if ref else None
            finally:
                _cf.CFRelease(out)
            return result
        finally:
            for k in keys:
                _cf.CFRelease(k)

    def str_attr(self, name: str) -> str | None:
        v = self.get(name)
        return v if isinstance(v, str) else None

    def bool_attr(self, name: str) -> bool | None:
        v = self.get(name)
        return v if isinstance(v, bool) else None

    def children(self) -> list["Element"]:
        v = self.get("AXChildren")
        return v if isinstance(v, list) else []

    def attr_names(self) -> list[str]:
        out = ctypes.c_void_p()
        err = _hiservices.AXUIElementCopyAttributeNames(self.ref, ctypes.byref(out))
        if err != 0 or not out.value:
            return []
        try:
            n = _cf.CFArrayGetCount(out)
            names = []
            for i in range(n):
                ref = _cf.CFArrayGetValueAtIndex(out, i)
                s = _cfstr_to_py(ref) if ref else None
                if s:
                    names.append(s)
            return names
        finally:
            _cf.CFRelease(out)

    # -- convenience -------------------------------------------------------
    @property
    def role(self) -> str:
        return self.str_attr("AXRole") or ""

    @property
    def subrole(self) -> str:
        return self.str_attr("AXSubrole") or ""

    @property
    def title(self) -> str:
        return self.str_attr("AXTitle") or ""

    @property
    def description(self) -> str:
        return self.str_attr("AXDescription") or ""

    @property
    def identifier(self) -> str:
        return self.str_attr("AXIdentifier") or ""

    @property
    def value(self):
        return self.str_attr("AXValue")

    @property
    def enabled(self) -> bool:
        v = self.bool_attr("AXEnabled")
        return True if v is None else v

    # -- geometry ----------------------------------------------------------
    def position(self):
        """(x, y) in screen coordinates, or None."""
        ref = self.raw_attr("AXPosition")
        if not ref:
            return None
        try:
            if _hiservices.AXValueGetType(ref) != kAXValueCGPointType:
                return None
            point = CGPoint()
            if not _hiservices.AXValueGetValue(ref, kAXValueCGPointType, ctypes.byref(point)):
                return None
            return (point.x, point.y)
        finally:
            _cf.CFRelease(ref)

    def size(self):
        ref = self.raw_attr("AXSize")
        if not ref:
            return None
        try:
            if _hiservices.AXValueGetType(ref) != kAXValueCGSizeType:
                return None
            size = CGSize()
            if not _hiservices.AXValueGetValue(ref, kAXValueCGSizeType, ctypes.byref(size)):
                return None
            return (size.width, size.height)
        finally:
            _cf.CFRelease(ref)

    def center(self):
        pos, size = self.position(), self.size()
        if not pos or not size:
            return None
        return (pos[0] + size[0] / 2.0, pos[1] + size[1] / 2.0)

    # -- mutation ----------------------------------------------------------
    def settable(self, name: str) -> bool:
        out = ctypes.c_ubyte(0)
        key = _cfstr(name)
        try:
            err = _hiservices.AXUIElementIsAttributeSettable(
                self.ref, key, ctypes.byref(out)
            )
        finally:
            _cf.CFRelease(key)
        return err == 0 and bool(out.value)

    def set_str(self, name: str, value: str) -> int:
        key = _cfstr(name)
        val = _cfstr(value)
        try:
            return _hiservices.AXUIElementSetAttributeValue(self.ref, key, val)
        finally:
            _cf.CFRelease(key)
            _cf.CFRelease(val)

    def set_elements(self, name: str, elements) -> int:
        """Set an attribute to an array of elements (e.g. AXSelectedChildren)."""
        refs = [e.ref for e in elements]
        key = _cfstr(name)
        arr = _cf.CFArrayCreate(
            None, ctypes.cast(_ref_array(refs), ctypes.c_void_p), len(refs), None
        )
        try:
            return _hiservices.AXUIElementSetAttributeValue(self.ref, key, arr)
        finally:
            _cf.CFRelease(key)
            _cf.CFRelease(arr)

    def set_bool(self, name: str, value: bool) -> int:
        key = _cfstr(name)
        true_ref = ctypes.c_void_p.in_dll(_cf, "kCFBooleanTrue").value
        false_ref = ctypes.c_void_p.in_dll(_cf, "kCFBooleanFalse").value
        try:
            return _hiservices.AXUIElementSetAttributeValue(
                self.ref, key, true_ref if value else false_ref
            )
        finally:
            _cf.CFRelease(key)

    def set_number(self, name: str, value: float) -> int:
        """Set a numeric attribute; a scroll bar's AXValue scrolls its view (0..1)."""
        key = _cfstr(name)
        number = _cf.CFNumberCreate(
            None, _kCFNumberDoubleType, ctypes.byref(ctypes.c_double(float(value)))
        )
        try:
            if not number:
                return -1
            return _hiservices.AXUIElementSetAttributeValue(self.ref, key, number)
        finally:
            _cf.CFRelease(key)
            if number:
                _cf.CFRelease(number)

    def focus(self) -> int:
        return self.set_bool("AXFocused", True)

    def perform(self, action: str) -> int:
        key = _cfstr(action)
        try:
            return _hiservices.AXUIElementPerformAction(self.ref, key)
        finally:
            _cf.CFRelease(key)

    def press(self) -> int:
        return self.perform("AXPress")

    def action_names(self) -> list[str]:
        out = ctypes.c_void_p()
        err = _hiservices.AXUIElementCopyActionNames(self.ref, ctypes.byref(out))
        if err != 0 or not out.value:
            return []
        try:
            n = _cf.CFArrayGetCount(out)
            names = []
            for i in range(n):
                ref = _cf.CFArrayGetValueAtIndex(out, i)
                s = _cfstr_to_py(ref) if ref else None
                if s:
                    names.append(s)
            return names
        finally:
            _cf.CFRelease(out)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def is_trusted() -> bool:
    return bool(_hiservices.AXIsProcessTrusted())


def request_trust() -> bool:
    """Ask the OS to show the Accessibility prompt (adds the app to the list)."""
    cf = _cf
    cf.CFDictionaryCreate.restype = CFTypeRef
    cf.CFDictionaryCreate.argtypes = [
        CFTypeRef, CFTypeRef, CFTypeRef, ctypes.c_long, CFTypeRef, CFTypeRef
    ]
    key = _cfstr("AXTrustedCheckOptionPrompt")
    true_ref = ctypes.c_void_p.in_dll(cf, "kCFBooleanTrue").value
    keys = (ctypes.c_void_p * 1)()
    keys[0] = ctypes.cast(key, ctypes.c_void_p).value
    vals = (ctypes.c_void_p * 1)()
    vals[0] = true_ref
    opts = cf.CFDictionaryCreate(
        None,
        ctypes.cast(keys, ctypes.c_void_p),
        ctypes.cast(vals, ctypes.c_void_p),
        1,
        None,
        None,
    )
    try:
        return bool(_hiservices.AXIsProcessTrustedWithOptions(opts))
    finally:
        _cf.CFRelease(key)
        _cf.CFRelease(opts)


DEFAULT_TIMEOUT = 2.0


def app_element(pid: int, timeout: float | None = None) -> Element:
    if timeout is not None:
        set_default_timeout(timeout)
    el = Element(_hiservices.AXUIElementCreateApplication(pid), owns=True)
    set_timeout(el, _default_timeout)
    return el


def set_timeout(el: Element, seconds: float) -> None:
    """Bound how long AX calls to this element may block (0 disables)."""
    _hiservices.AXUIElementSetMessagingTimeout(el.ref, ctypes.c_float(seconds))


def click(x: float, y: float, tap: int = kCGSessionEventTap, move: bool = True,
          count: int = 1):
    """Post real mouse clicks at screen coordinates (count=2 for double click)."""
    point = CGPoint(float(x), float(y))
    if move:
        move_event = _cg.CGEventCreateMouseEvent(None, kCGEventMouseMoved, point, 0)
        if move_event:
            _cg.CGEventPost(tap, move_event)
            _cf.CFRelease(move_event)
        time.sleep(0.05)
    for n in range(1, count + 1):
        for kind in (kCGEventLeftMouseDown, kCGEventLeftMouseUp):
            event = _cg.CGEventCreateMouseEvent(None, kind, point, 0)
            if event:
                _cg.CGEventSetIntegerValueField(event, kCGMouseEventClickState, n)
                _cg.CGEventPost(tap, event)
                _cf.CFRelease(event)
            time.sleep(0.03)
        time.sleep(0.08)


def post_key(keycode: int, flags: int = 0, tap: int = kCGSessionEventTap):
    down = _cg.CGEventCreateKeyboardEvent(None, keycode, True)
    up = _cg.CGEventCreateKeyboardEvent(None, keycode, False)
    # New events can inherit the previous shortcut's modifiers. In particular,
    # Return after Go to Folder must not be sent as Command-Shift-Return.
    _cg.CGEventSetFlags(down, flags)
    _cg.CGEventSetFlags(up, 0)
    _cg.CGEventPost(tap, down)
    _cg.CGEventPost(tap, up)



# --------------------------------------------------------------------------
# Tree search
# --------------------------------------------------------------------------


#: Subtrees that are large, slow to walk and never hold what the driver needs
DEFAULT_SKIP = frozenset({"AXOutline", "AXMenuBar"})


def walk(el: Element, depth: int = 0, max_depth: int = 60, skip_roles=DEFAULT_SKIP):
    """Yield (depth, element) in document order.

    ``skip_roles`` prunes entire subtrees, which matters a lot: the sidebar
    outline and the menus can hold thousands of nodes each.
    """
    yield depth, el
    if depth >= max_depth or el.role in skip_roles:
        return
    for child in el.children():
        yield from walk(child, depth + 1, max_depth, skip_roles)


def find_all(root: Element, pred, max_depth: int = 60, skip_roles=DEFAULT_SKIP) -> list[Element]:
    """All elements matching pred. Matching elements stay retained by the caller.

    Non-matching wrappers are left to reference counting: releasing an element
    while the traversal generator still holds it would be a use-after-free.
    """
    out = []
    for _depth, el in walk(root, 0, max_depth, skip_roles):
        if el is root:
            continue
        if pred(el):
            out.append(el)
    return out


def find_first(root: Element, pred, max_depth: int = 60, skip_roles=DEFAULT_SKIP) -> Element | None:
    if root is None:
        return None
    for _depth, el in walk(root, 0, max_depth, skip_roles):
        if el is root:
            continue
        if pred(el):
            return el
    return None


#: Progress labels the app shows while a turn runs; not part of the answer
UI_LABELS = frozenset({
    "正在深入思考", "思考中", "已收起", "展开", "已展开", "已完成", "运行中",
    "Thinking", "Thinking…", "Show more",
})


def all_text(el: Element, max_depth: int = 30) -> list[str]:
    """Collect every readable string in a subtree, in document order."""
    out = []

    def visit(node: Element, depth: int):
        if depth > max_depth:
            return
        role = node.role
        if role == "AXStaticText":
            v = node.str_attr("AXValue")
            if v:
                out.append(v)
        elif role == "AXHeading":
            # Section headings inside an answer arrive as AXHeading; the label
            # is truncated around 100 chars, which is fine for real headings.
            v = node.str_attr("AXDescription") or ""
            v = v.strip()
            if v.endswith("..."):
                v = v[:-3].rstrip() + " …"
            if v and v not in UI_LABELS:
                out.append(v)
        elif role in ("AXLink", "AXButton"):
            pass  # UI chrome
        elif role in ("AXTextArea", "AXTextField"):
            v = node.str_attr("AXValue")
            if v:
                out.append(v)
        elif role == "AXImage":
            d = node.description
            if d:
                out.append(f"[图片: {d}]")
        children = node.children()
        for i, child in enumerate(children):
            # A Tasks file card places its name and timestamp immediately
            # before the Open button, as siblings of the actual answer.
            if (child.role == "AXButton" and child.identifier == "cua_artifact_open_button"
                    and i >= 2 and len(out) > 2 and re.search(r"\d{1,2}:\d{2}", out[-1])
                    and all(e.role == "AXStaticText" and e.value == v
                            for e, v in zip(children[i - 2:i], out[-2:]))):
                del out[-2:]
            visit(child, depth + 1)

    visit(el, 0)
    return out
