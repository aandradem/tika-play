const STORAGE_FAVS_KEY = 'tika_play_favorites_v1';
const STORAGE_RECENT_KEY = 'tika_play_recent_v1';
const STORAGE_PROGRESS_KEY = 'tika_play_progress_v1';
const STORAGE_VIEW_KEY = 'tika_play_view_mode_v1';
const STORAGE_PIN_KEY = 'tika_play_pin_v1';
const STORAGE_HIDE_ADULT_KEY = 'tika_play_hide_adult_v1';
const SHELF_PREVIEW_LIMIT = 24;

const TAB_ENDPOINTS = {
  home: './data/home.json',
  canais: './data/canais.json',
  filmes: './data/filmes.json',
  series: './data/series.json'
};
const FALLBACK_CATALOG_URL = './data/catalogo.json';

const ADULT_TEXT_RE = /(\b(xxx|porn|porno|pornô|hentai|cam4|chaturbate|onlyfans|nsfw)\b|\+18|18\+)/i;

const COPY_BY_TAB = {
  home: { titulo: 'Início', unidade: ['título', 'títulos'], busca: 'Buscar em todo o catálogo...', vazio: 'Nenhum título disponível.' },
  canais: { titulo: 'TV ao vivo', unidade: ['canal', 'canais'], busca: 'Buscar canais ao vivo...', vazio: 'Nenhum canal encontrado.' },
  filmes: { titulo: 'Filmes', unidade: ['filme', 'filmes'], busca: 'Buscar filmes...', vazio: 'Nenhum filme encontrado.' },
  series: { titulo: 'Séries', unidade: ['série', 'séries'], busca: 'Buscar séries...', vazio: 'Nenhuma série encontrada.' },
  favoritos: { titulo: 'Minha lista', unidade: ['item', 'itens'], busca: 'Buscar na minha lista...', vazio: 'A sua lista está vazia.' }
};

const state = {
  tabsMeta: [
    { id: 'home', nome: 'Início', icone: '🏠' },
    { id: 'canais', nome: 'Canais', icone: '📺' },
    { id: 'filmes', nome: 'Filmes', icone: '🎬' },
    { id: 'series', nome: 'Séries', icone: '🎞️' }
  ],
  activeTab: 'home',
  viewMode: 'carousel',
  searchQuery: '',
  favorites: new Set(),
  recentIds: [],
  progress: {},
  expandedShelves: new Set(),
  pin: '',
  hideAdult: true,
  loadedTabs: new Map(),
  allTabsPreloaded: false,
  fallbackCatalog: null,
  fallbackLoaded: false,
  heroItem: null,
  currentItem: null,
  currentSeasons: [],
  currentSeasonIndex: 0,
  currentEpisodeIndex: 0,
  currentSourceIndex: 0,
  currentSourcesList: [],
  currentStreamUrl: '',
  hls: null,
  toastTimer: null,
  lastSaveTs: 0
};

const els = {
  sidebar: document.getElementById('sidebar'),
  sidebarBackdrop: document.getElementById('sidebarBackdrop'),
  btnToggleSidebar: document.getElementById('btnToggleSidebar'),
  sidebarNav: document.getElementById('sidebarNav'),
  btnPinSettings: document.getElementById('btnPinSettings'),
  heroBanner: document.getElementById('heroBanner'),
  heroBackdrop: document.getElementById('heroBackdrop'),
  heroBadge: document.getElementById('heroBadge'),
  heroTitle: document.getElementById('heroTitle'),
  heroMeta: document.getElementById('heroMeta'),
  btnHeroPlay: document.getElementById('btnHeroPlay'),
  btnHeroFav: document.getElementById('btnHeroFav'),
  sectionTitle: document.getElementById('sectionTitle'),
  sectionCount: document.getElementById('sectionCount'),
  btnViewToggle: document.getElementById('btnViewToggle'),
  shelvesContainer: document.getElementById('shelvesContainer'),
  searchInput: document.getElementById('searchInput'),
  clearSearch: document.getElementById('clearSearch'),
  pinModal: document.getElementById('pinModal'),
  pinTitle: document.getElementById('pinTitle'),
  pinDesc: document.getElementById('pinDesc'),
  pinInput: document.getElementById('pinInput'),
  hideAdultCheckbox: document.getElementById('hideAdultCheckbox'),
  pinError: document.getElementById('pinError'),
  btnClosePin: document.getElementById('btnClosePin'),
  btnPinReset: document.getElementById('btnPinReset'),
  btnPinSubmit: document.getElementById('btnPinSubmit'),
  playerModal: document.getElementById('playerModal'),
  btnClosePlayer: document.getElementById('btnClosePlayer'),
  playerTitle: document.getElementById('playerTitle'),
  playerSourceBadge: document.getElementById('playerSourceBadge'),
  btnSources: document.getElementById('btnSources'),
  sourcesMenu: document.getElementById('sourcesMenu'),
  btnFavModal: document.getElementById('btnFavModal'),
  btnPip: document.getElementById('btnPip'),
  btnFullscreen: document.getElementById('btnFullscreen'),
  episodesBar: document.getElementById('episodesBar'),
  seasonSelect: document.getElementById('seasonSelect'),
  episodeSelect: document.getElementById('episodeSelect'),
  btnNextEpisode: document.getElementById('btnNextEpisode'),
  videoElement: document.getElementById('videoElement'),
  playerLoader: document.getElementById('playerLoader'),
  loaderMessage: document.getElementById('loaderMessage'),
  playerFallbackActions: document.getElementById('playerFallbackActions'),
  btnOpenExternal: document.getElementById('btnOpenExternal'),
  btnCopyStreamUrl: document.getElementById('btnCopyStreamUrl'),
  playerToast: document.getElementById('playerToast')
};

