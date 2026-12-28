const ENDPOINTS = {
  canais: './data/canais.json',
  filmes: './data/filmes.json',
  series: './data/series.json'
};

const state = {
  tab: 'canais',
  query: '',
  data: {},
  hls: null,
  currentItem: null
};

const els = {
  tabs: document.getElementById('tabs'),
  searchInput: document.getElementById('searchInput'),
  shelves: document.getElementById('shelves'),
  modal: document.getElementById('playerModal'),
  title: document.getElementById('playerTitle'),
  episodeSelect: document.getElementById('episodeSelect'),
  sourceSelect: document.getElementById('sourceSelect'),
  video: document.getElementById('videoEl'),
  status: document.getElementById('playerStatus'),
  btnClose: document.getElementById('btnClose')
};

function normalizeSources(obj) {
  const list = Array.isArray(obj?.fontes) ? obj.fontes : obj?.url ? [{ nome: 'Principal', url: obj.url }] : [];
  return list
    .map((f, i) => ({ nome: f?.nome || `Fonte ${i + 1}`, url: String(f?.url || '').trim() }))
    .filter((f) => /^https?:\/\//i.test(f.url));
}

function getEpisodes(item) {
  if (Array.isArray(item.episodios) && item.episodios.length) {
    return item.episodios.map((ep, i) => ({
      titulo: ep.titulo || `Episódio ${i + 1}`,
      fontes: normalizeSources(ep)
    }));
  }
  return [];
}

async function loadTab(tab) {
  if (state.data[tab]) return state.data[tab];
  const res = await fetch(ENDPOINTS[tab], { cache: 'no-store' });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const json = await res.json();
  state.data[tab] = json;
  return json;
}

function renderTabs() {
  const defs = [
    ['canais', '📺 Canais'],
    ['filmes', '🎬 Filmes'],
    ['series', '🎞️ Séries']
  ];
  els.tabs.innerHTML = '';
  for (const [id, label] of defs) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `tab-btn ${state.tab === id ? 'active' : ''}`;
    btn.textContent = label;
    btn.onclick = () => selectTab(id);
    els.tabs.appendChild(btn);
  }
}

function renderShelves() {
  const payload = state.data[state.tab];
  const q = state.query.trim().toLowerCase();
  els.shelves.innerHTML = '';
  if (!payload?.prateleiras?.length) {
    els.shelves.innerHTML = '<p>Sem itens disponíveis.</p>';
    return;
  }

  for (const shelf of payload.prateleiras) {
    const itens = (shelf.itens || []).filter((it) => !q || String(it.nome || '').toLowerCase().includes(q));
    if (!itens.length) continue;

    const sec = document.createElement('section');
    sec.className = 'shelf';
    sec.innerHTML = `<h3>${shelf.titulo || 'Catálogo'}</h3><div class="grid"></div>`;
    const grid = sec.querySelector('.grid');

    for (const item of itens) {
      const card = document.createElement('article');
      card.className = 'card';
      const logo = item.logo || '';
      card.innerHTML = `
        <img src="${logo}" alt="${item.nome}" onerror="this.style.display='none'" />
        <div class="card-body">${item.nome}</div>
      `;
      card.onclick = () => openPlayer(item);
      grid.appendChild(card);
    }
    els.shelves.appendChild(sec);
  }
}

function destroyHls() {
  if (state.hls) {
    state.hls.destroy();
    state.hls = null;
  }
}

function playUrl(url, label) {
  destroyHls();
  els.video.pause();
  els.video.removeAttribute('src');
  els.video.load();

  if (!url) {
    els.status.textContent = 'Fonte sem URL válida.';
    return;
  }

  const mixed = window.location.protocol === 'https:' && /^http:\/\//i.test(url);
  els.status.textContent = mixed
    ? `A tentar ${label} (aviso: stream HTTP em página HTTPS pode ser bloqueado).`
    : `A ligar: ${label}`;

  const isHls = /\.m3u8(\?.*)?$/i.test(url);
  if (isHls && window.Hls && window.Hls.isSupported()) {
    const hls = new window.Hls({ enableWorker: true });
    state.hls = hls;
    hls.loadSource(url);
    hls.attachMedia(els.video);
    hls.on(window.Hls.Events.MANIFEST_PARSED, () => {
      els.status.textContent = `A reproduzir: ${label}`;
      els.video.play().catch(() => {});
    });
    hls.on(window.Hls.Events.ERROR, (_, data) => {
      if (data?.fatal) {
        els.status.textContent = 'Falha HLS (CORS, bloqueio HTTPS ou stream offline).';
      }
    });
  } else {
    els.video.src = url;
    els.video.oncanplay = () => {
      els.status.textContent = `A reproduzir: ${label}`;
      els.video.play().catch(() => {});
    };
    els.video.onerror = () => {
      els.status.textContent = mixed
        ? 'Bloqueado por Mixed Content (HTTP em HTTPS) ou CORS.'
        : 'Não foi possível reproduzir este stream.';
    };
  }
}

function fillSources(fontes) {
  els.sourceSelect.innerHTML = '';
  fontes.forEach((f, idx) => {
    const opt = document.createElement('option');
    opt.value = String(idx);
    opt.textContent = f.nome;
    els.sourceSelect.appendChild(opt);
  });
  els.sourceSelect.onchange = () => {
    const f = fontes[Number(els.sourceSelect.value) || 0];
    if (f) playUrl(f.url, f.nome);
  };
  if (fontes[0]) playUrl(fontes[0].url, fontes[0].nome);
  else els.status.textContent = 'Nenhuma fonte disponível.';
}

function openPlayer(item) {
  state.currentItem = item;
  els.title.textContent = item.nome;
  els.modal.classList.remove('hidden');

  const episodes = getEpisodes(item);
  if (episodes.length) {
    els.episodeSelect.classList.remove('hidden');
    els.episodeSelect.innerHTML = episodes.map((ep, i) => `<option value="${i}">${ep.titulo}</option>`).join('');
    els.episodeSelect.onchange = () => {
      const ep = episodes[Number(els.episodeSelect.value) || 0];
      els.title.textContent = `${item.nome} — ${ep.titulo}`;
      fillSources(ep.fontes);
    };
    els.title.textContent = `${item.nome} — ${episodes[0].titulo}`;
    fillSources(episodes[0].fontes);
  } else {
    els.episodeSelect.classList.add('hidden');
    fillSources(normalizeSources(item));
  }
}

function closePlayer() {
  destroyHls();
  els.video.pause();
  els.video.removeAttribute('src');
  els.video.load();
  els.modal.classList.add('hidden');
}

async function selectTab(tab) {
  state.tab = tab;
  renderTabs();
  els.shelves.innerHTML = '<p>A carregar...</p>';
  try {
    await loadTab(tab);
    renderShelves();
  } catch (err) {
    els.shelves.innerHTML = `<p>Erro ao carregar ${tab}: ${err.message}</p>`;
  }
}

els.searchInput.addEventListener('input', (e) => {
  state.query = e.target.value;
  renderShelves();
});
els.btnClose.addEventListener('click', closePlayer);
els.modal.addEventListener('click', (e) => { if (e.target === els.modal) closePlayer(); });

renderTabs();
selectTab('canais');
