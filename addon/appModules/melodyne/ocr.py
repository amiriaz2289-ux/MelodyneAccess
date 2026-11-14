"""
Windows OCR through NVDA's own recogniser (contentRecog.uwpOcr + screenBitmap).

One recognition at a time (NVDA's recognisers are not re-entrant); results are
delivered on NVDA's main thread. Ported from Melodyne Access 1.6, where it was
verified on Melodyne's dialogs.
"""

import time
from collections import namedtuple

import queueHandler
from logHandler import log

# Centre (cx, cy) and left edge of a recognised word, in screen pixels.
Word = namedtuple("Word", "text cx cy left")

_BUSY_TIMEOUT = 6.0
_state = {"recognizers": {}, "busy": False, "since": 0.0}


def _make_recognizer(factor=None):
    from contentRecog import uwpOcr

    class MelodyneOcr(uwpOcr.UwpOcr):
        def getResizeFactor(self, width, height):
            if factor:
                return factor
            # Measured in 1.6: small regions read far better enlarged twice.
            return 2 if max(width, height) < 900 else 1

    return MelodyneOcr()


def is_busy():
    return _state["busy"] and time.time() - _state["since"] < _BUSY_TIMEOUT


def _lines_from_result(result, info):
    lines = []
    for line in getattr(result, "data", None) or []:
        words = []
        for w in line:
            if not isinstance(w, dict):
                continue
            text = str(w.get("text", "")).strip()
            if not text:
                continue
            x, y = w.get("x", 0), w.get("y", 0)
            cx = info.convertXToScreen(x + w.get("width", 0) / 2)
            cy = info.convertYToScreen(y + w.get("height", 0) / 2)
            words.append(Word(text, int(cx), int(cy), int(info.convertXToScreen(x))))
        if words:
            lines.append(words)
    return lines


def recognize(left, top, width, height, on_lines, factor=None, light_text=False, margin=0):
    """OCRs a screen rectangle; on_lines(lines or None) runs on the main thread.

    Returns False (and never calls on_lines) while another recognition runs.
    """
    if is_busy() or width <= 0 or height <= 0:
        return False
    _state["busy"] = True
    _state["since"] = time.time()

    def finish(lines):
        _state["busy"] = False
        try:
            on_lines(lines)
        except Exception:
            log.error("Melodyne Access: OCR callback failed", exc_info=True)

    try:
        from contentRecog import RecogImageInfo
        import screenBitmap

        recognizer = _state["recognizers"].get(factor)
        if recognizer is None:
            recognizer = _state["recognizers"][factor] = _make_recognizer(factor)
        # With a margin the region is placed on a white canvas that much
        # larger on every side (Windows OCR skips text cropped tightly, e.g. a
        # single 15 px row of a list; measured 2026-10-20).
        # The margin is counted in screen coordinates, which must stay on the
        # screen: near its left or top edge it gets narrower (seen 2026-10-21:
        # Preferences at x 0 made them negative and OCR refused the image).
        import ctypes
        screen_w = ctypes.windll.user32.GetSystemMetrics(0)
        screen_h = ctypes.windll.user32.GetSystemMetrics(1)
        margin = max(0, min(margin, left, top, screen_w - left - width, screen_h - top - height))
        info = RecogImageInfo.createFromRecognizer(
            left - margin, top - margin, width + 2 * margin, height + 2 * margin, recognizer)
        pixels = None
        if (margin or info.recogWidth != width or info.recogHeight != height) and \
                info.recogWidth * info.recogHeight <= _SMOOTH_LIMIT:
            pixels = _smooth_capture(left, top, width, height, info.recogWidth, info.recogHeight,
                                     light_text, margin)
        elif margin:
            margin = 0
            info = RecogImageInfo.createFromRecognizer(left, top, width, height, recognizer)
        if pixels is None:
            pixels = screenBitmap.ScreenBitmap(info.recogWidth, info.recogHeight).captureImage(
                left, top, width, height
            )
    except Exception:
        log.error("Melodyne Access: OCR setup failed", exc_info=True)
        _state["recognizers"].pop(factor, None)
        queueHandler.queueFunction(queueHandler.eventQueue, finish, None)
        return True

    def on_result(result):
        lines = None
        if not isinstance(result, Exception):
            try:
                lines = _lines_from_result(result, info)
            except Exception:
                log.error("Melodyne Access: OCR result unreadable", exc_info=True)
        queueHandler.queueFunction(queueHandler.eventQueue, finish, lines)

    try:
        recognizer.recognize(pixels, info, on_result)
    except Exception:
        log.error("Melodyne Access: OCR failed to start", exc_info=True)
        _state["recognizers"].pop(factor, None)
        queueHandler.queueFunction(queueHandler.eventQueue, finish, None)
    return True


