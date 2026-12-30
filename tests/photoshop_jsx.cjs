// A small Photoshop DOM stand-in for the fixed JSX contract. No Adobe runtime required.
const vm = require('node:vm');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const script = fs.readFileSync('photoshop_session.jsx', 'utf8');
let closed = 0, saved = 0;
const title = {id: 12, kind: 'text', textItem: {contents: 'Whey'}, visible: true, opacity: 85, name: 'A|B'};
const copy = {
  id: 56, fullName: {fsName: 'copy.psb'}, saved: false,
  layers: [{id: 11, name: 'Group', typename: 'LayerSet', layers: [title], opacity: 100, visible: true}],
  width: {as: () => 4500}, height: {as: () => 9000},
  historyStates: [1, 2], activeHistoryState: 2,
  duplicate(name, merged) {
    assert.equal(merged, true);
    return {
      mode: 'rgb', bitsPerChannel: 8,
      resizeImage(w,h) { assert.equal(w.value, 900); assert.equal(h.value, 1800); },
      saveAs(file) { assert.equal(file.fsName, 'preview.png'); },
      close() { closed++; }
    };
  },
  save() { this.saved = true; saved++; }
};
const original = {id: 55, fullName: {fsName: 'master.psb'}};
const app = {documents: [original, copy], activeDocument: original, displayDialogs: 'all', open: () => copy};
function run(action, fields={}) {
  const value = vm.runInNewContext(script, {
    GOMZI_REQUEST: {uri:'copy.psb', document:56, preview:'preview.png', action, ...fields},
    File: function(name){this.fsName = name;}, UnitValue: value => ({value}),
    DialogModes:{NO:'no'}, LayerKind:{TEXT:'text'}, ResampleMethod:{}, DocumentMode:{RGB:'rgb'},
    BitsPerChannelType:{EIGHT:8}, PNGSaveOptions:function(){}, Extension:{}, SaveOptions:{}, app
  });
  assert.equal(app.activeDocument, original);
  assert.equal(app.displayDialogs, 'all');
  return value;
}
assert.match(run('start'), /56\|4500\|9000\|0/);
assert.match(run('text', {layer:12, value:'abc|xyz'}), /abc%7Cxyz/);
assert.equal(title.textItem.contents, 'abc|xyz');
run('visible', {layer:12, value:false});
assert.equal(title.visible, false);
run('opacity', {layer:12, value:40});
assert.equal(title.opacity, 40);
run('undo');
assert.equal(copy.activeHistoryState, 1);
assert.equal(run('save', {document:55}), 'CLOSED');
assert.equal(saved, 0);
run('save');
assert.equal(saved, 1);
assert.equal(closed, 6);
title.allLocked = true;
assert.equal(run('text', {layer:12, value:'blocked'}), 'LOCKED');
assert.equal(title.textItem.contents, 'abc|xyz');
console.log('Photoshop script contract passed (simulated DOM).');
