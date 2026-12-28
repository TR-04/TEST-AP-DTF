const state = {
  visuals: [],
  sheet: null,
};

const elements = {
  uploadZone: document.querySelector('#upload-zone'),
  photoInput: document.querySelector('#photo-input'),
  bankDropzone: document.querySelector('#bank-dropzone'),
  bankInput: document.querySelector('#bank-input'),
  bank: document.querySelector('#visual-bank'),
  width: document.querySelector('#width-cm'),
  spacing: document.querySelector('#spacing-mm'),
  margin: document.querySelector('#margin-mm'),
  rotation: document.querySelector('#allow-rotation'),
  compute: document.querySelector('#compute-button'),
  preview: document.querySelector('#sheet-preview'),
  placeholder: document.querySelector('#preview-placeholder'),
  stats: document.querySelector('#sheet-stats'),
  whiteLink: document.querySelector('#white-link'),
  exportLink: document.querySelector('#export-link'),
  error: document.querySelector('#app-error'),
  status: document.querySelector('#upload-status'),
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
  if (bytes < 1024 * 1024) {
    return `${Math.max(1, Math.round(bytes / 1024))} Ko`;
  }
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

function setStatus(message) {
  elements.status.textContent = message;
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) {
    throw new Error(data?.error || `Erreur serveur (${response.status}).`);
  }
  return data;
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
    card.innerHTML = `
      <img src="${escapeHtml(visual.thumbnail_url)}" alt="${escapeHtml(visual.name)}" loading="lazy">
      <div class="visual-info">
        <strong title="${escapeHtml(visual.name)}">${escapeHtml(visual.name)}</strong>
        <span>${visual.width_px} × ${visual.height_px} px · ${formatBytes(visual.size_bytes)}</span>
        <label><input type="checkbox" class="select-visual" ${visual.selected ? 'checked' : ''}> Placer sur la planche</label>
        <label>Exemplaires <input type="number" class="copies" min="1" max="200" value="${visual.copies || 1}"></label>
      </div>
      <button type="button" class="delete-visual">Supprimer</button>
    `;

    const select = card.querySelector('.select-visual');
    select.addEventListener('change', () => {
      visual.selected = select.checked;
    });

    const copies = card.querySelector('.copies');
    copies.addEventListener('change', () => {
      visual.copies = Math.max(1, Math.min(200, Number(copies.value) || 1));
      copies.value = visual.copies;
    });

    const remove = card.querySelector('.delete-visual');
    remove.addEventListener('click', async () => {
      if (!window.confirm(`Supprimer « ${visual.name} » de la banque ?`)) {
        return;
      }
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

async function uploadFiles(fileList) {
  const files = Array.from(fileList || []);
  if (files.length === 0) {
    return;
  }
  const formData = new FormData();
  for (const file of files) {
    formData.append('files', file);
  }

  setStatus('Import en cours…');
  clearError();
  try {
    const data = await api('/api/visuals', { method: 'POST', body: formData });
    for (const visual of data.visuals) {
      visual.selected = true;
      visual.copies = 1;
      state.visuals.push(visual);
    }
    renderBank();
    setStatus(`${data.visuals.length} visuel(s) importé(s).`);
    if (data.errors?.length) {
      showError(data.errors.map((item) => `${item.name} : ${item.error}`).join(' '));
    }
  } catch (error) {
    showError(error.message);
    setStatus('');
  }
}

function setupDropzone(zone, input) {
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
    uploadFiles(event.dataTransfer.files);
  });
  input.addEventListener('change', () => {
    uploadFiles(input.files);
    input.value = '';
  });
}

elements.compute.addEventListener('click', async () => {
  const selected = state.visuals
    .filter((visual) => visual.selected)
    .map((visual) => ({ id: visual.id, copies: Number(visual.copies || 1) }));
  if (selected.length === 0) {
    showError('Sélectionnez au moins un visuel pour composer la planche.');
    return;
  }

  const payload = {
    visuals: selected,
    width_cm: Number(elements.width.value),
    spacing_mm: Number(elements.spacing.value),
    margin_mm: Number(elements.margin.value),
    allow_rotation: elements.rotation.checked,
  };

  elements.compute.disabled = true;
  clearError();
  setStatus('Calcul du placement…');
  try {
    const data = await api('/api/planche', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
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
    setStatus('Planche calculée.');
  } catch (error) {
    showError(error.message);
    setStatus('');
  } finally {
    elements.compute.disabled = false;
  }
});

setupDropzone(elements.uploadZone, elements.photoInput);
setupDropzone(elements.bankDropzone, elements.bankInput);
renderBank();
