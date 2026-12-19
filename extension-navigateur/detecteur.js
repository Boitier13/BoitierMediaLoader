/* Exécuté uniquement à la demande, dans l'onglet actif et les cadres accessibles.
   Aucun contenu n'est envoyé ailleurs. Ne collecte ni cookies ni en-têtes. */
(() => {
  'use strict';
  const videos = Array.from(document.querySelectorAll('video'));
  const drmDetected = videos.some(video => Boolean(video.mediaKeys));
  if (drmDetected) return { candidates: [], drmDetected: true, blobDetected: false };

  const candidates = [];
  const seen = new Set();
  let blobDetected = false;
  const types = { mp4: 'MP4', webm: 'WebM', m3u8: 'HLS', mpd: 'DASH' };
  function add(raw, fromVideo) {
    if (!raw || typeof raw !== 'string') return;
    if (raw.startsWith('blob:')) { blobDetected = true; return; }
    let address;
    try { address = new URL(raw, document.baseURI); } catch (_) { return; }
    if (address.protocol !== 'http:' && address.protocol !== 'https:') return;
    // Ne jamais transmettre un éventuel identifiant ou mot de passe dans l'URL.
    if (address.username || address.password) return;
    const match = address.pathname.match(/\.(mp4|webm|m3u8|mpd)$/i);
    if (!match && !fromVideo) return;
    const url = address.href;
    if (seen.has(url) || candidates.length >= 100) return;
    seen.add(url);
    candidates.push({ url, host: address.hostname, type: match ? types[match[1].toLowerCase()] : 'Vidéo' });
  }
  for (const video of videos) {
    add(video.currentSrc, true);
    add(video.getAttribute('src'), true);
    for (const source of video.querySelectorAll('source[src]')) add(source.getAttribute('src'), true);
  }
  for (const entry of performance.getEntriesByType('resource')) add(entry.name, false);
  return { candidates, drmDetected: false, blobDetected };
})();