const formatCount = (n, tabId = state.activeTab) => {
  const [s, p] = COPY_BY_TAB[tabId]?.unidade || ['item', 'itens'];
  return `${n} ${n === 1 ? s : p}`;
};

function sanitizeUrl(url) {
  const u = String(url || '').trim();
  if (!u || /exemplo\.com/i.test(u)) return '';
  if (u.startsWith('.http://')) return u.slice(1);
  if (u.startsWith('.https://')) return u.slice(1);
  return u;
}

function isAdultItem(item, shelfTitle = '') {
  return Boolean(item?.restrito || item?.tipo === 'restrito' || ADULT_TEXT_RE.test(`${item?.nome || ''} ${shelfTitle}`));
}

function loadUserStorage() {
  try { state.favorites = new Set(JSON.parse(localStorage.getItem(STORAGE_FAVS_KEY) || '[]')); } catch { state.favorites = new Set(); }
  try { state.recentIds = JSON.parse(localStorage.getItem(STORAGE_RECENT_KEY) || '[]'); } catch { state.recentIds = []; }
  try { state.progress = JSON.parse(localStorage.getItem(STORAGE_PROGRESS_KEY) || '{}') || {}; } catch { state.progress = {}; }
  state.viewMode = localStorage.getItem(STORAGE_VIEW_KEY) === 'grid' ? 'grid' : 'carousel';
  state.pin = localStorage.getItem(STORAGE_PIN_KEY) || '';
  const savedHide = localStorage.getItem(STORAGE_HIDE_ADULT_KEY);
  state.hideAdult = savedHide === null ? true : savedHide === '1';
}

const saveFavorites = () => localStorage.setItem(STORAGE_FAVS_KEY, JSON.stringify([...state.favorites]));

function pushRecent(itemId) {
  state.recentIds = [itemId, ...state.recentIds.filter((id) => id !== itemId)].slice(0, 12);
  localStorage.setItem(STORAGE_RECENT_KEY, JSON.stringify(state.recentIds));
}

function progressKey(item, epTitle = '') {
  return epTitle ? `${item.id}::${epTitle}` : item.id;
}

function saveProgress(force = false) {
  const item = state.currentItem;
  if (!item || item.tipo === 'canal') return;
  const video = els.videoElement;
  if (!video || !video.duration || !Number.isFinite(video.duration) || video.duration < 15) return;
  const now = Date.now();
  if (!force && now - state.lastSaveTs < 4000) return;
  state.lastSaveTs = now;
  const ep = getCurrentEpisode();
  const key = progressKey(item, ep?.titulo || '');
  state.progress[key] = { time: Math.floor(video.currentTime), duration: Math.floor(video.duration) };
  localStorage.setItem(STORAGE_PROGRESS_KEY, JSON.stringify(state.progress));
}

function getProgressPct(item) {
  if (!item || item.tipo === 'canal') return 0;
  const entries = Object.entries(state.progress)
    .filter(([k]) => k === item.id || k.startsWith(`${item.id}::`))
    .map(([, v]) => v);
  if (!entries.length) return 0;
  const best = entries.sort((a, b) => (b.time || 0) - (a.time || 0))[0];
  if (!best.duration) return 0;
  return Math.min(100, Math.max(0, Math.round((best.time / best.duration) * 100)));
}

function openPinModal(mode = state.pin ? 'settings' : 'setup') {
  if (!els.pinModal) return;
  els.pinError?.classList.add('hidden');
  if (els.pinInput) els.pinInput.value = '';
  if (els.hideAdultCheckbox) els.hideAdultCheckbox.checked = state.hideAdult;
  if (els.pinTitle) els.pinTitle.textContent = mode === 'setup' ? 'Definir PIN parental' : 'Definições de bloqueio';
  if (els.pinDesc) {
    els.pinDesc.textContent = mode === 'setup'
      ? 'Crie um PIN de 4 dígitos. Conteúdos adultos continuam bloqueados e ocultos por padrão.'
      : 'Introduza o PIN atual para alterar as definições de bloqueio.';
  }
  els.pinModal.dataset.mode = mode;
  els.pinModal.classList.remove('hidden');
  setTimeout(() => els.pinInput?.focus(), 50);
}

function closePinModal() { els.pinModal?.classList.add('hidden'); }

