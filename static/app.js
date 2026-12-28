const state = {
  visuals: [],
  sheet: null,
  photo: null,
  processed: null,
  view: 'after',
  protectionDrawn: false,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

const elements = {
  uploadZone: $('#upload-zone'),
  photoInput: $('#photo-input'),
  bankDropzone: $('#bank-dropzone'),
  bankInput: $('#bank-input'),
  bank: $('#visual-bank'),
  workspace: $('#photo-workspace'),
  photoPreview: $('#photo-preview'),
  photoPreviewStage: $('#photo-preview-stage'),
  photoPreviewMeta: $('#photo-preview-meta'),
  photoPreviewHelp: $('#photo-preview-help'),
  photoOriginalMeta: $('#photo-original-meta'),
  photoStatus: $('#photo-status'),
  uploadStatus: $('#upload-status'),
  error: $('#app-error'),
  width: $('#width-cm'),
  spacing: $('#spacing-mm'),
  margin: $('#margin-mm'),
  rotation: $('#allow-rotation'),
  compute: $('#compute-button'),
  preview: $('#sheet-preview'),
  placeholder: $('#preview-placeholder'),
  stats: $('#sheet-stats'),
  whiteLink: $('#white-link'),
  exportLink: $('#export-link'),
};

function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

function formatBytes(bytes) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} Ko`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} Mo`;
}

function showError(message) {
  elements.error.textContent = message;
  elements.error.hidden = false;
}

function clearError() {
  elements.error.hidden = true;
  elements.error.textContent = '';
}

function setPhotoStatus(message) {
  elements.photoStatus.textContent = message;
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) throw new Error(data?.error || `Erreur serveur (${response.status}).`);
  return data;
}

function jsonOptions(payload) {
  return {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  };
}

function numberValue(selector) {
  return Number($(selector).value);
}

function enhanceSettings() {
  return Object.fromEntries($$('.enhance').map((input) => [input.dataset.key, Number(input.value)]));
}

function protectionMask() {
  if (!state.protectionDrawn) return null;
  return $( '#protection-canvas' ).toDataURL('image/png').split(',')[1];
}

function photoPayload() {
  return {
    cloud_storage_path: state.photo.cloud_storage_path,
    widthCm: numberValue('#print-width'),
    textileColor: $('#textile-color').value,
    removeBg: $('#remove-bg').checked,
    bgTolerance: numberValue('#bg-tolerance'),
    enhance: enhanceSettings(),
    halftone: {
      lpi: numberValue('#lpi'),
      angle: numberValue('#halftone-angle'),
      intensity: numberValue('#halftone-intensity'),
      minDotMm: numberValue('#min-dot-mm'),
      minDotAction: $('#min-dot-action').value,
      edgeFade: {
        enabled: $('#edge-enabled').checked,
        widthPercent: numberValue('#edge-width'),
        left: $('#edge-left').checked,
        right: $('#edge-right').checked,
        top: $('#edge-top').checked,
        bottom: $('#edge-bottom').checked,
      },
      transparency: {
        enabled: $('#transparency-enabled').checked,
        cutoffPercent: numberValue('#transparency-cutoff'),
        gamma: numberValue('#transparency-gamma'),
        whiteMatteStrength: numberValue('#transparency-matte'),
      },
      textileKnockout: {
        enabled: $('#knockout-enabled').checked,
        strength: numberValue('#knockout-strength'),
        tolerancePercent: numberValue('#knockout-tolerance'),
      },
    },
    whiteRetractMm: numberValue('#white-retract'),
    protectionMaskBase64: protectionMask(),
  };
}

function updateFinalDimensions() {
  if (!state.photo) return;
  const widthCm = numberValue('#print-width');
  const widthPx = Math.round(widthCm / 2.54 * 300);
  const heightPx = Math.round(widthPx * state.photo.height / state.photo.width);
  $('#final-dimensions').textContent = `Dimensions finales : ${widthPx} × ${heightPx} px à 300 DPI`;
}

function invalidateProcessed() {
  state.processed = null;
  $('#photo-export-results').hidden = true;
  if (state.photo) {
    elements.photoPreview.src = state.photo.previewUrl;
    elements.photoPreviewMeta.textContent = 'Image source — générez un aperçu dans Tramer.';
  }
  updateFinalDimensions();
}

