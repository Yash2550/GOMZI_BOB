// Fixed local Photoshop ExtendScript. The Windows adapter supplies only data.
(function (request) {
    var file = new File(request.uri);
    var doc, i, rows = [], target, preview;
    var oldDialogs = app.displayDialogs;
    var original = app.documents.length ? app.activeDocument : null;

    function matches(candidate) {
        try {
            return candidate.fullName.fsName.toLowerCase() === file.fsName.toLowerCase();
        } catch (e) { return false; }
    }
    function encode(value) {
        return encodeURIComponent(String(value));
    }
    function walk(group, depth) {
        for (var n = 0; n < group.layers.length; n++) {
            var layer = group.layers[n];
            var folder = layer.typename === 'LayerSet';
            var text = !folder && layer.kind === LayerKind.TEXT;
            var contents = text ? layer.textItem.contents : '';
            var blocked = layer.allLocked || layer.isBackgroundLayer || contents.length > 4096;
            if (rows.length >= 2000 || depth > 64) throw Error('Layer limit');
            if (layer.id === request.layer) target = layer;
            rows.push([layer.id, depth, layer.visible ? 1 : 0, Math.round(layer.opacity),
                folder ? 'group' : text ? 'text' : 'art', blocked ? 1 : 0,
                encode(layer.name), blocked ? '' : encode(contents)].join('|'));
            if (folder) walk(layer, depth + 1);
        }
    }
    try {
        app.displayDialogs = DialogModes.NO;
        if (request.action === 'start') {
            doc = app.open(file);
        } else {
            for (i = 0; i < app.documents.length; i++) {
                if (matches(app.documents[i]) && app.documents[i].id === request.document) {
                    doc = app.documents[i];
                    break;
                }
            }
        }
        if (!doc || !matches(doc)) return 'CLOSED';
        app.activeDocument = doc;
        if (request.action === 'save') {
            doc.save();
            if (!doc.saved) return 'UNSAVED';
        } else if (request.action === 'undo') {
            for (i = doc.historyStates.length - 1; i > 0; i--) {
                if (doc.historyStates[i] == doc.activeHistoryState) {
                    doc.activeHistoryState = doc.historyStates[i - 1];
                    break;
                }
            }
        } else if (request.layer !== undefined) {
            walk(doc, 0);
            if (!target || target.allLocked || target.isBackgroundLayer) return 'LOCKED';
            if (request.action === 'opacity') target.opacity = request.value;
            if (request.action === 'visible') target.visible = request.value;
            if (request.action === 'text') {
                if (target.kind !== LayerKind.TEXT || target.textItem.contents.length > 4096) return 'LOCKED';
                target.textItem.contents = request.value.replace(/\r\n|\n/g, '\r');
            }
            rows = [];
        }
        walk(doc, 0);
        var width = Math.round(doc.width.as('px')), height = Math.round(doc.height.as('px'));
        var header = [doc.id, width, height, doc.saved ? 1 : 0].join('|');
        // Resize and convert only a disposable merged duplicate, never the working document.
        preview = doc.duplicate('GOMZI preview', true);
        var ratio = Math.min(1, 1800 / Math.max(width, height));
        if (ratio < 1) preview.resizeImage(UnitValue(Math.max(1, Math.round(width * ratio)), 'px'),
            UnitValue(Math.max(1, Math.round(height * ratio)), 'px'), null, ResampleMethod.BICUBIC);
        if (preview.mode !== DocumentMode.RGB) preview.changeMode(ChangeMode.RGB);
        if (preview.bitsPerChannel !== BitsPerChannelType.EIGHT) preview.bitsPerChannel = BitsPerChannelType.EIGHT;
        preview.saveAs(new File(request.preview), new PNGSaveOptions(), true, Extension.LOWERCASE);
        return [header].concat(rows).join('\n');
    } finally {
        try { if (preview) preview.close(SaveOptions.DONOTSAVECHANGES); }
        finally {
            app.displayDialogs = oldDialogs;
            if (original) app.activeDocument = original;
        }
    }
})(GOMZI_REQUEST);