const normalizeSources = (item) => {
  const raw = Array.isArray(item.fontes) && item.fontes.length
    ? item.fontes
    : Array.isArray(item.urls) && item.urls.length
      ? item.urls.map((url, i) => ({ nome: `Fonte ${i + 1}`, url }))
      : item.url
        ? [{ nome: 'Principal', url: item.url }]
        : [];
  return raw
    .map((f, i) => ({ nome: f?.nome || `Fonte ${i + 1}`, url: sanitizeUrl(f?.url) }))
    .filter((f) => /^https?:\/\//i.test(f.url));
};

function normalizeSeasons(item) {
  if (Array.isArray(item.temporadas) && item.temporadas.length) {
    return item.temporadas.map((t, sIdx) => ({
      nome: t.nome || `Temporada ${t.numero || sIdx + 1}`,
      episodios: (t.episodios || []).filter((ep) => ep && (Array.isArray(ep.fontes) || ep.url)).map((ep, eIdx) => ({
        titulo: ep.titulo || ep.nome || `Episódio ${eIdx + 1}`,
        fontes: normalizeSources(ep)
      }))
    }));
  }
  if (Array.isArray(item.episodios) && item.episodios.length) {
    const grouped = new Map();
    item.episodios.forEach((ep, idx) => {
      const m = (ep.titulo || '').match(/T(\d{1,2})/i);
      const sNum = ep.temporada || (m ? Number(m[1]) : 1);
      const sName = `Temporada ${sNum}`;
      if (!grouped.has(sName)) grouped.set(sName, []);
      grouped.get(sName).push({ titulo: ep.titulo || ep.nome || `Episódio ${idx + 1}`, fontes: normalizeSources(ep) });
    });
    return [...grouped.entries()].map(([nome, episodios]) => ({ nome, episodios }));
  }
  return [];
}

function normalizeShelves(rawShelves, defaultType = 'canal', fallbackTitle = 'Catálogo') {
  if (!Array.isArray(rawShelves)) return [];
  const mapItem = (item, fallbackId) => {
    const temporadas = normalizeSeasons(item);
    const tipo = item.tipo || (temporadas.length ? 'serie' : defaultType);
    return {
      id: item.id || fallbackId,
      tipo,
      restrito: Boolean(item.restrito || tipo === 'restrito'),
      nome: item.nome || item.titulo || 'Sem título',
      logo: sanitizeUrl(item.logo || item.poster || item.capa || ''),
      banner: sanitizeUrl(item.banner || item.backdrop || item.logo || item.poster || ''),
      sinopse: item.sinopse || item.descricao || '',
      ano: item.ano || '',
      fontes: normalizeSources(item),
      temporadas
    };
  };

  const shelves = rawShelves.length && !Array.isArray(rawShelves[0]?.itens)
    ? [{ titulo: fallbackTitle, itens: rawShelves.map((it, idx) => mapItem(it, `${fallbackTitle}-${idx}`)) }]
    : rawShelves.map((shelf, sIdx) => ({
        titulo: shelf.titulo || shelf.nome || `Prateleira ${sIdx + 1}`,
        itens: (shelf.itens || shelf.items || []).map((it, iIdx) => mapItem(it, `${sIdx}-${iIdx}`))
      }));

  return shelves
    .map((shelf) => ({
      titulo: shelf.titulo,
      itens: (shelf.itens || []).filter((item) => !isAdultItem(item, shelf.titulo))
    }))
    .filter((shelf) => !ADULT_TEXT_RE.test(shelf.titulo) && shelf.itens.length > 0);
}

async function fetchJson(url) {
  const res = await fetch(url, { cache: 'no-store' });
  if (!res.ok) throw new Error(`HTTP ${res.status} em ${url}`);
  return res.json();
}

async function loadFallbackCatalog() {
  if (state.fallbackLoaded) return state.fallbackCatalog;
  state.fallbackLoaded = true;
  try {
    const data = await fetchJson(FALLBACK_CATALOG_URL);
    if (Array.isArray(data.categorias)) {
      state.fallbackCatalog = data.categorias
        .filter((cat) => String(cat.id || '').toLowerCase() !== 'restritos')
        .map((cat) => {
          const key = String(cat.id || '').toLowerCase();
          const def = key === 'filmes' ? 'filme' : key === 'series' ? 'serie' : 'canal';
          return { id: key, nome: cat.nome || cat.id, icone: cat.icone || '📁', prateleiras: normalizeShelves(cat.prateleiras, def, cat.nome) };
        });
    }
  } catch {}
  return state.fallbackCatalog;
}

async function buildComposedHome() {
  const entries = await Promise.all(['filmes', 'series', 'canais'].map((k) => loadTabData(k)));
  const prateleiras = [];
  for (const entry of entries) {
    if (!entry?.prateleiras?.length) continue;
    for (const shelf of entry.prateleiras.slice(0, 2)) {
      if (shelf.itens?.length) prateleiras.push({ titulo: `${entry.nome} • ${shelf.titulo}`, itens: shelf.itens.slice(0, 12) });
    }
  }
  return { id: 'home', nome: 'Início', icone: '🏠', prateleiras };
}

async function loadTabData(tabId) {
  const key = String(tabId).toLowerCase();
  if (key === 'restritos') return null;
  if (state.loadedTabs.has(key)) return state.loadedTabs.get(key);
  const meta = state.tabsMeta.find((t) => t.id === key) || { id: key, nome: key, icone: '📁' };
  const def = key === 'filmes' ? 'filme' : key === 'series' ? 'serie' : 'canal';
  const endpoint = TAB_ENDPOINTS[key];

  if (endpoint) {
    try {
      const data = await fetchJson(endpoint);
      const rawShelves = Array.isArray(data.prateleiras) ? data.prateleiras
        : Array.isArray(data.categorias) ? (data.categorias.find((c) => String(c.id).toLowerCase() === key)?.prateleiras || []) : data;
      const entry = { id: key, nome: data.nome || meta.nome, icone: data.icone || meta.icone, prateleiras: normalizeShelves(rawShelves, def, meta.nome) };
      if (key !== 'home' || entry.prateleiras.length) {
        state.loadedTabs.set(key, entry);
        return entry;
      }
    } catch {}
  }
  if (key === 'home') {
    const homeEntry = await buildComposedHome();
    if (homeEntry.prateleiras.length) { state.loadedTabs.set('home', homeEntry); return homeEntry; }
  }
  const fb = await loadFallbackCatalog();
  const matched = fb?.find((c) => c.id === key);
  if (matched) { state.loadedTabs.set(key, matched); return matched; }
  return null;
}

async function preloadAllCategories() {
  if (state.allTabsPreloaded) return;
  await Promise.all(['canais', 'filmes', 'series'].map((k) => loadTabData(k)));
  state.allTabsPreloaded = true;
}

function getAllItemsFlat(includeHome = false) {
  const map = new Map();
  for (const [tabKey, entry] of state.loadedTabs.entries()) {
    if (!includeHome && tabKey === 'home') continue;
    for (const shelf of entry.prateleiras || []) {
      for (const item of shelf.itens || []) {
        if (!map.has(item.id)) map.set(item.id, { ...item, _categoria: entry.nome, _prateleira: shelf.titulo });
      }
    }
  }
  return [...map.values()];
}

function toggleFavorite(itemId, event) {
  if (event) event.stopPropagation();
  if (state.favorites.has(itemId)) state.favorites.delete(itemId);
  else state.favorites.add(itemId);
  saveFavorites();
  renderSidebar();
  syncHeroFavButton();
  syncModalFavButton();
  renderContent();
}

function syncHeroFavButton() {
  if (!state.heroItem || !els.btnHeroFav) return;
  const inList = state.favorites.has(state.heroItem.id);
  els.btnHeroFav.classList.toggle('active', inList);
  els.btnHeroFav.textContent = inList ? '✓ Na minha lista' : '+ Na minha lista';
}

function syncModalFavButton() {
  if (!state.currentItem || !els.btnFavModal) return;
  els.btnFavModal.classList.toggle('active', state.favorites.has(state.currentItem.id));
}

function setSidebarOpen(open) {
  els.sidebar?.classList.toggle('open', open);
  els.sidebarBackdrop?.classList.toggle('hidden', !open);
}

function applyViewMode() {
  els.shelvesContainer?.classList.toggle('grid-mode', state.viewMode === 'grid');
  if (els.btnViewToggle) els.btnViewToggle.textContent = state.viewMode === 'grid' ? '⊞ Grelha' : '☰ Carrossel';
}

function renderSidebar() {
  if (!els.sidebarNav) return;
  els.sidebarNav.innerHTML = '';
  state.tabsMeta.forEach((meta) => {
    const cached = state.loadedTabs.get(meta.id);
    const total = cached ? (cached.prateleiras || []).reduce((acc, p) => acc + (p.itens?.length || 0), 0) : '';
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `sidebar-item ${state.activeTab === meta.id ? 'active' : ''}`;
    btn.innerHTML = `<span class="sidebar-item-left"><span>${meta.icone}</span><span>${meta.nome}</span></span>${total !== '' ? `<span class="sidebar-count">${total}</span>` : ''}`;
    btn.addEventListener('click', () => { switchTab(meta.id); setSidebarOpen(false); });
    els.sidebarNav.appendChild(btn);
  });

  const favBtn = document.createElement('button');
  favBtn.type = 'button';
  favBtn.className = `sidebar-item ${state.activeTab === 'favoritos' ? 'active' : ''}`;
  favBtn.innerHTML = `<span class="sidebar-item-left"><span>⭐</span><span>Minha lista</span></span><span class="sidebar-count">${state.favorites.size}</span>`;
  favBtn.addEventListener('click', () => { switchTab('favoritos'); setSidebarOpen(false); });
  els.sidebarNav.appendChild(favBtn);
}

function renderHero(entry) {
  if (!els.heroBanner) return;
  const showHero = state.activeTab === 'home' && !state.searchQuery.trim();
  const allItems = (entry?.prateleiras || []).flatMap((s) => s.itens || []);
  const featured = allItems.find((i) => i.tipo !== 'canal') || allItems[0];
  if (!showHero || !featured) { els.heroBanner.classList.add('hidden'); state.heroItem = null; return; }
  state.heroItem = featured;
  if (els.heroBadge) els.heroBadge.textContent = featured.tipo === 'serie' ? 'SÉRIE EM DESTAQUE' : featured.tipo === 'filme' ? 'FILME EM DESTAQUE' : 'AO VIVO AGORA';
  if (els.heroTitle) els.heroTitle.textContent = featured.nome;
  if (els.heroMeta) els.heroMeta.textContent = featured.sinopse || 'Disponível agora no Tika Play';
  if (els.heroBackdrop) els.heroBackdrop.style.backgroundImage = featured.banner ? `url("${featured.banner}")` : 'none';
  syncHeroFavButton();
  els.heroBanner.classList.remove('hidden');
}

function createCard(item) {
  const isFav = state.favorites.has(item.id);
  const isPoster = item.tipo === 'filme' || item.tipo === 'serie';
  const pct = getProgressPct(item);
  const initials = (item.nome || '?').split(/\s+/).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  const card = document.createElement('article');
  card.className = `channel-card ${isPoster ? 'is-poster' : ''}`;
  card.innerHTML = `
    <div class="channel-thumb">
      ${item.logo ? `<img src="${item.logo}" alt="${item.nome}" loading="lazy">` : `<span class="thumb-fallback">${initials}</span>`}
    </div>
    ${pct > 0 && pct < 98 ? `<div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>` : ''}
    <div class="channel-meta">
      <span class="channel-name" title="${item.nome}">${item.nome}</span>
      <button type="button" class="btn-fav-card ${isFav ? 'active' : ''}" title="Minha lista">★</button>
    </div>
  `;

  const img = card.querySelector('img');
  if (img) img.addEventListener('error', () => { img.parentElement.innerHTML = `<span class="thumb-fallback">${initials}</span>`; });
  card.querySelector('.btn-fav-card')?.addEventListener('click', (e) => toggleFavorite(item.id, e));
  card.addEventListener('click', () => openPlayer(item, 0));
  return card;
}

function renderShelf(title, items, shelfKey = title) {
  const section = document.createElement('section');
  const isExpanded = state.expandedShelves.has(shelfKey) || Boolean(state.searchQuery.trim());
  const hasMore = items.length > SHELF_PREVIEW_LIMIT;
  const visibleItems = isExpanded ? items : items.slice(0, SHELF_PREVIEW_LIMIT);

  const head = document.createElement('div');
  head.className = 'shelf-head';
  head.innerHTML = `<h3 class="shelf-title">${title}</h3>`;

  if (hasMore) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn-see-all';
    btn.textContent = isExpanded ? 'Mostrar menos' : `Ver todos (${items.length})`;
    btn.addEventListener('click', () => {
      if (state.expandedShelves.has(shelfKey)) state.expandedShelves.delete(shelfKey);
      else state.expandedShelves.add(shelfKey);
      renderContent();
    });
    head.appendChild(btn);
  }

  section.appendChild(head);
  const row = document.createElement('div');
  row.className = 'shelf-row';
  visibleItems.forEach((item) => row.appendChild(createCard(item)));
  section.appendChild(row);
  return section;
}

