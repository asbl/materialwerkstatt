"""Kompatibilitätsimport; die Engine liegt im Repository `material-renderer`."""
import sys as _sys
from material_renderer import template_roots as _implementation

_sys.modules[__name__] = _implementation
