"""Kompatibilitätsimport; die Engine liegt im Repository `material-renderer`."""
import sys as _sys
from material_renderer import template_versions as _implementation

_sys.modules[__name__] = _implementation

if __name__ == "__main__":
    _implementation.main()