function renderContent() {
  if (!els.shelvesContainer) return;
  const copy = COPY_BY_TAB[state.activeTab] || COPY_BY_TAB.home;
  const q = state.searchQuery.trim().toLowerCase();
  if (els.searchInput) els.searchInput.placeholder = copy.busca;
  els.shelvesContainer.innerHTML = '';

  if (q) {
    els.heroBanner?.classList.add('hidden');
    const pool = state.activeTab === 'favoritos' ? getAllItemsFlat().filter((i) => state.favorites.has(i.id)) : getAllItemsFlat();
    const matches = pool.filter((item) =>
      item.nome.toLowerCase().includes(q) ||
      (item._categoria || '').toLowerCase().includes(q) ||
      (item._prateleira || '').toLowerCase().includes(q)
    );
    if (els.sectionTitle) els.sectionTitle.textContent = `Resultados para "${state.searchQuery.trim()}"`;
    if (els.sectionCount) els.sectionCount.textContent = formatCount(matches.length, 'home');
    if (!matches.length) { els.shelvesContainer.innerHTML = `<p class="empty-state">${copy.vazio}</p>`; return; }
    els.shelvesContainer.appendChild(renderShelf('Encontrados', matches, 'search::matches'));
    return;
  }

  if (state.activeTab === 'favoritos') {
    els.heroBanner?.classList.add('hidden');
    if (els.sectionTitle) els.sectionTitle.textContent = copy.titulo;
    const favItems = getAllItemsFlat().filter((item) => state.favorites.has(item.id));
    if (els.sectionCount) els.sectionCount.textContent = formatCount(favItems.length, 'favoritos');
    if (!favItems.length) { els.shelvesContainer.innerHTML = `<p class="empty-state">${copy.vazio}</p>`; return; }
    els.shelvesContainer.appendChild(renderShelf('Guardados na sua lista', favItems, 'favs::list'));
    return;
  }

  const entry = state.loadedTabs.get(state.activeTab);
  renderHero(entry);
  if (els.sectionTitle) els.sectionTitle.textContent = copy.titulo;

  if (!entry) {
    if (els.sectionCount) els.sectionCount.textContent = formatCount(0);
    els.shelvesContainer.innerHTML = `<p class="empty-state">${copy.vazio}</p>`;
    return;
  }

  if (state.activeTab === 'home' && state.recentIds.length) {
    const byId = new Map(getAllItemsFlat().map((i) => [i.id, i]));
    const recents = state.recentIds.map((id) => byId.get(id)).filter(Boolean);
    if (recents.length) els.shelvesContainer.appendChild(renderShelf('Continuar assistindo', recents, 'home::recent'));
  }

  let totalVisible = 0;
  for (const shelf of entry.prateleiras || []) {
    if (shelf.itens?.length) {
      totalVisible += shelf.itens.length;
      els.shelvesContainer.appendChild(renderShelf(shelf.titulo, shelf.itens, `${state.activeTab}::${shelf.titulo}`));
    }
  }
  if (els.sectionCount) els.sectionCount.textContent = formatCount(totalVisible);
  if (!totalVisible) els.shelvesContainer.innerHTML = `<p class="empty-state">${copy.vazio}</p>`;
}