# "Meter" in Tahoma 8, one bit per pixel: about the size of Melodyne's small
# text. Windows OCR skips a short value on its own - "4/4", "0 GB" - even
# from a clean enlarged picture, but reads it after a word: "Meter 4/4"
# (tried 2026-10-21 on the time signature).
_ANCHOR_WORD = "Meter"
_ANCHOR = (
    "##...##.......#............",
    "##...##.......#............",
    "#.#.#.#..###..###..###..#.#",
    "#.#.#.#.#...#.#...#...#.##.",
    "#..#..#.#####.#...#####.#..",
    "#..#..#.#.....#...#.....#..",
    "#.....#.#...#.#...#...#.#..",
    "#.....#..###...##..###..#..",
)


def stretch(lum):
    """Rows of brightness made black text on white: the background (the most
    common brightness) becomes 255, the darkest part 0. Light text on a
    dark ground is turned round first."""
    values = sorted(v for row in lum for v in row)
    if not values:
        return lum
    ground = values[len(values) // 2]
    darker = sum(1 for v in values if v < ground - 40)
    lighter = sum(1 for v in values if v > ground + 40)
    if lighter > darker:   # light text on a darker ground (a highlighted row)
        lum = [[255 - v for v in row] for row in lum]
        values = sorted(255 - v for v in values)
        ground = values[len(values) // 2]
    ink = values[max(0, len(values) // 50)]
    span = max(1, ground - ink - 10)
    return [[max(0, min(255, (v - ink) * 255 // span)) for v in row] for row in lum]


def compose_with_anchor(lum, pad=6, gap=6):
    """The anchor word and the stretched value side by side on white, as rows."""
    value = stretch(lum)
    height = max(len(value), len(_ANCHOR)) + 2 * pad
    aw = len(_ANCHOR[0])
    vw = len(value[0]) if value else 0
    width = pad + aw + gap + vw + pad
    canvas = [[255] * width for _ in range(height)]
    a_top = pad + (height - 2 * pad - len(_ANCHOR)) // 2
    for y, row in enumerate(_ANCHOR):
        for x, c in enumerate(row):
            if c == "#":
                canvas[a_top + y][pad + x] = 0
    v_top = pad + (height - 2 * pad - len(value)) // 2
    for y, row in enumerate(value):
        canvas[v_top + y][pad + aw + gap:pad + aw + gap + vw] = row
    return canvas


def without_anchor(text):
    """The text OCR read from an anchored picture, without the anchor word."""
    words = text.split()
    if words and words[0].strip(":").lower() in ("meter", "meler", "meier", "meter.", "metre"):
        words = words[1:]
    return " ".join(words)


def recognize_value(left, top, width, height, on_text, factor=3):
    """OCRs a short value with the anchor word in front; on_text(text or None)
    runs on the main thread. Returns False while another recognition runs."""
    lum = luminance(left, top, width, height)
    if not lum or is_busy():
        return False
    canvas = compose_with_anchor(lum)
    h, w = len(canvas), len(canvas[0])
    raw = bytes(b for row in canvas for v in row for b in (v, v, v, 0))
    _state["busy"] = True
    _state["since"] = time.time()

    def finish(text):
        _state["busy"] = False
        try:
            on_text(text)
        except Exception:
            log.error("Melodyne Access: OCR callback failed", exc_info=True)

    try:
        import screenBitmap
        from contentRecog import RecogImageInfo

        recognizer = _state["recognizers"].get(factor)
        if recognizer is None:
            recognizer = _state["recognizers"][factor] = _make_recognizer(factor)
        # The picture is not on the screen: its coordinates are only used to
        # scale it, and the words' places are not needed.
        info = RecogImageInfo.createFromRecognizer(0, 0, w, h, recognizer)
        out = _scale_bgra(raw, w, h, info.recogWidth, info.recogHeight, 0, 0, info.recogWidth, info.recogHeight)
        out = bytearray(out)
        out[3::4] = bytes(info.recogWidth * info.recogHeight)
        _dump(out, info.recogWidth, info.recogHeight)
        quad = type(screenBitmap.ScreenBitmap(1, 1).captureImage(0, 0, 1, 1)[0][0])
        pixels = ((quad * info.recogWidth) * info.recogHeight).from_buffer_copy(out)
    except Exception:
        log.error("Melodyne Access: anchored OCR setup failed", exc_info=True)
        queueHandler.queueFunction(queueHandler.eventQueue, finish, None)
        return True

    def on_result(result):
        text = None
        if not isinstance(result, Exception):
            try:
                text = without_anchor(" ".join(
                    str(word.get("text", "")) for line in getattr(result, "data", None) or []
                    for word in line if isinstance(word, dict)))
            except Exception:
                log.error("Melodyne Access: OCR result unreadable", exc_info=True)
        queueHandler.queueFunction(queueHandler.eventQueue, finish, text)

    try:
        recognizer.recognize(pixels, info, on_result)
    except Exception:
        log.error("Melodyne Access: OCR failed to start", exc_info=True)
        queueHandler.queueFunction(queueHandler.eventQueue, finish, None)
    return True


# Enlarged images up to this many pixels are scaled smoothly (GDI+ bicubic).
# Measured 2026-10-20: Windows OCR reads "Minor: m", "File" and the rows of
# Melodyne's lists from a smoothly enlarged capture, but drops them from the
# blocky one GDI's StretchBlt makes.
_SMOOTH_LIMIT = 3000000

_gdiplus = {"dll": None, "token": None}


def _gdiplus_dll():
    import ctypes

    if _gdiplus["dll"] is None:
        class StartupInput(ctypes.Structure):
            _fields_ = [("GdiplusVersion", ctypes.c_uint32), ("DebugEventCallback", ctypes.c_void_p),
                        ("SuppressBackgroundThread", ctypes.c_int), ("SuppressExternalCodecs", ctypes.c_int)]

        dll = ctypes.WinDLL("gdiplus")
        token = ctypes.c_size_t()
        if dll.GdiplusStartup(ctypes.byref(token), ctypes.byref(StartupInput(1, None, 0, 0)), None) != 0:
            raise OSError("GdiplusStartup failed")
        _gdiplus["dll"], _gdiplus["token"] = dll, token
    return _gdiplus["dll"]


def _scale_bgra(raw, width, height, out_w, out_h, dest_x, dest_y, dest_w, dest_h):
    """Draws raw BGRA pixels enlarged (bicubic) into a white out_w x out_h canvas."""
    import ctypes

    dll = _gdiplus_dll()
    PIXEL_FORMAT_32BPP_RGB = 0x00022009
    src_buf = ctypes.create_string_buffer(raw, len(raw))
    dst_buf = ctypes.create_string_buffer(b"\xff" * (out_w * out_h * 4), out_w * out_h * 4)
    src, dst, graphics = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        if dll.GdipCreateBitmapFromScan0(width, height, width * 4, PIXEL_FORMAT_32BPP_RGB,
                                         src_buf, ctypes.byref(src)) != 0:
            raise OSError("source bitmap")
        if dll.GdipCreateBitmapFromScan0(out_w, out_h, out_w * 4, PIXEL_FORMAT_32BPP_RGB,
                                         dst_buf, ctypes.byref(dst)) != 0:
            raise OSError("target bitmap")
        if dll.GdipGetImageGraphicsContext(dst, ctypes.byref(graphics)) != 0:
            raise OSError("graphics")
        dll.GdipSetInterpolationMode(graphics, 7)    # high quality bicubic
        dll.GdipSetPixelOffsetMode(graphics, 4)      # half
        if dll.GdipDrawImageRectI(graphics, src, dest_x, dest_y, dest_w, dest_h) != 0:
            raise OSError("draw")
    finally:
        if graphics:
            dll.GdipDeleteGraphics(graphics)
        if dst:
            dll.GdipDisposeImage(dst)
        if src:
            dll.GdipDisposeImage(src)
    return dst_buf.raw


# White text on Melodyne's grey highlight made black on white, which Windows
# OCR reads (it misses the original): applied to each colour channel.
_LIGHT_TEXT = bytes(max(0, min(255, 255 - (v - 150) * 3)) for v in range(256))


def _dump(bgra, w, h):
    """Developer aid: the last image sent to OCR, if the debug folder asks for it."""
    try:
        import os
        import globalVars
        folder = os.path.join(globalVars.appArgs.configPath, "melodyneAccess-debug")
        if not os.path.exists(os.path.join(folder, "dump-ocr")):
            return
        rgb = bytearray(w * h * 3)
        rgb[0::3] = bgra[2::4]
        rgb[1::3] = bgra[1::4]
        rgb[2::3] = bgra[0::4]
        with open(os.path.join(folder, "ocr-%dx%d.ppm" % (w, h)), "wb") as f:
            f.write(b"P6 %d %d 255\n" % (w, h) + bytes(rgb))
    except Exception:
        pass


def _smooth_capture(left, top, width, height, out_w, out_h, light_text=False, margin=0):
    """The screen region enlarged smoothly to out_w x out_h (with `margin`
    screen pixels of white around it), as the BGRA pixel array NVDA's
    recognisers take; None on failure."""
    try:
        import ctypes
        import screenBitmap

        src = screenBitmap.ScreenBitmap(width, height).captureImage(left, top, width, height)
        raw = ctypes.string_at(ctypes.addressof(src), ctypes.sizeof(src))
        scale = out_w / float(width + 2 * margin)
        m = int(round(margin * scale))
        out = _scale_bgra(raw, width, height, out_w, out_h, m, m, out_w - 2 * m, out_h - 2 * m)
        if light_text:
            out = out.translate(_LIGHT_TEXT)
        out = bytearray(out)
        out[3::4] = bytes(out_w * out_h)   # 4th byte 0, as in NVDA's own captures
        _dump(out, out_w, out_h)
        return ((type(src[0][0]) * out_w) * out_h).from_buffer_copy(out)
    except Exception:
        log.debugWarning("Melodyne Access: smooth capture failed", exc_info=True)
        return None

def luminance(left, top, width, height):
    """Brightness (0-255) of a screen region as rows, or None."""
    try:
        import ctypes
        import screenBitmap

        pixels = screenBitmap.ScreenBitmap(width, height).captureImage(left, top, width, height)
        raw = ctypes.string_at(ctypes.addressof(pixels), ctypes.sizeof(pixels))
        stride = width * 4
        return [
            [
                (299 * r + 587 * g + 114 * b) // 1000
                for b, g, r in zip(line[0::4], line[1::4], line[2::4])
            ]
            for line in (raw[row * stride:(row + 1) * stride] for row in range(height))
        ]
    except Exception:
        log.error("Melodyne Access: pixel capture failed", exc_info=True)
        return None


def colours(left, top, width, height):
    """(r, g, b) of every pixel of a screen region, or []."""
    try:
        import ctypes
        import screenBitmap

        pixels = screenBitmap.ScreenBitmap(width, height).captureImage(left, top, width, height)
        raw = ctypes.string_at(ctypes.addressof(pixels), ctypes.sizeof(pixels))
        return list(zip(raw[2::4], raw[1::4], raw[0::4]))
    except Exception:
        log.error("Melodyne Access: pixel capture failed", exc_info=True)
        return []


def raw_capture(left, top, width, height):
    """BGRA bytes of a screen region at full size, or b""."""
    try:
        import ctypes
        import screenBitmap

        pixels = screenBitmap.ScreenBitmap(width, height).captureImage(left, top, width, height)
        return ctypes.string_at(ctypes.addressof(pixels), ctypes.sizeof(pixels))
    except Exception:
        log.error("Melodyne Access: pixel capture failed", exc_info=True)
        return b""


def colours_sampled(left, top, width, height, step=2):
    """(r, g, b) of every step-th pixel of a screen region (rows of width //
    step), or [] - a large area quickly."""
    try:
        import ctypes
        import screenBitmap

        w, h = max(1, width // step), max(1, height // step)
        pixels = screenBitmap.ScreenBitmap(w, h).captureImage(left, top, width, height)
        raw = ctypes.string_at(ctypes.addressof(pixels), ctypes.sizeof(pixels))
        return list(zip(raw[2::4], raw[1::4], raw[0::4]))
    except Exception:
        log.error("Melodyne Access: pixel capture failed", exc_info=True)
        return []


def signature(left, top, width, height, step=8):
    """A cheap fingerprint of a screen region (shrunk 1/step), to skip OCR when nothing changed."""
    try:
        import ctypes
        import screenBitmap

        w, h = max(1, width // step), max(1, height // step)
        pixels = screenBitmap.ScreenBitmap(w, h).captureImage(left, top, width, height)
        return hash(ctypes.string_at(ctypes.addressof(pixels), ctypes.sizeof(pixels)))
    except Exception:
        return None


def shutdown():
    _state["recognizers"].clear()
    _state["busy"] = False
