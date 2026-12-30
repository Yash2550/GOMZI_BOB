/* ============================================================================
   GOMZI BOB PRO v2.0 — CorelDRAW-Inspired Professional Studio Engine
   Connects Menu Bar, Standard Toolbar, Context Property Bar, Design Toolbox,
   Color Palettes, Objects|Layers|Pages Inspector, Multi-Page Nav, Status Bar,
   and Keyboard Shortcuts to the existing Fabric.js & Flask studio engines.
   ============================================================================ */

(function () {
  'use strict';

  const DPI = 96;
  const UNIT_TO_PX = {
    px: 1,
    mm: DPI / 25.4,
    cm: DPI / 2.54,
    in: DPI,
    pt: DPI / 72,
  };

  const PALETTE_COLORS = [
    'none', '#000000', '#333333', '#666666', '#999999', '#CCCCCC', '#FFFFFF',
    '#142D19', '#2E5A36', '#788D43', '#9EB65D', '#E2EDAC',
    '#D62828', '#E63946', '#F77F00', '#FCBF49', '#EAE2B7',
    '#003049', '#0077B6', '#00B4D8', '#90E0EF',
    '#4A148C', '#7B2CBF', '#C77DFF', '#E0AAFF',
    '#6D4C41', '#A1887F', '#FF4D6D', '#2EC4B6'
  ];

  const state = {
    initialized: false,
    activeTool: 'pick',
    unit: 'px',
    activeFill: '#788D43',
    activeStroke: '#142D19',
    clipboardJson: null,
    gridEnabled: false,
    snapEnabled: true,
    inspectorTab: 'objects',
    pages: [{ name: 'Page 1', json: null }],
    currentPageIdx: 0,
    isDrawingShape: false,
    drawStart: null,
    tempShape: null,
    isPanning: false,
    panStart: null,
    nudgePx: 5,
  };

  function getCanvas() {
    return typeof canvaCanvas !== 'undefined' && canvaCanvas ? canvaCanvas : null;
  }

  function notify(msg) {
    if (typeof showToast === 'function') {
      showToast(msg);
    }
  }

  function toUnit(px, unit) {
    const factor = UNIT_TO_PX[unit] || 1;
    const val = px / factor;
    return unit === 'px' ? Math.round(val) : Number(val.toFixed(2));
  }

  function fromUnit(val, unit) {
    const factor = UNIT_TO_PX[unit] || 1;
    return Number(val) * factor;
  }

  function normalizeHex(color) {
    if (!color || typeof color !== 'string') return '#788D43';
    if (color.startsWith('#') && (color.length === 7 || color.length === 4)) {
      if (color.length === 4) {
        return '#' + color[1] + color[1] + color[2] + color[2] + color[3] + color[3];
      }
      return color;
    }
    const m = color.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/i);
    if (!m) return '#788D43';
    const hex = [m[1], m[2], m[3]].map(v => Number(v).toString(16).padStart(2, '0')).join('');
    return '#' + hex;
  }

  function isInternalOverlay(obj) {
    return !obj || obj.isOcrOverlay || obj.isProGrid || obj.excludeFromExport;
  }

  function isInteractionRegion(obj) {
    return !!(obj && obj.isOcrHotspot);
  }

  function editableObject(obj) {
    if(!obj||isInternalOverlay(obj)||isInteractionRegion(obj)||obj.visible===false||
       obj.isLockedArtwork||obj.locked||obj.lockMovementX||obj.lockMovementY||
       (obj.isProtectedBrandLogo&&!obj._logoUnlocked)||
       (typeof isProtectedStudioArtwork==='function'&&isProtectedStudioArtwork(obj)))return false;
    return !['group','activeSelection'].includes(obj.type)||obj.getObjects().every(editableObject);
  }
  function commitMutation(canvas,obj) {
    obj?.setCoords();canvas.requestRenderAll();
    canvas.fire('object:modified',{target:obj});
    if(typeof pushCanvasHistory==='function')pushCanvasHistory();
    if(typeof setSaveStatus==='function')setSaveStatus('unsaved');
    refreshAllProUI();
  }
  window.setVectorFocusMode=function(enabled) {
    const view=document.getElementById('viewDesignStudio');
    if(!view)return;
    const next=enabled??!view.classList.contains('vector-focus');
    if(view.classList.contains('vector-focus')===next)return;
    view.classList.toggle('vector-focus',next);
    const button=document.getElementById('vectorFocusBtn');
    button?.setAttribute('aria-pressed',String(next));
    if(button)button.querySelector('span').textContent=next?'Show panels':'Focus canvas';
    requestAnimationFrame(()=>{if(typeof fitCanvasToStage==='function')fitCanvasToStage();});
  };
  function alignSelection(mode) {
    const c=getCanvas(), objects=c?.getActiveObjects()||[];
    if(!objects.length){notify('Select objects to align');return;}
    if(!objects.every(editableObject)){notify('Unlock editable objects first');return;}
    const page=document.getElementById('vectorAlignReference')?.value==='page'||objects.length===1;
    const {w,h}=getLogicalDims(c);
    if(typeof pushCanvasHistory==='function')pushCanvasHistory();
    c.discardActiveObject();
    const bounds=objects.map(o=>o.getBoundingRect(true,true));
    const offset=window.GomziVectorWorkspace.alignOffsets(bounds,mode,page?{left:0,top:0,width:w,height:h}:null);
    objects.forEach((o,i)=>{o.set({left:o.left+offset[i].dx,top:o.top+offset[i].dy});o.setCoords();});
    c.setActiveObject(objects.length>1?new fabric.ActiveSelection(objects,{canvas:c}):objects[0]);
    commitMutation(c,c.getActiveObject());
  }
  function getLogicalDims(canvas) {
    const w = (canvas && (canvas._logicalWidth || canvas.logicalWidth)) || 1536;
    const h = (canvas && (canvas._logicalHeight || canvas.logicalHeight)) || 512;
    return { w, h };
  }

  // --------------------------------------------------------------------------
  // 1. MENU BAR & COMMAND ROUTER
  // --------------------------------------------------------------------------
  function initMenuBar() {
    const menuBar = document.getElementById('proMenuBar');
    if (!menuBar) return;

    const wraps = Array.from(menuBar.querySelectorAll('.pro-menu-wrap'));
    const closeAll = () => wraps.forEach(w => w.classList.remove('open'));

    wraps.forEach(wrap => {
      const trigger = wrap.querySelector('.pro-menu-trigger');
      if (!trigger) return;
      trigger.addEventListener('click', (e) => {
        e.stopPropagation();
        const wasOpen = wrap.classList.contains('open');
        closeAll();
        if (!wasOpen) wrap.classList.add('open');
      });
    });

    document.addEventListener('click', closeAll);

    document.querySelectorAll('[data-pro-cmd]').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const cmd = btn.getAttribute('data-pro-cmd');
        closeAll();
        executeProCommand(cmd);
      });
    });
  }

  function clickIfExists(id) {
    const el = document.getElementById(id);
    if (el) el.click();
  }

  function openVectorDialog(title,help,fields,action) {
    const dialog=document.getElementById('gomziVectorDialog'),form=document.getElementById('gomziVectorDialogForm');
    if(!dialog||!form)return notify('Vector settings unavailable.');
    document.getElementById('gomziVectorDialogTitle').textContent=title;
    document.getElementById('gomziVectorDialogHelp').textContent=help;
    const container=document.getElementById('gomziVectorDialogFields'),error=document.getElementById('gomziVectorDialogError');
    container.replaceChildren();error.textContent='';
    for(const field of fields){
      const label=document.createElement('label');label.style.cssText='display:grid;gap:4px;font-size:12px;font-weight:600';label.textContent=field.label;
      const input=document.createElement(field.options?'select':'input');input.name=field.name;
      if(field.options){for(const choice of field.options){const option=document.createElement('option');option.value=choice.value;option.textContent=choice.label;input.append(option);}}
      else input.type=field.type||'number';
      input.value=field.value;input.required=true;
      input.style.cssText='padding:8px;border:1px solid #c6d3bf;border-radius:6px;width:100%';
      if(input.type==='number'){input.step=field.step||'any';if(field.min!==undefined)input.min=field.min;if(field.max!==undefined)input.max=field.max;}
      label.append(input);container.append(label);
    }
    const submit=document.getElementById('gomziVectorDialogApply');submit.disabled=false;submit.textContent=fields.length?'Apply':'Close';
    document.getElementById('gomziVectorDialogCancel').onclick=()=>dialog.close();
    form.onsubmit=async e=>{
      e.preventDefault();submit.disabled=true;error.textContent='';
      try{const data=Object.fromEntries(new FormData(form));await action(data);dialog.close();}catch(err){error.textContent=err.message;}finally{submit.disabled=false;}
    };
    dialog.showModal();
  }

  function editGradient(target=getCanvas()?.getActiveObject()) {
    const c=getCanvas();
    if(!editableObject(target)||['image','group','activeSelection','line'].includes(target.type)){notify('Select one unlocked filled vector shape or text object');return;}
    const page=c._activeDocId,old=target.fill,stops=old?.colorStops||[],first=stops[0],last=stops.at(-1);
    const coords=old?.coords;
    const oldAngle=old?.type==='linear'&&coords?Math.atan2(coords.y2-coords.y1,coords.x2-coords.x1)*180/Math.PI:0;
    openVectorDialog('Gradient fill','Create a two-stop editable vector gradient in object-local coordinates. Existing complex gradients are replaced only when you apply.',[
      {name:'kind',label:'Type',value:old?.type==='radial'?'radial':'linear',options:[{value:'linear',label:'Linear'},{value:'radial',label:'Radial'}]},
      {name:'start',label:'Start color',type:'color',value:normalizeHex(first?.color||old)},
      {name:'end',label:'End color',type:'color',value:normalizeHex(last?.color||'#142D19')},
      {name:'angle',label:'Linear angle (degrees)',value:Math.round(oldAngle),min:-360,max:360},
      {name:'opacityStart',label:'Start opacity (%)',value:Math.round((first?.opacity??1)*100),min:0,max:100},
      {name:'opacityEnd',label:'End opacity (%)',value:Math.round((last?.opacity??1)*100),min:0,max:100}
    ],data=>{
      if(c._activeDocId!==page||!c.contains(target)||!editableObject(target))throw Error('Selection changed. Select the object again.');
      const coords=window.GomziVectorWorkspace.gradientGeometry(target.width,target.height,+data.angle,data.kind);
      target.set('fill',new fabric.Gradient({type:data.kind,gradientUnits:'pixels',coords,colorStops:[
        {offset:0,color:data.start,opacity:+data.opacityStart/100},{offset:1,color:data.end,opacity:+data.opacityEnd/100}]}));
      commitMutation(c,target);
      setActiveTool('pick');
    });
  }
  async function runVectorCommand(cmd) {
    const c=getCanvas(),v=window.GomziVectorOps;
    if(!c||!v)return notify('Vector engine unavailable.');
    const apply=async fn=>{await fn();notify('Vector operation complete');};
    const num=(name,label,value,min,max,step='any')=>({name,label,value,min,max,step});
    try{
      switch(cmd){
        case 'vec_to_curves':return await apply(()=>v.toCurves(c));
        case 'vec_compound':return await apply(()=>v.compound(c));
        case 'vec_curve_boolean':return openVectorDialog('Curved shaping','Create an approximate editable result while keeping both original curves. For solid single closed shapes.',[
          {name:'mode',label:'Operation',value:'union',options:[{value:'union',label:'Weld'},{value:'difference',label:'Trim'},{value:'intersection',label:'Intersect'},{value:'xor',label:'Exclude'}]},num('tolerance','Tolerance (document px)',.5,.1,5,.1)],a=>apply(()=>v.curveBoolean(c,a.mode,+a.tolerance)));
        case 'vec_repeat':return openVectorDialog('Step and repeat','Duplicate one editable object with document-pixel offsets.',[num('count','Copies',4,1,20,1),num('dx','Horizontal step',100,-5000,5000),num('dy','Vertical step',0,-5000,5000)],a=>apply(()=>v.repeat(c,+a.count,+a.dx,+a.dy)));
        case 'vec_union':return await apply(()=>v.boolean(c,'union'));
        case 'vec_difference':return await apply(()=>v.boolean(c,'difference'));
        case 'vec_intersection':return await apply(()=>v.boolean(c,'intersection'));
        case 'vec_xor':return await apply(()=>v.boolean(c,'xor'));
        case 'vec_clip':return await apply(()=>v.clip(c));
        case 'vec_release':return await apply(()=>v.releaseClip(c));
        case 'vec_textpath':return await apply(()=>v.textPath(c));
        case 'vec_distx':return await apply(()=>v.distribute(c,'x'));
        case 'vec_disty':return await apply(()=>v.distribute(c,'y'));
        case 'vec_regionfill':return openVectorDialog('Fill closed region','Fill a closed outline or intersection of two closed straight-edged shapes without changing the originals.',[{name:'fill',label:'Region color',type:'color',value:state.activeFill}],a=>apply(()=>v.regionFill(c,a.fill)));
        case 'vec_contour':return openVectorDialog('Contour offset','Select a solid convex polygon. Positive grows; negative insets.',[num('d','Offset (document px)',12,-5000,5000)],a=>apply(()=>v.contour(c,+a.d)));
        case 'vec_blend':return openVectorDialog('Polygon blend','Select two polygons with corresponding vertices. Original endpoints remain editable.',[num('steps','Intermediate objects',5,1,30,1)],a=>apply(()=>v.blend(c,+a.steps)));
        case 'vec_polygon':case 'vec_star':return openVectorDialog(cmd==='vec_star'?'Custom star':'Regular polygon','Create an editable polygon on the current page.',[num('sides','Points',5,3,32,1)],a=>apply(()=>v.regular(c,+a.sides,cmd==='vec_star')));
        case 'vec_envelope':return openVectorDialog('Polygon envelope','Shift the top and bottom of a straight-edged shape independently.',[num('top','Top shift (px)',20,-5000,5000),num('bottom','Bottom shift (px)',-20,-5000,5000)],a=>apply(()=>v.envelope(c,+a.top,+a.bottom)));
        case 'vec_extrude':return openVectorDialog('Polygon extrusion','Generate editable side faces behind a solid polygon.',[num('dx','Horizontal depth (px)',20,-5000,5000),num('dy','Vertical depth (px)',20,-5000,5000),{name:'fill',label:'Side color',type:'color',value:'#344a21'}],a=>apply(()=>v.extrude(c,+a.dx,+a.dy,a.fill)));
        case 'vec_preflight':{
          const p=v.preflight(c);
          return openVectorDialog('Print preflight',p.vector+' vector · '+p.text+' text · '+p.raster+' raster. '+(p.issues.length?p.issues.join(' • '):'No basic trim or raster-resolution warnings.')+' RGB workspace; verify ICC, separations, bleed and fonts with print provider.',[],()=>{});
        }
      }
    }catch(e){notify(e.message);}
  }

  function executeProCommand(cmd) {
    if(cmd.startsWith('vec_'))return runVectorCommand(cmd);
    if(cmd.startsWith('draw_')){setActiveTool(cmd.slice(5));refreshVectorContext();return;}
    if(cmd==='open_vector_drawer'){openRailDrawer('vector');return;}
    if(cmd==='open_photo_workspace'){if(typeof switchMainView==='function')switchMainView('photo-studio');return;}
    const canvas = getCanvas();
    switch (cmd) {
      case 'ai_generate':case 'ai_edit':case 'ai_remove':case 'ai_add':case 'ai_replace':case 'ai_perfect_text':
        openRailDrawer('aitools');
        document.querySelector('#drawerAiTools [data-mode="'+cmd.slice(3)+'"]')?.click();
        document.getElementById(cmd==='ai_generate'?'aiPromptInput':'aiEditTargetInput')?.focus();
        break;
      case 'ai_trace_selected':if(typeof runTraceSelectedImage==='function')runTraceSelectedImage();else notify('AI trace unavailable');break;
      case 'ai_trace_page':clickIfExists('canvaToolConvertVectorBtn');break;
      case 'ai_ocr':clickIfExists('canvaToolGrabTextBtn');break;
      case 'ai_grab':clickIfExists('canvaToolMagicGrabBtn');break;
      case 'ai_clean':clickIfExists('canvaToolCleanPlateBtn');break;
      case 'ai_bg':clickIfExists('canvaToolBgRemoverBtn');break;
      case 'ai_upscale':clickIfExists('canvaToolUpscaleBtn');break;
      case 'source_svg_edit':if(typeof openSourceSvgInspector==='function')openSourceSvgInspector();break;
      case 'new_doc':
        if (canvas) {
          if ((state.pages.length>1||canvas.getObjects().some(o=>!isInternalOverlay(o))) &&
              !window.confirm('Start a new design? Save your current design first if you need it.')) break;
          const was = isHistoryLocked; isHistoryLocked = true;
          try {
            canvas.discardActiveObject();
            canvas.getObjects().filter(o => !isInternalOverlay(o)).forEach(o => canvas.remove(o));
            canvas.backgroundColor = '#FFFFFF';
            canvas._vectorSource = null; canvas._artifactId=null; canvas._activeCdrDocId=null;
            canvas._originalReferenceUrl=null; canvas._ocrRegions=[]; canvas._ocrLogInfo=null;
            canvas._activeDocId='design_'+Date.now();
            activeProjectId=window.activeProjectId=window.INITIAL_PROJECT_ID=null;
            window._activeLabelDocRev=(window._activeLabelDocRev||0)+1;
            canvasHistory=[];historyIndex=-1;
          } finally {isHistoryLocked=was;}
          canvas.renderAll();
          if (typeof pushCanvasHistory === 'function') pushCanvasHistory();
          if (typeof setSaveStatus === 'function') setSaveStatus('unsaved');
          resetPages();
          refreshAllProUI();
          notify('New document created');
        }
        break;
      case 'open_file':
        clickIfExists('universalDesignFileInput');
        break;
      case 'save_doc':
        if (typeof saveCurrentProject === 'function') saveCurrentProject();
        else clickIfExists('canvaApplyBtn');
        break;
      case 'print_doc':
        window.print();
        break;
      case 'export_png':
        clickIfExists('canvaExportPngBtn');
        break;
      case 'export_svg':
        clickIfExists('canvaExportSvgBtn');
        break;
      case 'export_pdf':
        clickIfExists('canvaExportPdfBtn');
        break;
      case 'export_tiff':
        clickIfExists('canvaExportTiffBtn');
        break;
      case 'export_designer_zip':
        clickIfExists('canvaExportDesignerPkgBtn');
        break;
      case 'undo':
        if (typeof undoCanvas === 'function') undoCanvas();
        else clickIfExists('canvaUndoBtn');
        break;
      case 'redo':
        if (typeof redoCanvas === 'function') redoCanvas();
        else clickIfExists('canvaRedoBtn');
        break;
      case 'cut':
        copySelectionToClipboard();
        deleteSelection();
        break;
      case 'copy':
        copySelectionToClipboard();
        break;
      case 'paste':
        pasteFromClipboard();
        break;
      case 'duplicate':
        clickIfExists('canvaDuplicateBtn');
        break;
      case 'delete':
        deleteSelection();
        break;
      case 'select_all':
        selectAllObjects();
        break;
      case 'find_replace':
        clickIfExists('btnSmartFindReplace');
        break;
      case 'zoom_fit':
        if (typeof fitCanvasToStage === 'function') fitCanvasToStage();
        break;
      case 'zoom_100':
        setZoomFactor(1);
        break;
      case 'zoom_in':
        clickIfExists('canvaZoomInBtn');
        break;
      case 'zoom_out':
        clickIfExists('canvaZoomOutBtn');
        break;
      case 'zoom_selection':
        zoomToSelection();
        break;
      case 'toggle_grid':
        toggleCanvasGrid();
        break;
      case 'toggle_snap':
        state.snapEnabled=window.setVectorSnap?.() ?? !state.snapEnabled;
        notify(`Snap to Objects: ${state.snapEnabled ? 'ON' : 'OFF'}`);
        break;
      case 'toggle_ocr_boxes':
        clickIfExists('ocrTextBoxesToggleBtn');
        break;
      case 'toggle_3d':
        clickIfExists('studio3dToggleBtn');
        break;
      case 'add_page':
        addPage(false);
        break;
      case 'dup_page':
        addPage(true);
        break;
      case 'del_page':
        deleteCurrentPage();
        break;
      case 'preset_wrap':
        applyPagePreset('wrap');
        break;
      case 'preset_a4':
        applyPagePreset('a4');
        break;
      case 'preset_square':
        applyPagePreset('square');
        break;
      case 'group':
        groupSelection();
        break;
      case 'ungroup':
        ungroupSelection();
        break;
      case 'bring_front':
        if (canvas && canvas.getActiveObject()) {
          canvas.bringToFront(canvas.getActiveObject());
          canvas.renderAll();
          refreshAllProUI();
        }
        break;
      case 'send_back':
        if (canvas && canvas.getActiveObject()) {
          canvas.sendToBack(canvas.getActiveObject());
          canvas.renderAll();
          refreshAllProUI();
        }
        break;
      case 'lock_toggle':
        clickIfExists('ctxLockBtn');
        break;
      case 'focus_canvas':window.setVectorFocusMode();break;
      case 'gradient_settings':editGradient();break;
      case 'align_left':case 'align_center':case 'align_right':
      case 'align_top':case 'align_middle':case 'align_bottom':
        alignSelection(cmd.slice(6));
        break;
      case 'effect_shadow':
        toggleDropShadow();
        break;
      case 'effect_opacity_50':
        setSelectedOpacity(0.5);
        break;
      case 'effect_opacity_100':
        setSelectedOpacity(1);
        break;
      case 'flip_h':
        clickIfExists('ctxFlipHBtn');
        break;
      case 'rotate_90':
        clickIfExists('ctxRotate90Btn');
        break;
      case 'ocr_detect':
        if (typeof runGrabTextOcr === 'function') runGrabTextOcr();
        break;
      case 'convert_vector':
        if (typeof runConvertToVector === 'function') runConvertToVector();
        break;
      case 'restore_original':
        if (typeof restoreOriginalArtwork === 'function') restoreOriginalArtwork();
        break;
      case 'add_artistic_text':
        insertTextAtCenter(false);
        break;
      case 'add_paragraph_text':
        insertTextAtCenter(true);
        break;
      case 'text_bold':
        toggleTextProp('fontWeight', 'bold', 'normal');
        break;
      case 'text_italic':
        toggleTextProp('fontStyle', 'italic', 'normal');
        break;
      case 'text_underline':
        toggleTextProp('underline', true, false);
        break;
      case 'insert_nutrition_table':
        openRailDrawer('nutrition');
        clickIfExists('btnInsertNutritionTable');
        break;
      case 'open_nutrition_drawer':
        openRailDrawer('nutrition');
        break;
      case 'open_ai_drawer':
        openRailDrawer('aitools');
        break;
      case 'open_smart_drawer':
        openRailDrawer('smartedit');
        break;
      case 'open_brand_drawer':
        openRailDrawer('brand');
        break;
      case 'open_settings':
        if (typeof switchMainView === 'function') switchMainView('settings');
        break;
      case 'open_help':
        if (typeof switchMainView === 'function') switchMainView('help');
        break;
      case 'toggle_left_drawer':
        document.getElementById('studioLeftPanel')?.classList.toggle('collapsed');
        break;
      case 'toggle_inspector':
        document.getElementById('proInspSearchInput')?.focus();
        break;
      case 'shortcuts_help':
        notify('Shortcuts: Space=Pick, F4=Fit, F6=Rect, F7=Ellipse, F8=Text, Ctrl+Z/Y/C/V/D/G/U/S');
        break;
      default:
        break;
    }
  }

  function openRailDrawer(drawerName) {
    const leftPanel = document.getElementById('studioLeftPanel');
    if (leftPanel) leftPanel.classList.remove('collapsed');
    const railBtn = document.querySelector(`#studioToolRail .rail-btn[data-drawer="${drawerName}"]`);
    if (typeof switchStudioDrawer==='function')switchStudioDrawer(drawerName);
    else if (railBtn) railBtn.click();
  }

  // --------------------------------------------------------------------------
  // 2. CLIPBOARD, GROUPING, ALIGNMENT, ZOOM & GRID HELPERS
  // --------------------------------------------------------------------------
  function copySelectionToClipboard() {
    const canvas = getCanvas();
    const active = canvas?.getActiveObject();
    if (!active) return;
    active.clone((cloned) => {
      state.clipboardJson = cloned;
      notify('Copied to clipboard');
    });
  }

  function pasteFromClipboard() {
    const canvas = getCanvas();
    if (!canvas || !state.clipboardJson) return;
    state.clipboardJson.clone((cloned) => {
      canvas.discardActiveObject();
      cloned.set({
        left: (cloned.left || 0) + 18,
        top: (cloned.top || 0) + 18,
        evented: true,
      });
      if (cloned.type === 'activeSelection') {
        cloned.canvas = canvas;
        cloned.forEachObject(obj => canvas.add(obj));
        cloned.setCoords();
      } else {
        canvas.add(cloned);
      }
      state.clipboardJson.top += 18;
      state.clipboardJson.left += 18;
      canvas.setActiveObject(cloned);
      canvas.requestRenderAll();
      if (typeof pushCanvasHistory === 'function') pushCanvasHistory();
      refreshAllProUI();
    });
  }

  function deleteSelection() {
    return window.deleteSelectedCanvasObjects?.();
  }

  function selectAllObjects() {
    const canvas = getCanvas();
    if (!canvas) return;
    const objs = canvas.getObjects().filter(o => !isInternalOverlay(o) && !isProtectedStudioArtwork(o));
    if (!objs.length) return;
    canvas.discardActiveObject();
    const sel = new fabric.ActiveSelection(objs, { canvas });
    canvas.setActiveObject(sel);
    canvas.requestRenderAll();
  }

  function groupSelection() {
    const canvas = getCanvas();
    const active = canvas?.getActiveObject();
    if (!active || active.type !== 'activeSelection') return;
    const grp = active.toGroup();
    grp.set('name', 'Group');
    canvas.requestRenderAll();
    if (typeof pushCanvasHistory === 'function') pushCanvasHistory();
    refreshAllProUI();
  }

  function ungroupSelection() {
    const canvas = getCanvas();
    const active = canvas?.getActiveObject();
    if (!active || active.type !== 'group') return;
    active.toActiveSelection();
    canvas.requestRenderAll();
    if (typeof pushCanvasHistory === 'function') pushCanvasHistory();
    refreshAllProUI();
  }

  function setZoomFactor(factor) {
    const canvas = getCanvas();
    if (!canvas) return;
    if (typeof window.applyViewportZoomAtPoint === 'function') {
      window.applyViewportZoomAtPoint(factor);
      return;
    }
    canvas.setZoom(factor);
    canvas.requestRenderAll();
    const zoomLabel = document.getElementById('canvaZoomVal');
    if (zoomLabel) zoomLabel.textContent = `${Math.round(factor * 100)}%`;
  }

  function zoomToSelection() {
    const canvas = getCanvas();
    const active = canvas?.getActiveObject();
    if (!active) {
      if (typeof fitCanvasToStage === 'function') fitCanvasToStage();
      return;
    }
    if(window.fitVectorSelection)window.fitVectorSelection();
    else {const v=window.GomziVectorWorkspace.fitBounds(active.getBoundingRect(true,true),canvas.getWidth(),canvas.getHeight());canvas.setViewportTransform(v);canvas.requestRenderAll();}
    notify('Focused on selected object');
  }

  function toggleCanvasGrid() {
    const canvas = getCanvas();
    if (!canvas) return;
    state.gridEnabled = !state.gridEnabled;
    document.getElementById('proGridToggleBtn')?.classList.toggle('active', state.gridEnabled);
    canvas.getObjects().filter(o => o.isProGrid).forEach(o => canvas.remove(o));

    if (state.gridEnabled) {
      const { w, h } = getLogicalDims(canvas);
      const step = 40;
      for (let x = step; x < w; x += step) {
        canvas.add(new fabric.Line([x, 0, x, h], {
          stroke: 'rgba(120,141,67,0.22)',
          strokeWidth: 1,
          selectable: false,
          evented: false,
          isProGrid: true,
          excludeFromExport: true,
        }));
      }
      for (let y = step; y < h; y += step) {
        canvas.add(new fabric.Line([0, y, w, y], {
          stroke: 'rgba(120,141,67,0.22)',
          strokeWidth: 1,
          selectable: false,
          evented: false,
          isProGrid: true,
          excludeFromExport: true,
        }));
      }
    }
    canvas.requestRenderAll();
  }

  function toggleDropShadow() {
    const canvas = getCanvas();
    const active = canvas?.getActiveObject();
    if (!editableObject(active)) return;
    if (active.shadow) {
      active.set('shadow', null);
    } else {
      active.set('shadow', new fabric.Shadow({ color: 'rgba(0,0,0,0.28)', blur: 12, offsetX: 4, offsetY: 6 }));
    }
    commitMutation(canvas,active);
  }

  function setSelectedOpacity(val) {
    const canvas = getCanvas();
    const active = canvas?.getActiveObject();
    if (!editableObject(active)) return;
    active.set('opacity', val);
    commitMutation(canvas,active);
  }

  function toggleTextProp(prop, onVal, offVal) {
    const canvas = getCanvas();
    const active = canvas?.getActiveObject();
    if (!editableObject(active) || !['i-text', 'text', 'textbox'].includes(active.type)) return;
    const next = active[prop] === onVal ? offVal : onVal;
    active.set(prop, next);
    commitMutation(canvas,active);
  }

  // --------------------------------------------------------------------------
  // 3. CONTEXT-SENSITIVE PROPERTY TOOLBAR
  // --------------------------------------------------------------------------
  function applyPagePreset(preset) {
    const dims = {
      wrap: [1536, 512],
      square: [1024, 1024],
      a4: [794, 1123],
    }[preset];
    if (!dims || typeof resizeLogicalArtboard !== 'function') return;
    resizeLogicalArtboard(dims[0], dims[1]);
    syncPropertyBarFromSelection();
    refreshStatusBar();
  }

  function syncPropertyBarFromSelection() {
    const canvas = getCanvas();
    const pageGroup = document.getElementById('proPropPageGroup');
    const objGroup = document.getElementById('proPropObjGroup');
    const textGroup = document.getElementById('proPropTextGroup');
    if (!canvas || !pageGroup || !objGroup) return;

    const active = canvas.getActiveObject();
    if (!active) {
      pageGroup.style.display = 'flex';
      objGroup.style.display = 'none';
      if (textGroup) textGroup.style.display = 'none';
      const { w: wPx, h: hPx } = getLogicalDims(canvas);
      const wIn = document.getElementById('proPageWInput');
      const hIn = document.getElementById('proPageHInput');
      if (wIn) wIn.value = toUnit(wPx, state.unit);
      if (hIn) hIn.value = toUnit(hPx, state.unit);
      return;
    }

    pageGroup.style.display = 'none';
    objGroup.style.display = 'flex';
    const isText = ['i-text', 'text', 'textbox'].includes(active.type);
    if (textGroup) textGroup.style.display = isText ? 'flex' : 'none';

    const badge = document.getElementById('proObjTypeBadge');
    if (badge) badge.textContent = (active.name || active.type || 'Object').slice(0, 14);

    const setVal = (id, v) => {
      const el = document.getElementById(id);
      if (el && document.activeElement !== el) el.value = v;
    };
    setVal('proObjXInput', toUnit(active.left || 0, state.unit));
    setVal('proObjYInput', toUnit(active.top || 0, state.unit));
    setVal('proObjWInput', toUnit(active.getScaledWidth(), state.unit));
    setVal('proObjHInput', toUnit(active.getScaledHeight(), state.unit));
    setVal('proObjAngleInput', Math.round(active.angle || 0));
    setVal('proObjStrokeWInput', Number((active.strokeWidth || 0).toFixed(1)));
    setVal('proObjOpacityInput', Math.round((active.opacity ?? 1) * 100));

    if (typeof active.fill === 'string' && active.fill !== 'transparent') {
      setVal('proObjFillInput', normalizeHex(active.fill));
    }
    if (typeof active.stroke === 'string' && active.stroke !== 'transparent') {
      setVal('proObjStrokeInput', normalizeHex(active.stroke));
    }

    const rLabel = document.getElementById('proObjRadiusLabel');
    const rInput = document.getElementById('proObjRadiusInput');
    if (rLabel && rInput) {
      const isRect = active.type === 'rect';
      rLabel.style.display = isRect ? 'inline' : 'none';
      rInput.style.display = isRect ? 'inline-block' : 'none';
      if (isRect) setVal('proObjRadiusInput', Math.round(active.rx || 0));
    }

    if (isText) {
      const fontSelect=document.getElementById('proTextFontSelect');
      const family=active.fontFamily||'Montserrat';
      if(fontSelect&&![...fontSelect.options].some(o=>o.value===family)){const opt=document.createElement('option');opt.value=family;opt.textContent=family;fontSelect.add(opt);}
      setVal('proTextFontSelect', family);
      setVal('proTextSizeInput', Math.round(active.fontSize || 24));
      document.getElementById('proTextBoldBtn')?.classList.toggle('active', active.fontWeight === 'bold' || Number(active.fontWeight) >= 700);
      document.getElementById('proTextItalicBtn')?.classList.toggle('active', active.fontStyle === 'italic');
      document.getElementById('proTextUnderBtn')?.classList.toggle('active', !!active.underline);
    }
  }

  function bindPropertyBarInputs() {
    document.getElementById('proZoomSelect')?.addEventListener('change', (e) => {
      if (e.target.value === 'fit') {
        if (typeof fitCanvasToStage === 'function') fitCanvasToStage();
      } else {
        setZoomFactor(parseFloat(e.target.value));
      }
    });

    document.getElementById('proUnitsSelect')?.addEventListener('change', (e) => {
      state.unit = e.target.value;
      syncPropertyBarFromSelection();
      refreshStatusBar();
    });

    document.getElementById('proPagePresetSelect')?.addEventListener('change', (e) => {
      applyPagePreset(e.target.value);
    });

    const applyPageSizeFromInputs = () => {
      const wPx = Math.max(100, Math.round(fromUnit(document.getElementById('proPageWInput')?.value || 1536, state.unit)));
      const hPx = Math.max(100, Math.round(fromUnit(document.getElementById('proPageHInput')?.value || 512, state.unit)));
      const c=getCanvas(),old=getLogicalDims(c);
      if(wPx>8192||hPx>8192||wPx*hPx>16000000){notify('Page dimensions exceed editor bounds');return;}
      if(c){pushCanvasHistory();c._physicalWidthMm=(c._physicalWidthMm||old.w*25.4/96)*wPx/old.w;c._physicalHeightMm=(c._physicalHeightMm||old.h*25.4/96)*hPx/old.h;}
      if (typeof resizeLogicalArtboard === 'function') resizeLogicalArtboard(wPx, hPx);
      if(c){pushCanvasHistory();setSaveStatus('unsaved');}
      refreshStatusBar();
    };
    document.getElementById('proPageWInput')?.addEventListener('change', applyPageSizeFromInputs);
    document.getElementById('proPageHInput')?.addEventListener('change', applyPageSizeFromInputs);

    document.getElementById('proNudgeInput')?.addEventListener('change', (e) => {
      state.nudgePx = Math.max(1, Number(e.target.value) || 5);
    });

    const bindObjNum = (id, fn) => {
      document.getElementById(id)?.addEventListener('change', (e) => {
        const canvas = getCanvas();
        const active = canvas?.getActiveObject();
        if (!editableObject(active)) {notify('Select an unlocked editable object');return;}
        const n=Number(e.target.value);
        if(!e.target.value.trim()||!Number.isFinite(n)||Math.abs(n)>1000000){notify('Enter a valid property value');syncPropertyBarFromSelection();return;}
        fn(active,n,canvas);
        commitMutation(canvas,active);
      });
    };

    bindObjNum('proObjXInput', (o, v) => o.set('left', fromUnit(v, state.unit)));
    bindObjNum('proObjYInput', (o, v) => o.set('top', fromUnit(v, state.unit)));
    bindObjNum('proObjWInput', (o, v) => {
      const px = Math.max(4, fromUnit(v, state.unit));
      o.set('scaleX', px / Math.max(1,(o.width||0)+(o.strokeWidth||0)));
    });
    bindObjNum('proObjHInput', (o, v) => {
      const px = Math.max(4, fromUnit(v, state.unit));
      o.set('scaleY', px / Math.max(1,(o.height||0)+(o.strokeWidth||0)));
    });
    bindObjNum('proObjAngleInput', (o, v) => o.set('angle', v));
    bindObjNum('proObjStrokeWInput', (o, v) => o.set('strokeWidth', Math.max(0, v)));
    bindObjNum('proObjOpacityInput', (o, v) => o.set('opacity', Math.min(1, Math.max(0, v / 100))));
    bindObjNum('proObjRadiusInput', (o, v) => {
      if (o.type === 'rect') o.set({ rx: Math.max(0, v), ry: Math.max(0, v) });
    });

    document.getElementById('proObjFillInput')?.addEventListener('input', (e) => {
      applyColorToSelection(e.target.value, false);
    });
    document.getElementById('proObjStrokeInput')?.addEventListener('input', (e) => {
      applyColorToSelection(e.target.value, true);
    });

    document.getElementById('proTextFontSelect')?.addEventListener('change', (e) => {
      const canvas = getCanvas();
      const active = canvas?.getActiveObject();
      if (editableObject(active)&&['i-text','text','textbox'].includes(active.type)) {
        active.set('fontFamily', e.target.value);
        commitMutation(canvas,active);
      }
    });
    document.getElementById('proTextSizeInput')?.addEventListener('change', (e) => {
      const canvas = getCanvas();
      const active = canvas?.getActiveObject();
      if (editableObject(active)&&['i-text','text','textbox'].includes(active.type)&&Number.isFinite(Number(e.target.value))) {
        active.set('fontSize', Math.min(4096,Math.max(6, Number(e.target.value) || 24)));
        commitMutation(canvas,active);
      }
    });
    document.getElementById('proTextBoldBtn')?.addEventListener('click', () => toggleTextProp('fontWeight', 'bold', 'normal'));
    document.getElementById('proTextItalicBtn')?.addEventListener('click', () => toggleTextProp('fontStyle', 'italic', 'normal'));
    document.getElementById('proTextUnderBtn')?.addEventListener('click', () => toggleTextProp('underline', true, false));
  }

  // --------------------------------------------------------------------------
  // 4. LEFT GRAPHIC DESIGN TOOLBOX
  // --------------------------------------------------------------------------
  let nodeTarget=null, savedControls=null, draft=null, anchors=[], anchorDrag=false;
  function restoreNodes() {
    if(nodeTarget&&savedControls){nodeTarget.controls=savedControls.controls;nodeTarget.hasBorders=savedControls.borders;nodeTarget.cornerColor=savedControls.color;nodeTarget.setCoords();}
    nodeTarget=null;savedControls=null;
  }
  function activateNodes() {
    const canvas=getCanvas(), target=canvas?.getActiveObject();
    if(state.activeTool!=='shape'||target===nodeTarget)return;
    restoreNodes();
    if(!editableObject(target))return;
    try {
      const controls=window.GomziVectorStudio.nodeControls(target);
      savedControls={controls:target.controls,borders:target.hasBorders,color:target.cornerColor};
      nodeTarget=target;target.controls=controls;target.hasBorders=false;target.cornerColor='#97c448';target.setCoords();
      canvas.requestRenderAll();
    }catch(e){notify(e.message)}
  }
  function removeDraft() {
    const c=getCanvas();if(!draft||!c)return;
    const was=isHistoryLocked;isHistoryLocked=true;
    try{c.remove(draft);}finally{isHistoryLocked=was;}
    draft=null;
  }
  function addDraft(obj) {
    removeDraft();
    const c=getCanvas(),was=isHistoryLocked;isHistoryLocked=true;
    try{draft=obj;obj.set({selectable:false,evented:false,excludeFromExport:true,isTempSelectionRect:true});c.add(obj);}finally{isHistoryLocked=was;}
    c.requestRenderAll();
  }
  const pathCommands=points=>{
    if(!points.length)return [];
    const commands=[['M',points[0].x,points[0].y]];
    for(let i=1;i<points.length;i++){
      const a=points[i-1],b=points[i];
      if(a.dx||a.dy||b.dx||b.dy)commands.push(['C',a.x+a.dx,a.y+a.dy,b.x-b.dx,b.y-b.dy,b.x,b.y]);
      else commands.push(['L',b.x,b.y]);
    }
    return commands;
  };
  function updateBezierDraft() {
    if(anchors.length<2)return;
    addDraft(new fabric.Path(pathCommands(anchors),{fill:null,stroke:'#78a741',strokeWidth:2,strokeUniform:true}));
  }
  function finishBezier(close=false) {
    if(anchors.length<2){notify('Add at least two nodes.');return;}
    const canvas=getCanvas(),path=pathCommands(anchors);
    if(close)path.push(['Z']);
    removeDraft();anchors=[];anchorDrag=false;
    const obj=new fabric.Path(path,{fill:close?state.activeFill:null,stroke:state.activeStroke,strokeWidth:2,strokeUniform:true,name:'Vector curve',assetType:'native_vector'});
    canvas.add(obj);canvas.setActiveObject(obj);setActiveTool('pick');canvas.requestRenderAll();refreshAllProUI();
  }
  function cropArtboard(a,b) {
    const canvas=getCanvas(),{w,h}=getLogicalDims(canvas);
    const x=Math.max(0,Math.floor(Math.min(a.x,b.x))),y=Math.max(0,Math.floor(Math.min(a.y,b.y)));
    const right=Math.min(w,Math.ceil(Math.max(a.x,b.x))),bottom=Math.min(h,Math.ceil(Math.max(a.y,b.y)));
    const cw=right-x,ch=bottom-y;
    if(cw<100||ch<100){notify('Crop must be at least 100 × 100 px.');return;}
    if(canvas.clipPath){notify('Remove the existing page mask before cropping.');return;}
    pushCanvasHistory();
    const was=isHistoryLocked;isHistoryLocked=true;
    try{
      canvas.discardActiveObject();
      for(const o of [...canvas.getObjects(),canvas.backgroundImage,canvas.overlayImage].filter(Boolean)){
        o.set({left:(o.left||0)-x,top:(o.top||0)-y});o.setCoords();
      }
      canvas._physicalWidthMm=(canvas._physicalWidthMm||w*25.4/96)*cw/w;
      canvas._physicalHeightMm=(canvas._physicalHeightMm||h*25.4/96)*ch/h;
      resizeLogicalArtboard(cw,ch);
    }finally{isHistoryLocked=was;}
    pushCanvasHistory();canvas.requestRenderAll();setSaveStatus('unsaved');
    notify('Artboard cropped; original objects remain editable. Undo restores page size.');
  }
  function setActiveTool(toolName) {
    if(toolName!=='shape')restoreNodes();
    if(toolName!=='bezier'){anchors=[];anchorDrag=false;}
    if(toolName!=='crop'&&toolName!=='bezier')removeDraft();
    state.activeTool = toolName;
    document.getElementById('ctxSelectToolBtn')?.classList.toggle('active',toolName==='pick');
    document.getElementById('ctxHandToolBtn')?.classList.toggle('active',toolName==='hand');
    refreshVectorContext();
    document.querySelectorAll('#proToolbox .pro-tool-btn').forEach(b => {
      b.classList.toggle('active', b.getAttribute('data-pro-tool') === toolName);
    });

    const canvas = getCanvas();
    if (!canvas) return;
    canvas.isDrawingMode = (toolName === 'pen');
    if (toolName === 'pen') {
      canvas.freeDrawingBrush = new fabric.PencilBrush(canvas);
      canvas.freeDrawingBrush.color = state.activeStroke || '#142D19';
      canvas.freeDrawingBrush.width = 3;
    }

    const selectable = toolName === 'pick' || toolName === 'shape';
    canvas.selection = selectable;
    canvas.skipTargetFind=['crop','bezier','rect','ellipse','polygon','star','hand','zoom'].includes(toolName);
    if(toolName==='shape')activateNodes();
    if(toolName==='bezier')notify('Click nodes; drag for curve handles. Enter or double-click finishes; Shift+Enter closes.');
    if(toolName==='crop')notify('Drag a page rectangle to crop non-destructively.');
    canvas.defaultCursor = toolName === 'hand' ? 'grab' : (toolName === 'zoom' ? 'zoom-in' : (selectable ? 'default' : 'crosshair'));

    if (toolName === 'smart_ai') {
      openRailDrawer('smartedit');
      notify('Smart AI Text Tool ready — click Grab Text or click any text region');
    }
  }

  function makeStarPoints(spikes, outerR, innerR) {
    const pts = [];
    const step = Math.PI / spikes;
    for (let i = 0; i < 2 * spikes; i++) {
      const r = i % 2 === 0 ? outerR : innerR;
      const angle = i * step - Math.PI / 2;
      pts.push({ x: Math.cos(angle) * r, y: Math.sin(angle) * r });
    }
    return pts;
  }

  function makePolygonPoints(sides, radius) {
    const pts = [];
    for (let i = 0; i < sides; i++) {
      const angle = (i * 2 * Math.PI) / sides - Math.PI / 2;
      pts.push({ x: Math.cos(angle) * radius, y: Math.sin(angle) * radius });
    }
    return pts;
  }

  function insertTextAtCenter(isParagraph, pointer) {
    const canvas = getCanvas();
    if (!canvas) return;
    const { w: logW, h: logH } = getLogicalDims(canvas);
    const x = pointer ? pointer.x : logW / 2 - 80;
    const y = pointer ? pointer.y : logH / 2 - 20;
    const cls = isParagraph ? fabric.Textbox : fabric.IText;
    const obj = new cls(isParagraph ? 'Paragraph text block...' : 'Headline Text', {
      left: x,
      top: y,
      width: isParagraph ? 260 : undefined,
      fontFamily: 'Montserrat',
      fontSize: isParagraph ? 18 : 34,
      fontWeight: isParagraph ? 'normal' : '700',
      fill: '#142D19',
      name: isParagraph ? 'Paragraph Text' : 'Artistic Text',
    });
    canvas.add(obj);
    canvas.setActiveObject(obj);
    canvas.requestRenderAll();
    if (typeof pushCanvasHistory === 'function') pushCanvasHistory();
    setActiveTool('pick');
    refreshAllProUI();
  }

  function bindToolboxCanvasEvents() {
    const canvas = getCanvas();
    if (!canvas) return;

    document.querySelectorAll('#proToolbox .pro-tool-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        setActiveTool(btn.getAttribute('data-pro-tool'));
      });
    });

    canvas.on('mouse:down', (opt) => {
      if(opt.e.button!==undefined&&opt.e.button!==0)return;
      if(opt.e.__gomziViewportPan||canvas.__gomziSpacePan)return;
      const tool = state.activeTool;
      const p = canvas.getPointer(opt.e);

      if(tool==='bezier'){
        const last=anchors.at(-1);
        if(last && Math.hypot(last.x-p.x,last.y-p.y)<2){finishBezier();return;}
        anchors.push({x:p.x,y:p.y,dx:0,dy:0});anchorDrag=true;updateBezierDraft();return;
      }
      if(tool==='crop'){state.drawStart=p;addDraft(new fabric.Rect({left:p.x,top:p.y,width:1,height:1,fill:'rgba(120,170,64,0.15)',stroke:'#78a741',strokeDashArray:[6,4],strokeWidth:1,strokeUniform:true}));return;}
      if (tool === 'hand') {
        state.isPanning = true;
        state.panStart = { x: opt.e.clientX, y: opt.e.clientY };
        return;
      }

      if (tool === 'zoom') {
        const cur = canvas.getZoom() || 1;
        const z=opt.e.altKey?Math.max(.05,cur*.8):Math.min(64,cur*1.25);
        if(window.applyViewportZoomAtPoint)window.applyViewportZoomAtPoint(z,canvas.getPointer(opt.e,true));
        else canvas.zoomToPoint(canvas.getPointer(opt.e,true),z);
        return;
      }

      if (tool === 'eraser') {
        if (!isInternalOverlay(opt.target) && !isInteractionRegion(opt.target)) {
          window.deleteStudioTarget?.(opt.target);
        }
        return;
      }

      if (tool === 'eyedropper') {
        if (opt.target && typeof opt.target.fill === 'string') {
          state.activeFill = opt.target.fill;
          notify(`Sampled color: ${state.activeFill}`);
          refreshStatusBar();
        }
        return;
      }

      if (tool === 'fill') {
        if (editableObject(opt.target)) {
          opt.target.set('fill', state.activeFill);
          commitMutation(canvas,opt.target);
        }
        return;
      }

      if (tool === 'gradient') {
        editGradient(opt.target||canvas.getActiveObject());
        return;
      }

      if (tool === 'text' || tool === 'para_text') {
        insertTextAtCenter(tool === 'para_text', p);
        return;
      }

      if (['rect', 'ellipse', 'polygon', 'star'].includes(tool)) {
        state.isDrawingShape = true;
        state.drawStart = p;
        const common = {
          left: p.x,
          top: p.y,
          fill: state.activeFill || '#788D43',
          stroke: null,
          strokeWidth: 0,
          originX: 'left',
          originY: 'top',
        };
        if (tool === 'rect') {
          state.tempShape = new fabric.Rect({ ...common, width: 2, height: 2, name: 'Rectangle' });
        } else if (tool === 'ellipse') {
          state.tempShape = new fabric.Ellipse({ ...common, rx: 1, ry: 1, name: 'Ellipse' });
        } else if (tool === 'polygon') {
          state.tempShape = new fabric.Polygon(makePolygonPoints(6, 40), { ...common, name: 'Polygon' });
        } else if (tool === 'star') {
          state.tempShape = new fabric.Polygon(makeStarPoints(5, 45, 20), { ...common, name: 'Star' });
        }
        if (state.tempShape) {
          canvas.add(state.tempShape);
          canvas.setActiveObject(state.tempShape);
        }
      }
    });

    canvas.on('mouse:move', (opt) => {
      if(state.activeTool==='bezier'&&anchorDrag&&anchors.length){
        const p=canvas.getPointer(opt.e),a=anchors.at(-1);
        a.dx=p.x-a.x;a.dy=p.y-a.y;updateBezierDraft();return;
      }
      if(state.activeTool==='crop'&&draft&&state.drawStart){
        const p=canvas.getPointer(opt.e),a=state.drawStart;
        draft.set({left:Math.min(a.x,p.x),top:Math.min(a.y,p.y),width:Math.abs(p.x-a.x),height:Math.abs(p.y-a.y)});draft.setCoords();canvas.requestRenderAll();return;
      }
      if (state.isPanning && state.panStart) {
        const dx=opt.e.clientX-state.panStart.x,dy=opt.e.clientY-state.panStart.y;
        if(window.panVectorViewport)window.panVectorViewport(dx,dy);
        else {canvas.relativePan(new fabric.Point(dx,dy));canvas.requestRenderAll();}
        state.panStart={x:opt.e.clientX,y:opt.e.clientY};
        return;
      }
      if (!state.isDrawingShape || !state.tempShape || !state.drawStart) return;
      const p = canvas.getPointer(opt.e);
      const w = Math.abs(p.x - state.drawStart.x);
      const h = Math.abs(p.y - state.drawStart.y);
      const left = Math.min(p.x, state.drawStart.x);
      const top = Math.min(p.y, state.drawStart.y);

      if (state.activeTool === 'rect') {
        state.tempShape.set({ left, top, width: Math.max(4, w), height: Math.max(4, h) });
      } else if (state.activeTool === 'ellipse') {
        state.tempShape.set({ left, top, rx: Math.max(2, w / 2), ry: Math.max(2, h / 2) });
      } else {
        const scale = Math.max(0.25, Math.max(w, h) / 80);
        state.tempShape.set({ left, top, scaleX: scale, scaleY: scale });
      }
      canvas.requestRenderAll();
    });

    canvas.on('mouse:dblclick',()=>{if(state.activeTool==='bezier'&&anchors.length>=2)finishBezier();});
    canvas.on('mouse:up', (opt) => {
      if(state.activeTool==='bezier'){anchorDrag=false;return;}
      if(state.activeTool==='crop'&&draft&&state.drawStart){
        const a=state.drawStart,b=canvas.getPointer(opt.e);removeDraft();state.drawStart=null;setActiveTool('pick');cropArtboard(a,b);return;
      }
      state.isPanning = false;
      if (!state.isDrawingShape) return;
      state.isDrawingShape = false;
      if (state.tempShape) {
        // Click-without-drag fallback gives a crisp default size
        if (state.activeTool === 'rect' && state.tempShape.width < 12) {
          state.tempShape.set({ width: 120, height: 80 });
        } else if (state.activeTool === 'ellipse' && state.tempShape.rx < 8) {
          state.tempShape.set({ rx: 55, ry: 55 });
        }
        state.tempShape.setCoords();
        canvas.setActiveObject(state.tempShape);
        state.tempShape = null;
        commitMutation(canvas,canvas.getActiveObject());
        setActiveTool('pick');
      }
    });
  }

  // --------------------------------------------------------------------------
  // 5. COLOR PALETTES (VERTICAL + BOTTOM HORIZONTAL)
  // --------------------------------------------------------------------------
  function applyColorToSelection(color, isStroke) {
    const val = color === 'none' ? 'transparent' : color;
    if (isStroke) state.activeStroke = val;
    else state.activeFill = val;

    const canvas = getCanvas();
    const active = canvas?.getActiveObject();
    if (active) {
      if(!editableObject(active)){notify('Unlock editable artwork first');return;}
      const apply=obj=>{
        if(['group','activeSelection'].includes(obj.type)){obj.getObjects().forEach(apply);obj.dirty=true;return;}
        if(isStroke){obj.set('stroke',val);if(val!=='transparent'&&!obj.strokeWidth)obj.set('strokeWidth',2);}
        else if(obj.type!=='image')obj.set('fill',val);
      };
      apply(active);
      commitMutation(canvas,active);
    }
    refreshStatusBar();
  }

  function renderColorPalettes() {
    ['proVerticalPalette', 'proBottomPalette'].forEach(containerId => {
      const container = document.getElementById(containerId);
      if (!container) return;
      container.innerHTML = '';
      PALETTE_COLORS.forEach(c => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'pro-swatch' + (c === 'none' ? ' pro-swatch-none' : '');
        if (c !== 'none') btn.style.background = c;
        btn.title = `${c === 'none' ? 'No Fill / Outline' : c} (Click: Fill, Shift+Click: Outline)`;
        btn.setAttribute('data-swatch-color', c);
        btn.addEventListener('click', (e) => applyColorToSelection(c, e.shiftKey));
        btn.addEventListener('contextmenu', (e) => {
          e.preventDefault();
          applyColorToSelection(c, true);
        });
        container.appendChild(btn);
      });
    });
  }

  // --------------------------------------------------------------------------
  // 6. OBJECTS | LAYERS | PAGES INSPECTOR
  // --------------------------------------------------------------------------
  function getObjectLabel(obj, idx) {
    if (['i-text', 'text', 'textbox'].includes(obj.type)) {
      const txt = (obj.text || '').trim().replace(/\s+/g, ' ');
      const prefix = obj.name || 'Text';
      return txt ? `${prefix}: ${txt.slice(0, 20)}` : prefix;
    }
    if (obj.name) return obj.name;
    if (obj.type === 'group') return `Group (${obj.getObjects ? obj.getObjects().length : 0})`;
    if (obj.type === 'image') return obj.isLockedArtwork ? 'Original Artwork (Locked)' : 'Bitmap Image';
    return `${obj.type || 'Object'} #${idx + 1}`;
  }

  function renderInspectorTree() {
    const treeEl = document.getElementById('proInspTree');
    if (!treeEl) return;
    const canvas = getCanvas();
    const query = (document.getElementById('proInspSearchInput')?.value || '').trim().toLowerCase();

    if (state.inspectorTab === 'pages') {
      treeEl.innerHTML = '';
      state.pages.forEach((pg, idx) => {
        if (query && !pg.name.toLowerCase().includes(query)) return;
        const row = document.createElement('div');
        row.className = 'pro-tree-row' + (idx === state.currentPageIdx ? ' selected' : '');
        const name=document.createElement('span');name.className='pro-tree-name';name.textContent='📄 '+pg.name;row.append(name);
        row.addEventListener('click', () => switchToPage(idx));
        treeEl.appendChild(row);
      });
      return;
    }

    if (!canvas) {
      treeEl.innerHTML = '<div style="padding:8px;color:#7F897E;font-size:11px;">Canvas initializing...</div>';
      return;
    }

    const allObjs = canvas.getObjects().filter(o => !isInternalOverlay(o));
    const printableObjs = allObjs.filter(o => !isInteractionRegion(o)).slice().reverse();
    const regionObjs = allObjs.filter(o => isInteractionRegion(o));
    const active = canvas.getActiveObject();

    if (!printableObjs.length && !regionObjs.length) {
      treeEl.innerHTML = '<div style="padding:8px;color:#7F897E;font-size:11px;">No objects on current page.</div>';
      return;
    }

    treeEl.innerHTML = '';
    const renderNode = (obj, depth, idx) => {
      const label = getObjectLabel(obj, idx);
      const matches=o=>getObjectLabel(o,0).toLowerCase().includes(query)||(o.type==='group'&&o.getObjects().some(matches));
      if(query&&!matches(obj))return;

      const row = document.createElement('div');
      row.className = 'pro-tree-row' + (active === obj ? ' selected' : '');
      row.style.paddingLeft = `${6 + depth * 12}px`;

      const nameSpan = document.createElement('span');
      nameSpan.className = 'pro-tree-name';
      nameSpan.textContent = label;
      nameSpan.addEventListener('click', () => {
        if (obj.selectable !== false) {
          let owner=obj;while(owner.group&&owner.group.type!=='activeSelection')owner=owner.group;
          canvas.setActiveObject(owner);
          canvas.requestRenderAll();
        }
      });

      const eyeBtn = document.createElement('button');
      eyeBtn.type = 'button';
      eyeBtn.className = 'pro-tree-act';
      eyeBtn.title = 'Show / Hide';
      eyeBtn.textContent = obj.visible === false ? '🚫' : '👁';
      eyeBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        obj.set('visible', obj.visible === false);
        for(let parent=obj.group;parent;parent=parent.group)parent.dirty=true;
        commitMutation(canvas,obj);
      });

      const lockBtn = document.createElement('button');
      lockBtn.type = 'button';
      lockBtn.className = 'pro-tree-act';
      lockBtn.title = 'Lock / Unlock';
      const locked = !!obj.lockMovementX;
      lockBtn.textContent = locked ? '🔒' : '🔓';
      lockBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const next = !locked;
        if(!next&&(obj.isLockedArtwork||(typeof isProtectedStudioArtwork==='function'&&isProtectedStudioArtwork(obj)))){notify('Original artwork stays protected');return;}
        obj.set({ lockMovementX: next, lockMovementY: next, lockScalingX: next, lockScalingY: next, lockRotation: next });
        commitMutation(canvas,obj);
      });

      row.appendChild(nameSpan);
      // Nested children cannot safely become Fabric's active top-level object.
      // Allow editing the actual text in place without ungrouping or moving siblings.
      if(obj.pdfSourceText||['i-text','text','textbox'].includes(obj.type)){
        const edit=document.createElement('button');edit.type='button';edit.className='pro-tree-act';
        edit.title='Edit text';edit.setAttribute('aria-label','Edit text '+label);edit.textContent='✎';
        const editText=()=>{
          if(obj.pdfSourceText){if(typeof editPdfSourceText==='function')editPdfSourceText(obj);return;}
          if(!editableObject(obj)){notify('Unlock text before editing');return;}
          for(let parent=obj.group;parent;parent=parent.group)if(parent.lockMovementX||parent.locked){notify('Unlock parent group before editing');return;}
          const next=prompt('Edit text',obj.text);if(next===null||next===obj.text)return;
          if(typeof pushCanvasHistory==='function')pushCanvasHistory();
          obj.set('text',next);obj.initDimensions?.();obj.setCoords();
          for(let parent=obj.group;parent;parent=parent.group){parent.dirty=true;parent.objectCaching=false;}
          commitMutation(canvas,obj);
        };
        edit.onclick=e=>{e.stopPropagation();editText();};
        nameSpan.addEventListener('dblclick',editText);
        row.appendChild(edit);
      }
      row.appendChild(eyeBtn);
      row.appendChild(lockBtn);
      treeEl.appendChild(row);

      if (obj.type === 'group' && typeof obj.getObjects === 'function') {
        obj.getObjects().slice().reverse().forEach((child, cIdx) => renderNode(child, depth + 1, cIdx));
      }
    };

    printableObjs.forEach((obj, i) => renderNode(obj, 0, i));

    if (regionObjs.length) {
      const regRow = document.createElement('div');
      regRow.className = 'pro-tree-row';
      regRow.style.color = '#5A6459';
      regRow.innerHTML = `<span class="pro-tree-name">🔍 Detected Text Regions (${regionObjs.length} · Non-printing)</span>`;
      regRow.addEventListener('click', () => {
        if (typeof activateSmartTextEditMode === 'function') activateSmartTextEditMode(true);
      });
      treeEl.appendChild(regRow);
    }
  }

  function bindInspectorControls() {
    document.querySelectorAll('#proInspectorBox .pro-insp-tab').forEach(tab => {
      tab.addEventListener('click', () => {
        state.inspectorTab = tab.getAttribute('data-insp-tab');
        document.querySelectorAll('#proInspectorBox .pro-insp-tab').forEach(t => {
          t.classList.toggle('active', t === tab);
        });
        renderInspectorTree();
      });
    });
    document.getElementById('proInspSearchInput')?.addEventListener('input', renderInspectorTree);
    document.getElementById('proInspectorCollapseBtn')?.addEventListener('click', () => {
      const box = document.getElementById('proInspectorBox');
      if (!box) return;
      box.classList.toggle('collapsed');
      const btn = document.getElementById('proInspectorCollapseBtn');
      if (btn) btn.textContent = box.classList.contains('collapsed') ? '▸' : '▾';
      if (typeof resizeThreeViewport === 'function') {
        setTimeout(resizeThreeViewport, 80);
      }
    });
  }

  // --------------------------------------------------------------------------
  // 7. MULTI-PAGE NAVIGATION
  // --------------------------------------------------------------------------
  let pageBusy=false;
  function pageSnapshot(canvas) {
    const json=window.serializeCanvasCanonical(canvas);
    json.objects=json.objects.filter(o=>o.assetType==="original_reference"||!o.excludeFromExport&&!o.isGuideLine&&!o.isTempOcrBox&&!o.isTempSelectionRect);
    return {json, geometry:{width:canvas._logicalWidth||1536,height:canvas._logicalHeight||512,
      physicalWidthMm:canvas._physicalWidthMm||160,physicalHeightMm:canvas._physicalHeightMm||65,
      vectorSource:canvas._vectorSource||null,artifactId:canvas._artifactId||null,
      referenceUrl:canvas._originalReferenceUrl||null}};
  }
  function saveCurrentPageSnapshot() {
    const canvas=getCanvas(),page=state.pages[state.currentPageIdx];
    if(canvas&&page&&!pageBusy)Object.assign(page,pageSnapshot(canvas));
  }
  function serializePages(){
    saveCurrentPageSnapshot();
    return {version:1,active:state.currentPageIdx,pages:state.pages.map(p=>({name:p.name,json:p.json,geometry:p.geometry}))};
  }
  function resetPages(payload){
    // Old projects hold only the active page. Preserve compatibility.
    const pages=payload?.version===1&&Array.isArray(payload.pages)&&payload.pages.length>=1&&payload.pages.length<=30
      ? payload.pages.map((p,i)=>({name:String(p.name||'Page '+(i+1)),json:p.json,geometry:p.geometry})) : [{name:'Page 1',json:null}];
    state.pages=pages;state.currentPageIdx=Math.max(0,Math.min(pages.length-1,Number.isInteger(payload?.active)?payload.active:0));
    pageBusy=false;saveCurrentPageSnapshot();renderPageNavTabs();
  }
  async function _applyPageToCanvas(idx,afterCommit){
    const c=getCanvas();if(!c||pageBusy||idx<0||idx>=state.pages.length)return false;
    const target=state.pages[idx],sourceDoc=c._activeDocId,revision=historyIndex;
    const json=target.json||{objects:[],background:'#FFFFFF'},g=target.geometry||{width:1536,height:512,physicalWidthMm:160,physicalHeightMm:65};
    if(!Array.isArray(json.objects)||json.objects.length>10000||![g.width,g.height,g.physicalWidthMm,g.physicalHeightMm].every(x=>Number.isFinite(x)&&x>0)||g.width>8192||g.height>8192||g.width*g.height>16000000){notify('Invalid or oversized page; existing page kept.');return false;}
    pageBusy=true;let stage;
    try{
      if(typeof loadPdfSourceFonts==='function')await loadPdfSourceFonts(g.vectorSource);
      stage=new fabric.StaticCanvas(null,{width:1,height:1,renderOnAddRemove:false});
      await new Promise((resolve,reject)=>{
        const timer=setTimeout(()=>reject(Error('Page loading timed out.')),20000);
        stage.loadFromJSON(json,()=>{clearTimeout(timer);resolve();});
      });
      if(stage.getObjects().length!==json.objects.length)throw Error('Some page objects could not load.');
      if(c!==getCanvas()||c._activeDocId!==sourceDoc||revision!==historyIndex)throw Error('Document changed while loading page.');
      const objects=stage.getObjects().slice(),background=stage.backgroundColor,bg=stage.backgroundImage,overlay=stage.overlayImage,overlayColor=stage.overlayColor,clip=stage.clipPath;
      stage.remove(...objects);stage.backgroundImage=null;stage.overlayImage=null;stage.clipPath=null;
      const was=isHistoryLocked;isHistoryLocked=true;
      try{
        c.discardActiveObject();c.clear();c.backgroundColor=background||'#fff';c.backgroundImage=bg;c.overlayImage=overlay;c.overlayColor=overlayColor;c.clipPath=clip;
        c._physicalWidthMm=g.physicalWidthMm;c._physicalHeightMm=g.physicalHeightMm;
        c._vectorSource=g.vectorSource||null;c._artifactId=g.artifactId||null;c._originalReferenceUrl=g.referenceUrl||null;
        c._ocrRegions=[];c._ocrLogInfo=null;c._lastFidelity=null;c._activeCdrDocId=null;c._activeDocId='page_'+Date.now();
        window._activeLabelDocRev=(window._activeLabelDocRev||0)+1;
        resizeLogicalArtboard(g.width,g.height);objects.forEach(o=>c.add(o));
        brandLogoObject=objects.find(o=>o.isBrandLogo)||null;state.currentPageIdx=idx;
        if(afterCommit)afterCommit();
        canvasHistory=[];historyIndex=-1;
      }finally{isHistoryLocked=was;}
      pushCanvasHistory();updateUndoRedoBtnState();c.requestRenderAll();refreshLayersList();fitCanvasToStage();
      if(typeof updateOcrStatusStrip==='function')updateOcrStatusStrip();
      if(typeof updateThreeLabelTextureFromCanvas==='function')updateThreeLabelTextureFromCanvas(true);
      refreshAllProUI();setSaveStatus('unsaved');
      return true;
    }catch(e){notify(e.message);return false;}
    finally{if(stage)stage.dispose();pageBusy=false;renderPageNavTabs();}
  }
  async function switchToPage(idx) {
    if(pageBusy||idx===state.currentPageIdx||idx<0||idx>=state.pages.length)return false;
    saveCurrentPageSnapshot();return _applyPageToCanvas(idx);
  }
  async function addPage(duplicate) {
    if(pageBusy||state.pages.length>=30)return notify('Maximum 30 pages, or wait for the current page.');
    saveCurrentPageSnapshot();
    const cur=state.pages[state.currentPageIdx],newIdx=state.pages.length;
    const next=duplicate?JSON.parse(JSON.stringify(cur)):{json:null,geometry:{...cur.geometry,vectorSource:null,artifactId:null,referenceUrl:null}};
    next.name='Page '+(newIdx+1);state.pages.push(next);
    if(!await _applyPageToCanvas(newIdx)){state.pages.pop();renderPageNavTabs();}
  }
  async function deleteCurrentPage() {
    if(pageBusy||state.pages.length<=1)return notify('Cannot delete the only page.');
    if(!window.confirm('Delete this page from the current project?'))return;
    const old=state.currentPageIdx,next=old===0?1:old-1;
    saveCurrentPageSnapshot();
    await _applyPageToCanvas(next,()=>{state.pages.splice(old,1);state.currentPageIdx=next>old?next-1:next;});
  }
  function renderPageNavTabs() {
    const tabs=document.getElementById('proPageTabs'),counter=document.getElementById('proPageCounterLabel'),sel=document.getElementById('artboardSelector');
    if(tabs)tabs.replaceChildren();if(sel)sel.replaceChildren();
    state.pages.forEach((pg,idx)=>{
      if(tabs){const btn=document.createElement('button');btn.type='button';btn.className='pro-page-tab'+(idx===state.currentPageIdx?' active':'');
        btn.textContent=pg.name;btn.disabled=pageBusy;btn.setAttribute('data-page-idx',String(idx));btn.onclick=()=>switchToPage(idx);tabs.append(btn);}
      if(sel){const opt=document.createElement('option');opt.value=String(idx);opt.textContent=pg.name;sel.append(opt);}
    });
    if(sel){sel.value=String(state.currentPageIdx);sel.disabled=pageBusy;}
    if(counter)counter.textContent=(state.currentPageIdx+1)+' of '+state.pages.length;
  }

  function bindPageNavControls() {
    document.getElementById('proPageFirstBtn')?.addEventListener('click', () => switchToPage(0));
    document.getElementById('proPagePrevBtn')?.addEventListener('click', () => switchToPage(state.currentPageIdx - 1));
    document.getElementById('proPageNextBtn')?.addEventListener('click', () => switchToPage(state.currentPageIdx + 1));
    document.getElementById('proPageLastBtn')?.addEventListener('click', () => switchToPage(state.pages.length - 1));
    document.getElementById('proPageAddBtn')?.addEventListener('click', () => addPage(false));
    document.getElementById('proPageDupBtn')?.addEventListener('click', () => addPage(true));
    document.getElementById('proPageDelBtn')?.addEventListener('click', deleteCurrentPage);
  }

  // --------------------------------------------------------------------------
  // 8. LIVE DOCUMENT STATUS BAR
  // --------------------------------------------------------------------------
  function refreshStatusBar() {
    const canvas = getCanvas();
    const docInput = document.getElementById('canvaDocTitleInput');
    const docName = docInput ? docInput.value.trim() || 'Untitled Design' : 'Untitled Design';
    const setText = (id, v) => {
      const el = document.getElementById(id);
      if (el) el.textContent = v;
    };

    setText('proStatDoc', docName);
    setText('proDocTabTitle', docName);

    if (!canvas) return;
    const { w: wPx, h: hPx } = getLogicalDims(canvas);
    setText('proStatSize', `${toUnit(wPx, state.unit)} x ${toUnit(hPx, state.unit)} ${state.unit}`);

    const rawObjs = canvas.getObjects();
    const regionCount = rawObjs.filter(o => isInteractionRegion(o) && o.visible !== false).length;
    const allObjs = rawObjs.filter(o => !isInternalOverlay(o));
    const objs = allObjs.filter(o => !isInteractionRegion(o));
    let texts = 0;
    let curves = 0;
    let groups = 0;
    objs.forEach(o => {
      if (['i-text', 'text', 'textbox'].includes(o.type)) texts++;
      else if (o.type === 'group') groups++;
      else if (['path', 'polygon', 'polyline', 'rect', 'circle', 'ellipse', 'line'].includes(o.type)) curves++;
    });

    setText('proStatVectorSource',canvas._vectorSource?.kind||'Design');
    setText('proStatObjects', String(objs.length));
    setText('proStatTexts', String(texts));
    setText('proStatCurves', String(curves));
    setText('proStatGroups', String(groups));
    setText('proStatRegions', String(regionCount));

    const active = canvas.getActiveObject();
    const fill = active && typeof active.fill === 'string' ? active.fill : state.activeFill;
    const stroke = active && typeof active.stroke === 'string' ? active.stroke : state.activeStroke;
    const strokeW = active ? (active.strokeWidth || 0) : 0;

    const fillSw = document.getElementById('proStatFillSwatch');
    const strokeSw = document.getElementById('proStatStrokeSwatch');
    if (fillSw) fillSw.style.background = fill === 'transparent' ? 'transparent' : fill;
    if (strokeSw) strokeSw.style.background = stroke === 'transparent' ? 'transparent' : stroke;
    setText('proStatFillHex', fill === 'transparent' ? 'None' : String(fill).slice(0, 12));
    setText('proStatStrokeInfo', `${strokeW}px`);

    const saveText = document.getElementById('topSaveStatusText')?.textContent;
    if (saveText) setText('proStatSaveStatus', saveText);
  }
  window.updateProStatusBar = refreshStatusBar;

  function bindVectorRibbon() {
    const tabs=Array.from(document.querySelectorAll('[data-vector-ribbon-tab]'));
    function select(tab) {
      for(const btn of tabs){
        const active=btn===tab;
        btn.setAttribute('aria-selected',String(active));btn.tabIndex=active?0:-1;
        const panel=document.getElementById(btn.getAttribute('aria-controls'));
        if(panel)panel.hidden=!active;
      }
    }
    tabs.forEach((tab,i)=>{
      tab.addEventListener('click',()=>select(tab));
      tab.addEventListener('keydown',e=>{
        if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
        e.preventDefault();
        const next=e.key==='Home'?0:e.key==='End'?tabs.length-1:(i+(e.key==='ArrowRight'?1:tabs.length-1))%tabs.length;
        select(tabs[next]);tabs[next].focus();
      });
    });
    if(tabs.length)select(tabs[0]);
  }

  function refreshVectorContext() {
    const c=getCanvas(),el=document.getElementById('vectorSelectionStatus'),tag=document.getElementById('proEngineModeTag');
    const missing=[!c&&'canvas',!window.GomziVectorOps&&'vector operations',!window.GomziVectorStudio&&'SVG engine',!window.GomziVectorWorkspace&&'workspace geometry',typeof runTraceSelectedImage!=='function'&&'AI trace'].filter(Boolean);
    const ready=missing.length===0;
    if(tag){tag.textContent='Design Studio V7 · '+(ready?'Ready':'Engine unavailable');tag.title=ready?'Verified loaded modules':('Missing: '+missing.join(', '));}
    const dock=document.getElementById('vectorDockSelection');
    if(dock){const selected=c?.getActiveObjects?.()||[];dock.textContent=selected.length?selected.length+' selected':'No selection';}
    if(!el)return;
    if(!ready){el.textContent='Missing: '+missing.join(', ')+'. Verify the project startup and reload.';return;}
    const objects=c.getActiveObjects().filter(o=>!isInternalOverlay(o)),count=objects.length;
    const drawing=state.activeTool==='pick'?'Pick / select':state.activeTool;
    const locked=objects.some(o=>o.locked||o.isLockedArtwork||o.isProtectedBrandLogo||o.lockMovementX||o.lockMovementY);
    el.textContent=drawing+' · '+(count?count+' selected'+(locked?' · Unlock artwork to edit':''):'No selection')+
      (state.activeTool==='bezier'?' · Enter to finish, Shift+Enter to close':state.activeTool==='shape'?' · Select a path or polygon':'');
    document.querySelectorAll('#drawerVector [data-pro-cmd^="draw_"], #vectorCommandRibbon [data-pro-cmd^="draw_"]').forEach(btn=>btn.setAttribute('aria-pressed',String(btn.dataset.proCmd.slice(5)===state.activeTool)));
  }

  function refreshAllProUI() {
    syncPropertyBarFromSelection();
    renderInspectorTree();
    refreshStatusBar();
    renderPageNavTabs();
    refreshVectorContext();
  }

  // --------------------------------------------------------------------------
  // 9. KEYBOARD SHORTCUTS (Safe when typing in inputs or IText editing)
  // --------------------------------------------------------------------------
  function initKeyboardShortcuts() {
    document.addEventListener('keydown', (e) => {
      if (document.body.dataset.activeView && document.body.dataset.activeView !== 'studio') return;
      if (e.defaultPrevented || e.isComposing) return;
      const tag = (document.activeElement?.tagName || '').toLowerCase();
      if (['input', 'textarea', 'select'].includes(tag) || document.activeElement?.isContentEditable) {
        return;
      }
      const canvas = getCanvas();
      const active = canvas?.getActiveObject();
      if (active && active.isEditing) return;

      const ctrl = e.ctrlKey || e.metaKey;
      const key = e.key.toLowerCase();

      // Core handles Undo, Redo, Save, Delete and Backspace once at window level.
      if (ctrl && key === 'c') { e.preventDefault(); executeProCommand('copy'); }
      else if (ctrl && key === 'v') { e.preventDefault(); executeProCommand('paste'); }
      else if (ctrl && key === 'x') { e.preventDefault(); executeProCommand('cut'); }
      else if (ctrl && key === 'd') { e.preventDefault(); executeProCommand('duplicate'); }
      else if (ctrl && key === 'g') { e.preventDefault(); executeProCommand('group'); }
      else if (ctrl && key === 'u') { e.preventDefault(); executeProCommand('ungroup'); }
      else if (ctrl && key === 'a') { e.preventDefault(); executeProCommand('select_all'); }
      else if (state.activeTool==='bezier'&&e.key==='Enter'){e.preventDefault();finishBezier(e.shiftKey);}
      else if (e.key === 'Escape') {
        window.setVectorFocusMode(false);
        setActiveTool('pick');
        if (canvas) { canvas.discardActiveObject(); canvas.requestRenderAll(); }
      }
      else if (e.key === 'F4') { e.preventDefault(); executeProCommand('zoom_fit'); }
      else if (e.key === 'F6') { e.preventDefault(); setActiveTool('rect'); }
      else if (e.key === 'F7') { e.preventDefault(); setActiveTool('ellipse'); }
      else if (e.key === 'F8') { e.preventDefault(); setActiveTool('text'); }
      else if (active && ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(e.key)) {
        e.preventDefault();
        if(!editableObject(active))return;
        const step = e.shiftKey ? state.nudgePx * 4 : state.nudgePx;
        if (e.key === 'ArrowLeft') active.set('left', (active.left || 0) - step);
        if (e.key === 'ArrowRight') active.set('left', (active.left || 0) + step);
        if (e.key === 'ArrowUp') active.set('top', (active.top || 0) - step);
        if (e.key === 'ArrowDown') active.set('top', (active.top || 0) + step);
        commitMutation(canvas,active);
      }
    });
  }

  // --------------------------------------------------------------------------
  // 10. BOOTSTRAP
  // --------------------------------------------------------------------------
  function attachCanvasObservers() {
    const canvas = getCanvas();
    if (!canvas) {
      setTimeout(attachCanvasObservers, 150);
      return;
    }
    bindToolboxCanvasEvents();
    ['selection:created','selection:updated','selection:cleared'].forEach(ev=>canvas.on(ev,activateNodes));
    ['selection:created', 'selection:updated', 'selection:cleared', 'object:added', 'object:removed', 'object:modified'].forEach(ev => {
      canvas.on(ev, refreshAllProUI);
    });
    if (window.lucide && typeof window.lucide.createIcons === 'function') {
      window.lucide.createIcons();
    }
    refreshAllProUI();
  }

  window.initGomziProV2 = function () {
    if (state.initialized) return;
    state.initialized = true;
    initMenuBar();
    bindVectorRibbon();
    renderPageNavTabs();
    bindPropertyBarInputs();
    renderColorPalettes();
    bindInspectorControls();
    bindPageNavControls();
    initKeyboardShortcuts();
    document.getElementById('canvaDocTitleInput')?.addEventListener('input', refreshStatusBar);
    attachCanvasObservers();
  };

  window.gomziProV2 = {
    executeCommand: executeProCommand,
    alignSelection,
    setActiveTool,
    refreshAll: refreshAllProUI,
    serializePages, resetPages, switchToPage, addPage,
    getState: () => state,
  };
})();