async function switchTab(tabId, { resetSearch = true } = {}) {
  const key = String(tabId).toLowerCase();
  state.activeTab = key;
  if (resetSearch && state.searchQuery) {
    state.searchQuery = '';
    if (els.searchInput) els.searchInput.value = '';
    els.clearSearch?.classList.add('hidden');
  }
  const copy = COPY_BY_TAB[key] || COPY_BY_TAB.home;
  if (els.sectionTitle) els.sectionTitle.textContent = copy.titulo;
  if (els.sectionCount) els.sectionCount.textContent = formatCount(0, key);
  els.heroBanner?.classList.add('hidden');
  renderSidebar();
  if (els.shelvesContainer) els.shelvesContainer.innerHTML = '<div class="loading-spinner">A carregar...</div>';

  if (key === 'favoritos') await preloadAllCategories();
  else await loadTabData(key);

  renderSidebar();
  renderContent();
}

function showToast(msg) {
  if (!els.playerToast) return;
  els.playerToast.textContent = msg;
  els.playerToast.classList.remove('hidden');
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => els.playerToast.classList.add('hidden'), 3200);
}

function setPlayerError(message, url = '') {
  state.currentStreamUrl = url;
  els.playerLoader?.classList.remove('hidden');
  els.playerLoader?.classList.add('is-error');
  if (els.loaderMessage) els.loaderMessage.textContent = message;
  if (els.btnOpenExternal) {
    els.btnOpenExternal.href = url || '#';
    els.btnOpenExternal.classList.toggle('hidden', !url);
  }
  els.playerFallbackActions?.classList.toggle('hidden', !url);
}

