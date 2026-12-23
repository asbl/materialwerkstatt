from __future__ import annotations

from flask import current_app, request, send_file

from material_ui.errors import InvalidInput
from material_ui.storage import RevisionConflict


def register_unit_routes(app, runtime):
    service = runtime.services.units

    @app.get('/api/units')
    def units():
        overview = service.overview()
        revision = overview['overviewRevision']
        if request.if_none_match.contains_weak(revision):
            response = current_app.response_class(status=304)
        else:
            response = current_app.json.response(overview)
        response.set_etag(revision, weak=True)
        return response

    @app.post('/api/units/offline')
    def export_offline():
        from material_ui.offline import offline_package
        data = request.get_json(force=True)
        try:
            archive = offline_package(runtime, data)
        except RevisionConflict:
            raise
        except ValueError as error:
            raise InvalidInput(str(error)) from error
        name = 'unterricht-lehrkraft.zip' if data.get('teacher') else 'unterricht.zip'
        return send_file(archive, mimetype='application/zip', as_attachment=True, download_name=name)

    @app.get('/api/units/folders')
    def unit_folders():
        return service.folder_candidates(request.args.get('klasse', ''), request.args.get('path'))

    @app.post('/api/units/dates')
    def append_unit_dates():
        return service.append_dates(request.get_json(force=True))

    @app.route('/api/units/material', methods=['POST', 'DELETE'])
    def unit_material():
        return service.link_material(request.get_json(force=True), remove=request.method == 'DELETE')

    @app.post('/api/units/attach')
    def attach_unit():
        return service.attach(request.get_json(force=True))

    @app.post('/api/units/new')
    def new_unit():
        return service.create(request.get_json(force=True)), 201

    @app.post('/api/units')
    def save_unit():
        data = request.get_json(force=True)
        if not isinstance(data, dict) or not isinstance(data.get('path'), str):
            raise InvalidInput('Einheitenpfad fehlt.')
        return service.save(data['path'], data.get('data'), data.get('revision'))

    @app.post('/api/units/theme-delete')
    def delete_unit_theme():
        return service.delete_theme(request.get_json(force=True))
