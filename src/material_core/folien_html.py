"""Kompatibilitätsimport; die Engine liegt im Repository `material-renderer`."""
import sys as _sys
from material_renderer import folien_html as _implementation

_sys.modules[__name__] = _implementation