function setPhoto(photo) {
  state.photo = photo;
  state.processed = null;
  state.view = 'after';
  state.protectionDrawn = false;
  const protectionCanvas = $('#protection-canvas');
  protectionCanvas.getContext('2d').clearRect(0, 0, protectionCanvas.width, protectionCanvas.height);
  $('#photo-export-results').hidden = true;
  elements.workspace.hidden = false;
  elements.photoOriginalMeta.textContent = `Original : ${photo.width} × ${photo.height} px · ${photo.name}`;
  elements.photoPreview.src = photo.previewUrl;
  elements.photoPreviewMeta.textContent = 'Image source — générez un aperçu dans Tramer.';
  elements.photoPreviewHelp.textContent = 'Le damier et les surbrillances de contrôle ne sont pas exportés.';
  elements.photoPreviewStage.style.backgroundColor = $('#textile-color').value;
  elements.photoPreviewStage.classList.remove('checkerboard');
  updateFinalDimensions();
  setPhotoStatus('Photo importée avec succès');
  $('#photo-workspace').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

async function uploadPhoto(file) {
  if (!file) return;
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
    showError('Format non supporté. Utilisez JPG, PNG ou WebP.');
    return;
  }
  if (file.size > 50 * 1024 * 1024) {
    showError('Fichier trop volumineux (max 50 Mo).');
    return;
  }
  const form = new FormData();
  form.append('photo', file);
  clearError();
  setPhotoStatus('Import en cours…');
  try {
    const photo = await api('/api/photos', { method: 'POST', body: form });
    setPhoto(photo);
  } catch (error) {
    showError(error.message);
    setPhotoStatus('');
  } finally {
    elements.photoInput.value = '';
  }
}

function selectView(view) {
  state.view = view;
  $$('[data-view]').forEach((button) => button.classList.toggle('active', button.dataset.view === view));
  if (!state.photo) return;
  if (!state.processed) {
    elements.photoPreview.src = state.photo.previewUrl;
    elements.photoPreviewMeta.textContent = 'Image source — générez un aperçu dans Tramer.';
    return;
  }
  const url = `/api/processed/${state.processed.id}/view/${view}`;
  elements.photoPreview.src = url;
  elements.photoPreviewMeta.textContent = `Calcul à 300 DPI · ${state.processed.widthPx} × ${state.processed.heightPx} px`;
  const descriptions = {
    after: 'Simulation sur le textile choisi. Validez les couleurs par un essai imprimé.',
    transparent: 'Damier = aucune encre couleur ni sous-couche blanche. Le damier ne sera pas exporté.',
    removed: `Magenta = pixels supprimés par le traitement (${state.processed.removedPercent} %).`,
    comparison: 'Avant à gauche, résultat imprimable à droite.',
    white: 'Noir = encre blanche de sous-couche ; blanc = aucune encre blanche.',
  };
  elements.photoPreviewHelp.textContent = descriptions[view] || descriptions.after;
  elements.photoPreviewStage.style.backgroundColor = view === 'transparent' ? '#e2e8f0' : $('#textile-color').value;
  elements.photoPreviewStage.classList.toggle('checkerboard', view === 'transparent');
}

async function generatePreview() {
  if (!state.photo) return;
  const button = $('#generate-preview');
  button.disabled = true;
  clearError();
  setPhotoStatus('Génération de l’aperçu…');
  try {
    const result = await api('/api/process/preview', jsonOptions(photoPayload()));
    state.processed = result;
    selectView(state.view);
    setPhotoStatus('Aperçu généré');
  } catch (error) {
    showError(error.message);
    setPhotoStatus('');
  } finally {
    button.disabled = false;
  }
}

async function exportPhoto() {
  if (!state.photo) return;
  const button = $('#export-photo');
  button.disabled = true;
  clearError();
  setPhotoStatus('Export en cours…');
  try {
    const payload = { ...photoPayload(), generateTestSheet: $('#generate-test-sheet').checked };
    const result = await api('/api/process/export', jsonOptions(payload));
    state.processed = result;
    $('#photo-export-results').hidden = false;
    $('#photo-export-stats').textContent = `${result.widthPx} × ${result.heightPx} px · 300 DPI · surface imprimée ${result.coveragePercent} %`;
    $('#color-download').href = result.colorUrl;
    $('#white-download').href = result.whiteUrl;
    $('#test-sheet-download').href = result.testSheetUrl || '#';
    $('#test-sheet-download').hidden = !result.testSheetUrl;
    $('#add-to-bank').hidden = !result.colorCloudStoragePath;
    selectView(state.view);
    setPhotoStatus('Export terminé !');
  } catch (error) {
    showError(error.message);
    setPhotoStatus('');
  } finally {
    button.disabled = false;
  }
}

