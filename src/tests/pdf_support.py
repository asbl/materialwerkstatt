import json

from material_core.builds import BuildService
from material_core.lernstand import pdf_path


def stamp_pdf(root, source):
    service = BuildService(root, None)
    pdf = pdf_path(source, root)
    stat = pdf.stat()
    stamp = service.render_stamp(source)
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(json.dumps({
        'pdf': pdf.relative_to(root).as_posix(), 'mtime_ns': stat.st_mtime_ns,
        'size': stat.st_size, 'signature': service.render_signature(source, source.read_text()),
    }))