function setPlayerLoading(message = 'A ligar...') {
  els.playerLoader?.classList.remove('hidden', 'is-error');
  if (els.loaderMessage) els.loaderMessage.textContent = message;
  els.playerFallbackActions?.classList.add('hidden');
}

function destroyHls() { if (state.hls) { state.hls.destroy(); state.hls = null; } }
function getCurrentEpisode() { return state.currentSeasons[state.currentSeasonIndex]?.episodios?.[state.currentEpisodeIndex] || null; }

function renderSourcesMenuForList(fontes) {
  if (!els.sourcesMenu) return;
  els.sourcesMenu.innerHTML = '';
  (fontes || []).forEach((src, idx) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `dropdown-item ${idx === state.currentSourceIndex ? 'active' : ''}`;
    btn.textContent = src.nome || `Fonte ${idx + 1}`;
    btn.addEventListener('click', () => { els.sourcesMenu.classList.add('hidden'); playSourceOnList(state.currentSourcesList, idx, false); });
    els.sourcesMenu.appendChild(btn);
  });
}

function playSourceOnList(fontes, index, autoFailover, resumeKey = '') {
  state.currentSourcesList = fontes || [];
  const fonte = state.currentSourcesList[index];
  if (!fonte || !fonte.url) {
    setPlayerError('Sem fonte válida disponível.');
    return;
  }

  state.currentSourceIndex = index;
  const prefixo = state.currentItem?.tipo === 'canal' ? 'Ao vivo' : state.currentItem?.tipo === 'serie' ? 'Série' : 'Filme';
  if (els.playerSourceBadge) els.playerSourceBadge.textContent = `${prefixo} • ${fonte.nome || 'Principal'}`;
  setPlayerLoading('A ligar...');
  renderSourcesMenuForList(state.currentSourcesList);
  destroyHls();

  const video = els.videoElement;
  if (!video) return;
  const url = fonte.url;
  const isHls = /\.m3u8(\?.*)?$/i.test(url);
  const isMixedContent = window.location.protocol === 'https:' && /^http:\/\//i.test(url);
  const resumeTime = state.currentItem?.tipo !== 'canal' && resumeKey ? (state.progress[resumeKey]?.time || 0) : 0;

  if (isMixedContent) {
    setPlayerError('Bloqueado por Mixed Content ou CORS (stream HTTP em site HTTPS).', url);
    return;
  }

  const onReady = () => {
    els.playerLoader?.classList.add('hidden');
    els.playerLoader?.classList.remove('is-error');
    if (resumeTime > 10 && video.duration && resumeTime < video.duration - 15) {
      video.currentTime = resumeTime;
      showToast(`Retomando em ${Math.floor(resumeTime / 60)}m${resumeTime % 60}s`);
    }
    video.play().catch(() => {});
  };

  const handleError = () => {
    if (autoFailover && index + 1 < state.currentSourcesList.length) {
      playSourceOnList(state.currentSourcesList, index + 1, true, resumeKey);
    } else {
      setPlayerError('Bloqueado por CORS ou sinal indisponível no navegador.', url);
    }
  };

  video.onerror = handleError;
  video.oncanplay = onReady;

  if (isHls && window.Hls && window.Hls.isSupported()) {
    const hls = new window.Hls({ enableWorker: true });
    state.hls = hls;
    hls.loadSource(url);
    hls.attachMedia(video);
    hls.on(window.Hls.Events.MANIFEST_PARSED, onReady);
    hls.on(window.Hls.Events.ERROR, (_, data) => { if (data?.fatal) handleError(); });
  } else {
    video.src = url;
    video.load();
  }
}