async function addProcessedToBank() {
  if (!state.processed?.colorCloudStoragePath) return;
  try {
    const visual = await api(`/api/processed/${state.processed.id}/bank`, { method: 'POST' });
    visual.selected = true;
    visual.copies = 1;
    state.visuals.push(visual);
    renderBank();
    setPhotoStatus('Photo tramée ajoutée à la banque.');
    $('#planche-dtf').scrollIntoView({ behavior: 'smooth' });
  } catch (error) {
    showError(error.message);
  }
}

function whiteFields(visual) {
  if (visual.white_mode === 'none') return '';
  return `
    <label>Retrait du blanc (mm)<input class="retract-mm" type="number" min="0" max="1" step="0.01" value="${visual.retract_mm ?? 0.1}"></label>
    ${visual.white_mode === 'whites' ? `<label>Seuil du blanc<input class="white-threshold" type="number" min="150" max="255" value="${visual.white_threshold ?? 230}"></label>` : ''}
  `;
}

function renderBank() {
  elements.bank.replaceChildren();
  if (state.visuals.length === 0) {
    const empty = document.createElement('p');
    empty.className = 'empty';
    empty.textContent = 'Aucun visuel importé pour le moment.';
    elements.bank.append(empty);
    return;
  }
  for (const visual of state.visuals) {
    const card = document.createElement('article');
    card.className = 'visual-card';
    const width = visual.width_cm ?? (visual.width_px / 300 * 2.54).toFixed(2);
    card.innerHTML = `
      <img src="${escapeHtml(visual.thumbnail_url)}" alt="${escapeHtml(visual.name)}" loading="lazy">
      <div class="visual-info">
        <strong title="${escapeHtml(visual.name)}">${escapeHtml(visual.name)}</strong>
        <span>${visual.width_px} × ${visual.height_px} px · ${formatBytes(visual.size_bytes)}</span>
        <label><input type="checkbox" class="select-visual" ${visual.selected ? 'checked' : ''}> Placer sur la planche</label>
        <label>Largeur (cm) <input class="visual-width" type="number" min="0.1" max="200" step="0.1" value="${width}" ${visual.locked_size ? 'disabled' : ''}></label>
        <label>Quantité <input class="copies" type="number" min="1" max="200" value="${visual.copies || 1}"></label>
        <label>Blanc pour ce visuel
          <select class="white-mode">
            <option value="none" ${visual.white_mode === 'none' ? 'selected' : ''}>Quadri seule — sans spot_1</option>
            <option value="full" ${visual.white_mode === 'full' ? 'selected' : ''}>spot_1 — sous tout le visuel</option>
            <option value="whites" ${visual.white_mode === 'whites' ? 'selected' : ''}>spot_1 — zones blanches seulement</option>
          </select>
        </label>
        <div class="white-fields">${whiteFields(visual)}</div>
      </div>
      <button type="button" class="delete-visual">Supprimer</button>
    `;
    const select = card.querySelector('.select-visual');
    select.addEventListener('change', () => { visual.selected = select.checked; });
    const widthInput = card.querySelector('.visual-width');
    widthInput.addEventListener('change', () => {
      visual.width_cm = widthInput.value === '' ? null : Number(widthInput.value);
      visual.locked_size = false;
    });
    const copies = card.querySelector('.copies');
    copies.addEventListener('change', () => {
      visual.copies = Math.max(1, Math.min(200, Number(copies.value) || 1));
      copies.value = visual.copies;
    });
    const whiteMode = card.querySelector('.white-mode');
    whiteMode.addEventListener('change', () => {
      visual.white_mode = whiteMode.value;
      card.querySelector('.white-fields').innerHTML = whiteFields(visual);
      bindWhiteFields(card, visual);
    });
    bindWhiteFields(card, visual);
    card.querySelector('.delete-visual').addEventListener('click', async () => {
      if (!window.confirm(`Supprimer « ${visual.name} » de la banque ?`)) return;
      try {
        await api(`/api/visuals/${visual.id}`, { method: 'DELETE' });
        state.visuals = state.visuals.filter((item) => item.id !== visual.id);
        renderBank();
        clearError();
      } catch (error) {
        showError(error.message);
      }
    });
    elements.bank.append(card);
  }
}

