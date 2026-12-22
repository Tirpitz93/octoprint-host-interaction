import re


MAX_WIDTH = 40
MAX_HEIGHT = 8
GLYPH_COUNT = 8
GLYPH_HEIGHT = 8

_HEADER = re.compile(r"LCD V1 ([1-9][0-9]?) ([1-9][0-9]?)\Z")
_ROW = re.compile(r"LCD R([0-9]+) ([0-9A-F]+)\Z")
_GLYPH = re.compile(r"LCD G([0-7]) ([0-9A-F]{16})\Z")
_ERROR = re.compile(r"LCD ERR ([A-Z0-9_-]{1,32})\Z")


class ProtocolError(ValueError):
    pass


def input_command(flag):
    if flag not in ("W", "S", "B", "L"):
        raise ProtocolError("flag must be exactly one of W, S, B or L")
    return "M941 " + flag


def parse_snapshot(lines):
    lines = [line.rstrip("\r\n") for line in lines]
    if not lines:
        raise ProtocolError("empty LCD snapshot")

    header = _HEADER.fullmatch(lines[0])
    if header is None:
        raise ProtocolError("invalid LCD snapshot header")
    width, height = (int(value) for value in header.groups())
    if width > MAX_WIDTH or height > MAX_HEIGHT:
        raise ProtocolError("LCD dimensions exceed supported bounds")
    if len(lines) != height + GLYPH_COUNT + 2 or lines[-1] != "LCD END":
        raise ProtocolError("incomplete LCD snapshot frame")

    rows = []
    for row_index, line in enumerate(lines[1 : height + 1]):
        match = _ROW.fullmatch(line)
        if match is None or int(match.group(1)) != row_index:
            raise ProtocolError("invalid LCD row record")
        encoded = match.group(2)
        if len(encoded) != width * 2:
            raise ProtocolError("LCD row has an invalid byte count")
        rows.append(list(bytes.fromhex(encoded)))

    glyphs = []
    glyph_lines = lines[height + 1 : height + GLYPH_COUNT + 1]
    for slot, line in enumerate(glyph_lines):
        match = _GLYPH.fullmatch(line)
        if match is None or int(match.group(1)) != slot:
            raise ProtocolError("invalid LCD glyph record")
        glyphs.append(list(bytes.fromhex(match.group(2))))

    return {
        "version": 1,
        "width": width,
        "height": height,
        "rows": rows,
        "glyphs": glyphs,
    }


def is_error_line(line):
    return _ERROR.fullmatch(line) is not None