function populateEpisodesSelect(seasonIdx, epIdx = 0) {
  state.currentSeasonIndex = seasonIdx;
  const eps = state.currentSeasons[seasonIdx]?.episodios || [];
  if (els.episodeSelect) {
    els.episodeSelect.innerHTML = eps.map((ep, i) => `<option value="${i}">${ep.titulo}</option>`).join('');
    state.currentEpisodeIndex = Math.min(epIdx, Math.max(0, eps.length - 1));
    els.episodeSelect.value = String(state.currentEpisodeIndex);
  }
  const ep = eps[state.currentEpisodeIndex];
  if (ep) {
    if (els.playerTitle) els.playerTitle.textContent = `${state.currentItem.nome} — ${ep.titulo}`;
    playSourceOnList(ep.fontes || [], 0, true, progressKey(state.currentItem, ep.titulo));
  }
}

function playNextEpisode() {
  const eps = state.currentSeasons[state.currentSeasonIndex]?.episodios || [];
  if (state.currentEpisodeIndex + 1 < eps.length) populateEpisodesSelect(state.currentSeasonIndex, state.currentEpisodeIndex + 1);
  else if (state.currentSeasonIndex + 1 < state.currentSeasons.length) {
    if (els.seasonSelect) els.seasonSelect.value = String(state.currentSeasonIndex + 1);
    populateEpisodesSelect(state.currentSeasonIndex + 1, 0);
  }
}

function openPlayer(item, sourceIndex = 0) {
  setSidebarOpen(false);
  state.currentItem = item;
  pushRecent(item.id);
  syncModalFavButton();
  els.playerModal?.classList.remove('hidden');

  state.currentSeasons = item.temporadas || [];
  if (state.currentSeasons.length > 0) {
    els.episodesBar?.classList.remove('hidden');
    if (els.seasonSelect) {
      els.seasonSelect.innerHTML = state.currentSeasons.map((t, i) => `<option value="${i}">${t.nome}</option>`).join('');
      els.seasonSelect.value = '0';
    }
    populateEpisodesSelect(0, 0);
  } else {
    els.episodesBar?.classList.add('hidden');
    if (els.playerTitle) els.playerTitle.textContent = item.nome;
    playSourceOnList(item.fontes || [], sourceIndex, true, progressKey(item));
  }
}

function closePlayer() {
  saveProgress(true);
  destroyHls();
  if (els.videoElement) {
    els.videoElement.pause();
    els.videoElement.removeAttribute('src');
    els.videoElement.load();
  }
  els.sourcesMenu?.classList.add('hidden');
  els.episodesBar?.classList.add('hidden');
  els.playerModal?.classList.add('hidden');
  state.currentItem = null;
  state.currentSourcesList = [];
  state.currentStreamUrl = '';
  if (state.activeTab === 'home') renderContent();
}