function bindWhiteFields(card, visual) {
  const retract = card.querySelector('.retract-mm');
  if (retract) retract.addEventListener('change', () => { visual.retract_mm = Number(retract.value); });
  const threshold = card.querySelector('.white-threshold');
  if (threshold) threshold.addEventListener('change', () => { visual.white_threshold = Number(threshold.value); });
}

async function uploadBankFiles(fileList) {
  const files = Array.from(fileList || []);
  if (!files.length) return;
  const form = new FormData();
  for (const file of files) form.append('files', file);
  clearError();
  elements.uploadStatus.textContent = 'Import en cours…';
  try {
    const data = await api('/api/visuals', { method: 'POST', body: form });
    for (const visual of data.visuals) {
      visual.selected = true;
      visual.copies = 1;
      visual.width_cm = Math.max(0.1, Math.min(20, visual.width_px / 300 * 2.54));
      visual.locked_size = false;
      visual.white_mode = 'none';
      visual.white_threshold = 230;
      visual.retract_mm = 0.1;
      state.visuals.push(visual);
    }
    renderBank();
    elements.uploadStatus.textContent = `${data.visuals.length} visuel(s) importé(s).`;
    if (data.errors?.length) showError(data.errors.map((item) => `${item.name} : ${item.error}`).join(' '));
  } catch (error) {
    showError(error.message);
    elements.uploadStatus.textContent = '';
  } finally {
    elements.bankInput.value = '';
  }
}

function setupDropzone(zone, input, callback) {
  input.addEventListener('click', (event) => event.stopPropagation());
  zone.addEventListener('click', () => input.click());
  zone.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      input.click();
    }
  });
  for (const name of ['dragenter', 'dragover']) {
    zone.addEventListener(name, (event) => {
      event.preventDefault();
      zone.classList.add('dragging');
    });
  }
  zone.addEventListener('dragleave', () => zone.classList.remove('dragging'));
  zone.addEventListener('drop', (event) => {
    event.preventDefault();
    zone.classList.remove('dragging');
    callback(event.dataTransfer.files);
  });
  input.addEventListener('change', () => callback(input.files));
}

async function computeSheet() {
  const selected = state.visuals.filter((visual) => visual.selected).map((visual) => ({
    id: visual.id,
    copies: Number(visual.copies || 1),
    width_cm: visual.width_cm,
    locked_size: visual.locked_size,
    white_mode: visual.white_mode,
    white_threshold: visual.white_threshold,
    retract_mm: visual.retract_mm,
  }));
  if (!selected.length) {
    showError('Sélectionnez au moins un visuel pour composer la planche.');
    return;
  }
  elements.compute.disabled = true;
  clearError();
  elements.uploadStatus.textContent = 'Calcul du placement…';
  try {
    const data = await api('/api/planche', jsonOptions({
      visuals: selected,
      width_cm: Number(elements.width.value),
      spacing_mm: Number(elements.spacing.value),
      margin_mm: Number(elements.margin.value),
      allow_rotation: elements.rotation.checked,
    }));
    state.sheet = data;
    elements.preview.src = data.preview_url;
    elements.preview.hidden = false;
    elements.placeholder.hidden = true;
    elements.stats.textContent = `${data.sheet.copies} exemplaire(s) · ${data.sheet.width_px} × ${data.sheet.height_px} px · ${data.sheet.width_mm} × ${data.sheet.height_mm} mm · ${data.sheet.megapixels} Mpx`;
    elements.stats.hidden = false;
    elements.whiteLink.href = data.white_url;
    elements.whiteLink.hidden = false;
    elements.exportLink.href = data.export_url;
    elements.exportLink.hidden = false;
    elements.uploadStatus.textContent = 'Planche calculée.';
  } catch (error) {
    showError(error.message);
    elements.uploadStatus.textContent = '';
  } finally {
    elements.compute.disabled = false;
  }
}

