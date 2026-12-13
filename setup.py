"""Kopiert die öffentlichen Arbeitsbereichsressourcen ins Python-Wheel."""

import runpy
from functools import cached_property
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py


ROOT = Path(__file__).resolve().parent


class BuildPy(build_py):
    @cached_property
    def workspace_files(self):
        workspace = runpy.run_path(str(ROOT / "src/material_core/workspace.py"))
        bundle = workspace["WORKSPACE_BUNDLE"].relative_to(ROOT / "src")
        files = workspace["_tool_files"](ROOT, skip_dirs=frozenset({"drafts"}))
        return {
            bundle / name: source.relative_to(ROOT)
            for name, source in files.items()
            if source.is_file() and not source.is_symlink()
        }

    def get_source_files(self):
        return [*super().get_source_files(), *(path.as_posix() for path in self.workspace_files.values())]

    def get_outputs(self, include_bytecode=1):
        return [
            *super().get_outputs(include_bytecode),
            *(str(Path(self.build_lib) / path) for path in self.workspace_files),
        ]

    def run(self):
        super().run()
        if self.editable_mode:
            return
        for relative, source in self.workspace_files.items():
            destination = Path(self.build_lib) / relative
            self.mkpath(str(destination.parent))
            self.copy_file(source.as_posix(), str(destination))


setup(cmdclass={"build_py": BuildPy})
