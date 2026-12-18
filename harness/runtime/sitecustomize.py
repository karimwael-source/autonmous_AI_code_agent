"""Keep Django's optional development version probe offline in history-free archives."""
import re
import subprocess
import sys

if sys.version_info >= (3, 12):
    # Python 3.12 removed distutils. Use the pinned setuptools compatibility shim.
    import _distutils_hack
    _distutils_hack.add_shim()

_original = subprocess.Popen


class ArchiveProcess(_original):
    def __init__(self, args, *pos, **kw):
        command = args if isinstance(args, str) else " ".join(map(str, args))
        if re.match(r"^git log --pretty=format:%ct --quiet -1 HEAD$", command):
            # The normal no-history result is empty stdout. Never start the probe.
            args = ["/bin/true"]
            kw["shell"] = False
        elif re.match(r"^\s*(?:.*/)?git(?:\s|$)", command):
            raise PermissionError("Version control is disabled")
        super().__init__(args, *pos, **kw)


subprocess.Popen = ArchiveProcess
