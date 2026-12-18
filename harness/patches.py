"""Strict UTF-8 paths and byte-exact unified diffs. Apply only in memory."""
import re

from sandbox import safe_name


class InvalidPatch(ValueError):
    pass


def _path(line):
    path = line[4:].rstrip(b"\r\n").decode("utf8")
    if path == "/dev/null":
        return None
    if not path.startswith(("a/", "b/")):
        raise InvalidPatch("Missing path prefix")
    return safe_name(path[2:])


def sections(patch):
    if not patch:
        return
    chunks = re.split(rb"(?m)^diff --git ", patch)
    if chunks[0] or len(chunks) < 2:
        raise InvalidPatch("Expected a file diff")
    for chunk in chunks[1:]:
        lines = chunk.splitlines(keepends=True)
        i = next((n for n, line in enumerate(lines) if line.startswith(b"--- ")), None)
        if i is None or len(lines) <= i + 2 or not lines[i + 1].startswith(b"+++ "):
            raise InvalidPatch("Incomplete unified header")
        old, new = _path(lines[i]), _path(lines[i + 1])
        if not (old or new) or (old and new and old != new):
            raise InvalidPatch("Unsupported rename")
        yield old, new, lines[i + 2:]


def changed_paths(patch):
    return {old or new for old, new, _ in sections(patch)}


def apply(files, patch):
    updated = files.copy()
    for old, new, lines in sections(patch):
        path = old or new
        if (old is None) != (path not in updated):
            raise InvalidPatch(f"Wrong preimage: {path}")
        data, mode = updated.get(path, (b"", 0o644))
        source = data.splitlines(True)
        result = []
        cursor = i = 0
        while i < len(lines):
            match = re.match(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", lines[i])
            if not match:
                raise InvalidPatch(f"Bad hunk: {path}")
            start, nold, dest, nnew = map(int, match.groups(default=b"1"))
            i += 1
            position = start - (1 if nold else 0)
            if not cursor <= position <= len(source):
                raise InvalidPatch("Overlapping or out-of-range hunk")
            result.extend(source[cursor:position])
            if len(result) != dest - (1 if nnew else 0):
                raise InvalidPatch("Invalid destination offset")
            cursor = position
            written = 0
            while i < len(lines) and not lines[i].startswith(b"@@ "):
                sign, value = lines[i][:1], lines[i][1:]
                i += 1
                if i < len(lines) and lines[i].startswith(b"\\ No newline at end of file"):
                    value = value.removesuffix(b"\n")
                    i += 1
                if sign not in (b" ", b"+", b"-"):
                    raise InvalidPatch("Unexpected hunk line")
                if sign != b"+":
                    if cursor >= len(source) or source[cursor] != value:
                        raise InvalidPatch(f"Context mismatch: {path}:{cursor + 1}")
                    cursor += 1
                if sign != b"-":
                    result.append(value)
                    written += 1
            if cursor - position != nold or written != nnew:
                raise InvalidPatch("Wrong hunk length")
        result.extend(source[cursor:])
        if new is None:
            if result:
                raise InvalidPatch("Deletion leaves content")
            del updated[path]
        else:
            updated[path] = (b"".join(result), mode)
    return updated


def prepare(base, candidate, tests):
    """Restore all hidden-test targets before installing the trusted test patch."""
    files = apply(base, candidate)
    for path in changed_paths(tests):
        if path in base:
            files[path] = base[path]
        else:
            files.pop(path, None)
    return apply(files, tests)