function bindEvents() {
  els.btnToggleSidebar?.addEventListener('click', () => setSidebarOpen(!els.sidebar?.classList.contains('open')));
  els.sidebarBackdrop?.addEventListener('click', () => setSidebarOpen(false));
  els.btnViewToggle?.addEventListener('click', () => {
    state.viewMode = state.viewMode === 'grid' ? 'carousel' : 'grid';
    localStorage.setItem(STORAGE_VIEW_KEY, state.viewMode);
    applyViewMode();
  });

  els.btnPinSettings?.addEventListener('click', () => { setSidebarOpen(false); openPinModal(state.pin ? 'settings' : 'setup'); });
  els.btnClosePin?.addEventListener('click', closePinModal);
  els.btnPinSubmit?.addEventListener('click', () => {
    const mode = els.pinModal?.dataset.mode;
    const val = (els.pinInput?.value || '').trim();
    if (mode === 'setup') {
      if (!/^\d{4}$/.test(val)) {
        if (els.pinError) { els.pinError.textContent = 'Use exatamente 4 dígitos.'; els.pinError.classList.remove('hidden'); }
        return;
      }
      state.pin = val;
      localStorage.setItem(STORAGE_PIN_KEY, val);
      state.hideAdult = Boolean(els.hideAdultCheckbox?.checked);
      localStorage.setItem(STORAGE_HIDE_ADULT_KEY, state.hideAdult ? '1' : '0');
      closePinModal();
      renderContent();
      return;
    }
    if (state.pin && val !== state.pin) {
      if (els.pinError) { els.pinError.textContent = 'PIN incorreto.'; els.pinError.classList.remove('hidden'); }
      return;
    }
    state.hideAdult = Boolean(els.hideAdultCheckbox?.checked);
    localStorage.setItem(STORAGE_HIDE_ADULT_KEY, state.hideAdult ? '1' : '0');
    closePinModal();
    renderContent();
  });

  els.btnPinReset?.addEventListener('click', () => {
    const val = (els.pinInput?.value || '').trim();
    if (state.pin && val !== state.pin) {
      if (els.pinError) { els.pinError.textContent = 'Digite o PIN atual para remover.'; els.pinError.classList.remove('hidden'); }
      return;
    }
    state.pin = '';
    state.hideAdult = true;
    localStorage.removeItem(STORAGE_PIN_KEY);
    localStorage.setItem(STORAGE_HIDE_ADULT_KEY, '1');
    closePinModal();
    renderContent();
  });

  els.btnCopyStreamUrl?.addEventListener('click', async () => {
    if (!state.currentStreamUrl) return;
    try {
      await navigator.clipboard?.writeText(state.currentStreamUrl);
      showToast('URL copiado.');
    } catch {
      showToast('Não foi possível copiar.');
    }
  });

  els.searchInput?.addEventListener('input', async (e) => {
    state.searchQuery = e.target.value;
    els.clearSearch?.classList.toggle('hidden', !state.searchQuery);
    if (state.searchQuery.trim()) await preloadAllCategories();
    renderContent();
  });
  els.clearSearch?.addEventListener('click', () => {
    state.searchQuery = '';
    if (els.searchInput) els.searchInput.value = '';
    els.clearSearch.classList.add('hidden');
    renderContent();
  });

  els.btnClosePlayer?.addEventListener('click', closePlayer);
  els.seasonSelect?.addEventListener('change', (e) => populateEpisodesSelect(Number(e.target.value) || 0, 0));
  els.episodeSelect?.addEventListener('change', (e) => populateEpisodesSelect(state.currentSeasonIndex, Number(e.target.value) || 0));
  els.btnNextEpisode?.addEventListener('click', playNextEpisode);
  els.btnHeroPlay?.addEventListener('click', () => { if (state.heroItem) openPlayer(state.heroItem, 0); });
  els.btnHeroFav?.addEventListener('click', () => { if (state.heroItem) toggleFavorite(state.heroItem.id); });
  els.btnSources?.addEventListener('click', (e) => { e.stopPropagation(); els.sourcesMenu?.classList.toggle('hidden'); });
  document.addEventListener('click', () => els.sourcesMenu?.classList.add('hidden'));
  els.btnFavModal?.addEventListener('click', () => { if (state.currentItem) toggleFavorite(state.currentItem.id); });

  els.videoElement?.addEventListener('timeupdate', () => saveProgress(false));
  els.videoElement?.addEventListener('ended', () => {
    saveProgress(true);
    if (state.currentSeasons.length > 0) playNextEpisode();
  });

  els.btnPip?.addEventListener('click', async () => {
    if (!els.videoElement) return;
    if (document.pictureInPictureElement) await document.exitPictureInPicture().catch(() => {});
    else await els.videoElement.requestPictureInPicture?.().catch(() => {});
  });

  els.btnFullscreen?.addEventListener('click', () => {
    const wrapper = els.playerModal?.querySelector('.video-wrapper');
    if (!wrapper) return;
    if (!document.fullscreenElement) wrapper.requestFullscreen?.().catch(() => {});
    else document.exitFullscreen?.().catch(() => {});
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      setSidebarOpen(false);
      els.sourcesMenu?.classList.add('hidden');
      closePinModal();
      return;
    }
    if (!els.videoElement || els.playerModal?.classList.contains('hidden')) return;
    if (['INPUT', 'SELECT'].includes(document.activeElement?.tagName || '')) return;
    if (e.code === 'Space') {
      e.preventDefault();
      els.videoElement.paused ? els.videoElement.play().catch(() => {}) : els.videoElement.pause();
    }
    if (e.key.toLowerCase() === 'm') els.videoElement.muted = !els.videoElement.muted;
    if (e.key.toLowerCase() === 'f') els.btnFullscreen?.click();
  });
}

async function init() {
  loadUserStorage();
  applyViewMode();
  bindEvents();
  renderSidebar();
  await switchTab(state.activeTab, { resetSearch: false });
}

document.addEventListener('DOMContentLoaded', init);
