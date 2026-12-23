"""Einsatzdatum eines Materials erbt still das Plandatum der Einheit."""
import shutil
import subprocess

import pytest


@pytest.mark.skipif(shutil.which('node') is None, reason='Node fehlt')
def test_material_date_inherits_planned_date():
    script = r'''
      import assert from 'node:assert/strict';
      import { readFileSync } from 'node:fs';
      const url = text => 'data:text/javascript;base64,' + Buffer.from(text).toString('base64');
      const utils = url("export const escapeHtml = value => String(value ?? '');");
      const source = readFileSync('src/material_ui/static/unit-material-use.js', 'utf8')
        .replace("'./ui-utils.js'", JSON.stringify(utils));
      const { unitPlannedDate, materialUseChange, materialUseButton } = await import(url(source));

      // Termine ohne Material haben Vorrang, sonst gilt der erste Termin der Einheit.
      assert.equal(unitPlannedDate({data: {einsatz: [
        {datum: '2026-12-11', material: 'a.qmd'}, {datum: '2026-11-06'}, {datum: '2026-09-01'}]}}), '2026-09-01');
      assert.equal(unitPlannedDate({data: {einsatz: [
        {datum: '2026-12-11', material: 'a.qmd'}, {datum: '2026-11-05', material: 'b.qmd'}]}}), '2026-11-05');
      assert.equal(unitPlannedDate({data: {einsatz: []}}), '');
      assert.equal(unitPlannedDate({data: {}}), '');
      assert.equal(unitPlannedDate({}), '');

      // Gleiches Datum: still erben, kein eigener Einsatz.
      assert.equal(materialUseChange([], 'ab.qmd', '2026-11-06', '2026-11-06'), null);
      // Ein Statuswechsel bei gleichem Datum bleibt ein normaler Einsatz.
      assert.deepEqual(materialUseChange(
        [{datum: '2026-11-06', material: 'ab.qmd', lerngruppe: '5a'}], 'ab.qmd', '2026-11-06', '2026-11-06'),
        {dates: ['2026-11-06']});
      // Nur das ausdrückliche Erben entfernt den Eintrag und zieht Metadaten um.
      assert.deepEqual(materialUseChange(
        [{datum: '2026-11-06', material: 'ab.qmd', lerngruppe: '5a'}], 'ab.qmd', '2026-11-06', '2026-11-06', true),
        {remove: [{datum: '2026-11-06', lerngruppe: '5a', material: 'ab.qmd'}],
         mergeIntoUnit: true, inheritDate: '2026-11-06'});
      assert.equal(materialUseChange([], 'ab.qmd', '2026-11-06', '2026-11-06', true), null);
      // Abweichendes Datum: genau ein eigener Einsatz.
      assert.deepEqual(materialUseChange([], 'ab.qmd', '2026-11-06', '2026-11-13'),
        {dates: ['2026-11-13']});
      assert.deepEqual(materialUseChange([{datum: '2026-11-06', material: 'ab.qmd'}], 'ab.qmd', '', '2026-11-13'),
        {dates: ['2026-11-13']});

      const node = () => ({ innerHTML: '', className: '', type: '', title: '', dataset: {},
        setAttribute() {}, addEventListener() {}, append() {}, focus() {}, remove() {},
        showModal() {}, close() {}, querySelector: () => node(), querySelectorAll: () => [],
        elements: {} });
      const created = [];
      globalThis.document = { createElement(tag) { const item = node(); item.tag = tag; created.push(item); return item; }, body: node() };
      const opts = {groups: [],
        api: async () => {}, load: async () => {}, isBlocked: () => false, setBusy: () => {},
        labelDate: value => value.split('-').reverse().join('.'), typeIcon: () => '<svg></svg>'};

      const inherited = materialUseButton({...opts,
        unit: {data: {einsatz: [{datum: '2026-11-06'}]}}, entry: {path: 'ab.qmd', title: 'AB'}});
      inherited.onclick();
      let html = created.find(item => item.tag === 'dialog').innerHTML;
      assert.match(html, /name="datum"[^>]*value="2026-11-06"/);
      assert.match(html, /Geerbt vom Plandatum/);
      assert.doesNotMatch(html, /data-inherit/);
      assert.match(created[0].innerHTML, /Plandatum/);

      created.length = 0;
      const explicit = materialUseButton({...opts,
        unit: {data: {einsatz: [{datum: '2026-11-06'}, {datum: '2026-11-13', material: 'ab.qmd'}]}},
        entry: {path: 'ab.qmd', title: 'AB'}});
      explicit.onclick();
      html = created.find(item => item.tag === 'dialog').innerHTML;
      assert.match(html, /name="datum"[^>]*value="2026-11-13"/);
      assert.match(html, /data-inherit/);
    '''
    subprocess.run(['node', '--input-type=module', '-e', script], check=True, capture_output=True, text=True, timeout=15)