function setupProtectionCanvas() {
  const canvas = $('#protection-canvas');
  const context = canvas.getContext('2d');
  let drawing = false;
  const point = (event) => {
    const rect = canvas.getBoundingClientRect();
    return {
      x: (event.clientX - rect.left) * canvas.width / rect.width,
      y: (event.clientY - rect.top) * canvas.height / rect.height,
    };
  };
  const draw = (event) => {
    if (!drawing) return;
    const p = point(event);
    context.strokeStyle = '#ffffff';
    context.fillStyle = '#ffffff';
    context.lineWidth = 20;
    context.lineCap = 'round';
    context.beginPath();
    context.arc(p.x, p.y, 10, 0, Math.PI * 2);
    context.fill();
    state.protectionDrawn = true;
    invalidateProcessed();
  };
  canvas.addEventListener('pointerdown', (event) => {
    drawing = true;
    canvas.setPointerCapture(event.pointerId);
    draw(event);
  });
  canvas.addEventListener('pointermove', draw);
  canvas.addEventListener('pointerup', () => { drawing = false; });
  canvas.addEventListener('pointercancel', () => { drawing = false; });
  $('#clear-protection').addEventListener('click', () => {
    context.clearRect(0, 0, canvas.width, canvas.height);
    state.protectionDrawn = false;
    invalidateProcessed();
  });
}

function setupControls() {
  $$('[data-tab]').forEach((button) => button.addEventListener('click', () => {
    $$('[data-tab]').forEach((tab) => tab.classList.toggle('active', tab === button));
    $$('.tab-panel').forEach((panel) => { panel.hidden = panel.id !== `tab-${button.dataset.tab}`; });
  }));
  $$('[data-view]').forEach((button) => button.addEventListener('click', () => selectView(button.dataset.view)));
  $$('[data-color]').forEach((button) => button.addEventListener('click', () => {
    $('#textile-color').value = button.dataset.color;
    invalidateProcessed();
  }));
  $('#textile-color').addEventListener('input', invalidateProcessed);
  $$('.photo-controls input, .photo-controls select').forEach((input) => {
    if (input.closest('#protection-canvas')) return;
    input.addEventListener('input', invalidateProcessed);
    input.addEventListener('change', invalidateProcessed);
  });
  $('#generate-preview').addEventListener('click', generatePreview);
  $('#export-photo').addEventListener('click', exportPhoto);
  $('#add-to-bank').addEventListener('click', addProcessedToBank);
  $('#new-photo').addEventListener('click', () => {
    state.photo = null;
    state.processed = null;
    elements.workspace.hidden = true;
    elements.photoInput.value = '';
    window.scrollTo({ top: 0, behavior: 'smooth' });
  });
  $('#enhance-auto').addEventListener('click', () => {
    const values = { brightness: 5, contrast: 10, saturation: 8, sharpness: 15, shadowLift: 15 };
    $$('.enhance').forEach((input) => { input.value = values[input.dataset.key]; });
    invalidateProcessed();
  });
  $('#enhance-reset').addEventListener('click', () => {
    $$('.enhance').forEach((input) => { input.value = 0; });
    invalidateProcessed();
  });
  const presets = {
    souple: { lpi: 35, intensity: 85, minDotMm: 0.5, minDotAction: 'remove' },
    equilibre: { lpi: 30, intensity: 100, minDotMm: 0.5, minDotAction: 'enlarge' },
    details: { lpi: 25, intensity: 110, minDotMm: 0.4, minDotAction: 'enlarge' },
  };
  $$('[data-preset]').forEach((button) => button.addEventListener('click', () => {
    const preset = presets[button.dataset.preset];
    $('#lpi').value = preset.lpi;
    $('#halftone-intensity').value = preset.intensity;
    $('#min-dot-mm').value = preset.minDotMm;
    $('#min-dot-action').value = preset.minDotAction;
    invalidateProcessed();
  }));
  $('#print-width').addEventListener('input', updateFinalDimensions);
  setupProtectionCanvas();
}

setupDropzone(elements.uploadZone, elements.photoInput, (files) => uploadPhoto(files[0]));
setupDropzone(elements.bankDropzone, elements.bankInput, uploadBankFiles);
elements.compute.addEventListener('click', computeSheet);
setupControls();
renderBank();
updateFinalDimensions();
