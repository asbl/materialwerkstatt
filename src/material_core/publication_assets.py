"""Kompatibilitätsimport; die Engine liegt im Repository `material-renderer`."""
import sys as _sys
from material_renderer import publication_assets as _implementation

_sys.modules[__name__] = _implementation
