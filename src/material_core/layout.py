"""Kompatibilitätsimport; die Engine liegt im Repository `material-renderer`."""
import sys as _sys
from material_renderer import layout as _implementation

_sys.modules[__name__] = _implementation
