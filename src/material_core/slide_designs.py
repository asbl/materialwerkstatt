"""Kompatibilitätsimport; die Engine liegt im Repository `material-renderer`."""
import sys as _sys
from material_renderer import slide_designs as _implementation

_sys.modules[__name__] = _implementation
