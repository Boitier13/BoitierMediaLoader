'use strict';
const status = document.getElementById('status');
const results = document.getElementById('results');
const scanButton = document.getElementById('scan');

function renderCandidates(candidates) {
  results.replaceChildren();
  for (const candidate of candidates) {
    const item = document.createElement('li');
    const description = document.createElement('div');
    description.className = 'item-text';
    const type = document.createElement('span');
    type.className = 'item-type';
    type.textContent = candidate.type;
    const host = document.createElement('span');
    host.className = 'item-host';
    host.textContent = candidate.host;
    description.append(type, host);
    const button = document.createElement('button');
    button.className = 'copy';
    button.type = 'button';
    button.textContent = 'Copier';
    button.setAttribute('aria-label', `Copier le lien ${candidate.type} de ${candidate.host}`);
    button.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(candidate.url);
        status.textContent = 'Lien copié. Collez-le dans BoitierMediaLoader.';
      } catch (_) {
        status.textContent = 'Copie impossible. Vérifiez l’accès au presse-papiers et réessayez.';
      }
    });
    item.append(description, button);
    results.append(item);
  }
}

async function scan() {
  scanButton.disabled = true;
  results.replaceChildren();
  status.textContent = 'Recherche dans l’onglet actif…';
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || tab.id === undefined || !/^https?:/i.test(tab.url || '')) {
      status.textContent = 'Ouvrez d’abord une page web http ou https, puis relancez la détection.';
      return;
    }
    let frames;
    let limited = false;
    try {
      frames = await chrome.scripting.executeScript({
        target: { tabId: tab.id, allFrames: true }, files: ['detecteur.js']
      });
    } catch (_) {
      // Certains cadres tiers ne sont pas autorisés par activeTab.
      limited = true;
      frames = await chrome.scripting.executeScript({
        target: { tabId: tab.id }, files: ['detecteur.js']
      });
    }
    // Par prudence, si un lecteur protégé est identifié, ne rien proposer sur cette page.
    if (frames.some(frame => frame.result?.drmDetected)) {
      status.textContent = 'Un lecteur protégé a été détecté. Aucun lien n’est proposé sur cette page.';
      return;
    }
    const seen = new Set();
    const candidates = [];
    let blobDetected = false;
    for (const frame of frames) {
      blobDetected ||= Boolean(frame.result?.blobDetected);
      for (const candidate of frame.result?.candidates || []) {
        if (seen.has(candidate.url) || candidates.length >= 100) continue;
        seen.add(candidate.url);
        candidates.push(candidate);
      }
    }
    renderCandidates(candidates);
    if (candidates.length) {
      status.textContent = `${candidates.length} lien(s) possible(s). Vérifiez qu’il s’agit bien de la vidéo.`
        + (limited ? ' Certains lecteurs intégrés ne sont pas accessibles.' : '');
    } else {
      status.textContent = blobDetected
        ? 'Aucun lien direct trouvé : le lecteur utilise une adresse interne au navigateur.'
        : 'Aucun lien détecté. Lancez la vidéo, puis cliquez sur Actualiser.';
      if (limited) status.textContent += ' Certains lecteurs intégrés ne sont pas accessibles.';
    }
  } catch (_) {
    status.textContent = 'Analyse impossible sur cette page. Certaines pages ou certains lecteurs intégrés ne sont pas accessibles.';
  } finally {
    scanButton.disabled = false;
  }
}
scanButton.addEventListener('click', scan);
scan();
