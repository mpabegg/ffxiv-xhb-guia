(() => {
  const root = document.documentElement;
  const panels = [...document.querySelectorAll('.panel')];
  const tabs = [...document.querySelectorAll('.tab')];
  const tooltip = document.getElementById('tooltip');
  const tips = JSON.parse(document.getElementById('tips').textContent);
  let current = null;
  let owner = null;

  root.classList.add('js');

  /* ---------- abas por hash: #WHM, #WHM-sem, #hold, #config ---------- */
  function resolve(hash) {
    const id = decodeURIComponent(hash.replace(/^#/, ''));
    const direct = panels.find(p => p.dataset.panel.toLowerCase() === id.toLowerCase());
    if (direct) return { panel: direct, target: null };
    const target = id && document.getElementById(id);
    const panel = target && target.closest('.panel');
    return panel ? { panel, target } : null;
  }

  // posição de leitura de cada aba, para voltar ao mesmo lugar
  const positions = new Map();

  // abre o que estiver recolhido em volta (ou dentro) do destino
  function reveal(target) {
    for (let node = target; node && !node.classList.contains('panel'); node = node.parentElement) {
      if (node.tagName === 'DETAILS') node.open = true;
    }
    const inner = target.querySelector(':scope > details.fold');
    if (inner) inner.open = true;
  }

  function route(initial) {
    let found = resolve(location.hash);
    if (!found) {
      // "#conteudo" (pular para o conteúdo) não troca de aba
      if (current) return;
      found = { panel: panels[0], target: null };
    }
    const { panel, target } = found;
    const changed = panel !== current;
    hideTip();
    setTop();
    if (changed) {
      if (current) positions.set(current, window.scrollY);
      current = panel;
      panels.forEach(p => p.classList.toggle('active', p === panel));
      tabs.forEach(t => {
        if (t.dataset.tab === panel.dataset.panel) {
          t.setAttribute('aria-current', 'page');
          // só rola a faixa de abas na horizontal, nunca a página
          const strip = t.parentElement;
          strip.scrollLeft = t.offsetLeft - strip.offsetLeft - (strip.clientWidth - t.offsetWidth) / 2;
        } else {
          t.removeAttribute('aria-current');
        }
      });
      const role = [...panel.classList].find(c => c.startsWith('role-')) || '';
      document.body.className = role;
      const name = panel.dataset.panel === 'config' ? 'Configuração' : panel.dataset.panel;
      document.title = `${name} · Barras de controle FFXIV`;
    }
    const need = target && (target.closest('.only-on') ? 'on' : target.closest('.only-off') ? 'off' : null);
    if (need && need !== root.dataset.plugin) applyMode(need);
    measurePicker(panel);
    if (target) {
      reveal(target);
      requestAnimationFrame(() => {
        target.scrollIntoView({ block: 'start' });
        spy();
      });
    } else if (changed && !initial) {
      window.scrollTo({ top: positions.get(panel) || 0, behavior: 'instant' });
    }
    requestAnimationFrame(spy);
  }

  /* ---------- nível sincronizado (barras) e faixas do guia ---------- */
  const option = (panel, group, level) =>
    panel.querySelector(`.${group}-options input[value="${level}"]`);

  // barras e listas: tudo o que tem data-lv segue o seletor da aba
  function showLevel(panel, level) {
    const input = option(panel, 'nivel', level);
    if (!input) return;
    input.checked = true;
    panel.querySelectorAll('[data-lv]').forEach(node => {
      node.hidden = !node.dataset.lv.split(' ').includes(level);
    });
  }

  function showBand(panel, level) {
    const input = option(panel, 'faixa', level);
    if (!input) return;
    input.checked = true;
    panel.querySelectorAll('.level-panel').forEach(node => {
      node.classList.toggle('active', node.dataset.band === level);
    });
  }

  // bloco que está sendo lido logo abaixo do seletor fixo
  function readingBlock(panel) {
    const picker = panel.querySelector('.level-picker');
    if (!picker) return null;
    const line = picker.getBoundingClientRect().bottom + 40;
    let best = null;
    let bestTop = -Infinity;
    panel.querySelectorAll('.section, .blocks > .block, .cure-column, .bar-card, .lesson, .mini-hold, .sources')
      .forEach(node => {
        if (!node.getClientRects().length) return;
        const top = node.getBoundingClientRect().top;
        if (top <= line && top >= bestTop) { best = node; bestTop = top; }
      });
    return best;
  }

  // `keep` é o elemento que deve continuar no mesmo lugar da tela
  function setLevel(panel, level, keep) {
    hideTip();
    const anchor = keep || readingBlock(panel);
    const before = anchor && anchor.getBoundingClientRect().top;
    showLevel(panel, level);
    showBand(panel, level);
    if (anchor) {
      const delta = anchor.getBoundingClientRect().top - before;
      if (Math.abs(delta) > 1) window.scrollBy({ top: delta, behavior: 'instant' });
    }
    requestAnimationFrame(spy);
  }

  /* ---------- plugin ligado / desligado (vale para todos os jobs) ---------- */
  const STORE = 'xhb-plugin';

  function applyMode(mode) {
    root.dataset.plugin = mode;
    requestAnimationFrame(() => spy());
    document.querySelectorAll(`.plugin-options input[value="${mode}"]`)
      .forEach(input => { input.checked = true; });
    document.querySelectorAll('[data-label-off]').forEach(node => {
      if (!node.dataset.labelOn) node.dataset.labelOn = node.getAttribute('aria-label');
      node.setAttribute('aria-label', mode === 'off' ? node.dataset.labelOff : node.dataset.labelOn);
    });
  }

  function savedMode() {
    try {
      return localStorage.getItem(STORE) === 'off' ? 'off' : 'on';
    } catch {
      return 'on'; // armazenamento bloqueado pelo navegador
    }
  }

  // escolha feita no controle: guarda e mantém o ponto de leitura
  function chooseMode(panel, mode) {
    hideTip();
    const anchor = readingBlock(panel);
    const section = anchor && anchor.closest('.section');
    const before = anchor && anchor.getBoundingClientRect().top;
    applyMode(mode);
    try { localStorage.setItem(STORE, mode); } catch { /* sem armazenamento */ }
    measurePicker(panel);
    // um hash antigo apontando para algo escondido desfaria a escolha ao recarregar
    const found = resolve(location.hash);
    if (found && found.target && found.target.closest(mode === 'on' ? '.only-off' : '.only-on')) {
      history.replaceState(null, '', `#${found.panel.dataset.panel}`);
    }
    if (!anchor) return;
    // Set 5 e Set 1 ocupam o mesmo lugar: o ponto de leitura passa de um ao outro
    const stand = !anchor.getClientRects().length && anchor.dataset.twin
      ? document.getElementById(anchor.dataset.twin) : anchor;
    if (stand && stand.getClientRects().length) {
      const delta = stand.getBoundingClientRect().top - before;
      if (Math.abs(delta) > 1) window.scrollBy({ top: delta, behavior: 'instant' });
      return;
    }
    // o trecho que estava na tela sumiu: vai para a seção equivalente
    const id = panel.dataset.panel;
    let target = section;
    if (section && !section.getClientRects().length) {
      target = document.getElementById(`${id}-${mode === 'on' ? 'ligado' : 'sem'}`);
    }
    if (target) target.scrollIntoView({ block: 'start' });
  }

  window.addEventListener('storage', e => {
    if (e.key === STORE) applyMode(savedMode());
  });

  document.addEventListener('change', e => {
    const input = e.target.closest('.segmented input');
    if (!input) return;
    if (input.closest('.plugin-options')) {
      chooseMode(input.closest('.panel'), input.value);
      return;
    }
    const keep = input.closest('.faixa-options') ? input : null;
    setLevel(input.closest('.panel'), input.value, keep);
  });
  document.addEventListener('click', e => {
    const link = e.target.closest('[data-set-level]');
    if (link) setLevel(link.closest('.panel'), link.dataset.setLevel, link);
    // a faixa já marcada não dispara "change", mas também deve ajustar as barras
    const band = e.target.closest('.faixa-options input');
    if (band) setLevel(band.closest('.panel'), band.value, band);
  });

  // alturas reais do topo e do seletor fixos, usadas pelas âncoras
  function setTop() {
    root.style.setProperty('--top', `${document.querySelector('.topbar').offsetHeight}px`);
  }

  function measurePicker(panel) {
    const picker = panel.querySelector('.level-picker');
    if (picker && picker.offsetHeight) {
      panel.style.setProperty('--picker', `${picker.offsetHeight}px`);
    }
  }

  const sizes = new ResizeObserver(() => {
    setTop();
    if (current) measurePicker(current);
  });
  document.querySelectorAll('.topbar, .level-picker').forEach(node => sizes.observe(node));

  /* ---------- trechos recolhíveis (estado lembrado) ---------- */
  function readStore(key, fallback) {
    try {
      return JSON.parse(localStorage.getItem(key)) ?? fallback;
    } catch {
      return fallback;
    }
  }
  function writeStore(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* sem armazenamento */ }
  }

  const FOLDS = 'xhb-folds';
  const folds = readStore(FOLDS, {});
  document.querySelectorAll('details.fold').forEach(node => {
    const saved = folds[node.dataset.fold];
    node.open = typeof saved === 'boolean' ? saved : node.dataset.default !== 'closed';
  });
  // só o clique (ou Enter/Espaço) do usuário é lembrado; saltos e impressão não
  document.addEventListener('click', e => {
    const summary = e.target.closest('details.fold > summary');
    if (!summary) return;
    const node = summary.parentElement;
    setTimeout(() => {
      const key = node.dataset.fold;
      folds[key] = node.open;
      writeStore(FOLDS, folds);
      document.querySelectorAll(`details.fold[data-fold="${key}"]`)
        .forEach(other => { other.open = node.open; });
      spy();
    });
  });

  /* ---------- índice lateral: destaca onde você está ---------- */
  let pinned = null; // destino do último salto, para blocos lado a lado
  let spied = '';

  function tocTargets(panel) {
    return [...panel.querySelectorAll('.toc a')]
      .map(link => document.getElementById(link.getAttribute('href').slice(1)))
      .filter(node => node && node.getClientRects().length);
  }

  function readingTarget(panel) {
    const picker = panel.querySelector('.level-picker');
    const fixed = picker ? picker.getBoundingClientRect().bottom
      : document.querySelector('.topbar').offsetHeight;
    const line = fixed + 48;
    const targets = tocTargets(panel);
    let best = null;
    let bestTop = -Infinity;
    targets.forEach(node => {
      const top = node.getBoundingClientRect().top;
      // entre blocos na mesma altura vale o primeiro
      if (top <= line && top > bestTop + 4) { best = node; bestTop = top; }
    });
    const pin = targets.includes(pinned) ? pinned.getBoundingClientRect().top : null;
    if (window.innerHeight + window.scrollY >= root.scrollHeight - 4) {
      // fim da página: os últimos trechos não chegam ao topo
      if (pin !== null && pin < window.innerHeight) return pinned;
      return targets.at(-1) || best;
    }
    if (pin !== null && best && Math.abs(pin - bestTop) < 8) return pinned;
    return best;
  }

  function markCurrent(container, id) {
    container.querySelectorAll('a').forEach(link => {
      if (link.getAttribute('href') === `#${id}`) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    });
  }

  function spy() {
    if (!current) return;
    const nav = current.querySelector('.toc');
    if (!nav) return;
    const target = readingTarget(current);
    spied = target ? target.id : '';
    markCurrent(nav, spied);
    // mantém o item atual visível dentro do índice, sem rolar a página
    const link = nav.querySelector('[aria-current]');
    if (link && nav.clientHeight) {
      const box = link.getBoundingClientRect();
      const frame = nav.getBoundingClientRect();
      if (box.top < frame.top + 8) nav.scrollTop -= frame.top + 8 - box.top;
      else if (box.bottom > frame.bottom - 8) nav.scrollTop += box.bottom - frame.bottom + 8;
    }
    toTop.hidden = window.scrollY < 700;
  }

  let queued = false;
  window.addEventListener('scroll', () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; spy(); });
  }, { passive: true });
  window.addEventListener('resize', () => spy());

  /* ---------- menu "Seções" (telas estreitas) ---------- */
  const menu = document.getElementById('menu');
  const menuButton = document.querySelector('.menu-button');
  const toTop = document.querySelector('.to-top');

  menuButton.addEventListener('click', () => {
    const nav = current.querySelector('.toc');
    if (!nav) return;
    hideTip();
    spy();
    const list = nav.querySelector('.toc-list').cloneNode(true);
    menu.querySelector('.sheet-list').replaceChildren(list);
    const name = current.dataset.panel === 'config' ? 'Configuração' : current.dataset.panel;
    menu.querySelector('h2').textContent = `Seções · ${name}`;
    root.classList.add('menu-open');
    menuButton.setAttribute('aria-expanded', 'true');
    menu.showModal();
    const active = list.querySelector('[aria-current]') || list.querySelector('a');
    active.focus({ preventScroll: true });
    active.scrollIntoView({ block: 'nearest' });
  });

  function closeMenu() {
    if (menu.open) menu.close();
  }
  menu.addEventListener('close', () => {
    root.classList.remove('menu-open');
    menuButton.setAttribute('aria-expanded', 'false');
  });
  menu.addEventListener('click', e => {
    // o próprio <dialog> só recebe cliques fora do conteúdo
    if (e.target === menu || e.target.closest('.sheet-close')) closeMenu();
  });
  window.matchMedia('(min-width: 1280px)').addEventListener('change', closeMenu);

  // salto pelo índice ou pelo menu: leva o foco junto e marca o destino
  document.addEventListener('click', e => {
    const link = e.target.closest('.toc a, .sheet-list a');
    if (!link || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const target = document.getElementById(link.getAttribute('href').slice(1));
    if (!target) return;
    pinned = target;
    root.classList.remove('menu-open');
    closeMenu();
    const same = link.getAttribute('href') === location.hash;
    setTimeout(() => {
      if (same) route(false);
      requestAnimationFrame(() => {
        target.setAttribute('tabindex', '-1');
        target.classList.add('landed');
        target.focus({ preventScroll: true });
        spy();
        setTimeout(() => target.classList.remove('landed'), 1400);
      });
    });
  });

  toTop.addEventListener('click', () => {
    pinned = null;
    window.scrollTo({ top: 0, behavior: 'instant' });
    document.getElementById('conteudo').focus({ preventScroll: true });
  });

  // tocar na aba em que você já está volta ao topo dela
  document.addEventListener('click', e => {
    const tab = e.target.closest('.tab, .brand');
    if (!tab || !current) return;
    const name = tab.dataset.tab || 'config';
    if (name === current.dataset.panel) {
      requestAnimationFrame(() => window.scrollTo({ top: 0, behavior: 'instant' }));
    }
  });

  /* ---------- atalhos: 0 = Configuração, 1–5 = jobs ---------- */
  const SHORTCUTS = 'xhb-shortcuts';
  let shortcuts = readStore(SHORTCUTS, true) !== false;
  const boxes = document.querySelectorAll('.shortcuts-toggle');
  boxes.forEach(box => {
    box.checked = shortcuts;
    box.addEventListener('change', () => {
      shortcuts = box.checked;
      writeStore(SHORTCUTS, shortcuts);
      boxes.forEach(other => { other.checked = shortcuts; });
    });
  });
  document.addEventListener('keydown', e => {
    if (!shortcuts || e.ctrlKey || e.metaKey || e.altKey || e.repeat || menu.open) return;
    if (e.target.closest('input:not([type="radio"]):not([type="checkbox"]), textarea, select, [contenteditable]')) return;
    if (!/^[0-9]$/.test(e.key) || !tabs[Number(e.key)]) return;
    e.preventDefault();
    location.hash = tabs[Number(e.key)].getAttribute('href');
  });

  window.addEventListener('hashchange', () => route(false));
  applyMode(savedMode());
  // clicar de novo no link do hash atual volta a rolar até ele
  document.addEventListener('click', e => {
    const link = e.target.closest('a[href^="#"]');
    if (link && link.getAttribute('href') === location.hash) route(false);
  });
  route(true);

  /* ---------- dica flutuante ---------- */
  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  }

  function showTip(anchor) {
    const data = tips[anchor.dataset.tip];
    if (!data) return;
    if (owner && owner !== anchor) owner.removeAttribute('aria-describedby');
    owner = anchor;
    const head = el('div', 'tip-head');
    const name = el('strong', '', data.n);
    name.lang = 'en';
    head.append(name);
    const meta = el('div', 'tip-meta');
    meta.innerHTML = data.b; // HTML do chip, gerado pelo build.py
    if (data.t) meta.append(el('span', 'tag', data.t));
    if (data.r) meta.append(el('span', 'tag', 'Role action'));
    const parts = [head, meta];
    if (data.s) parts.push(el('p', 'tip-status', data.s));
    if (data.a && root.dataset.plugin !== 'off') parts.push(el('p', 'tip-anchor', `O plugin substitui este botão: ${data.a}`));
    if (data.d) {
      const desc = el('p', 'tip-desc', data.d);
      desc.lang = 'en';
      parts.push(desc);
    }
    tooltip.replaceChildren(...parts);
    tooltip.hidden = false;
    anchor.setAttribute('aria-describedby', 'tooltip');
    place(anchor);
  }

  function place(anchor) {
    const box = (anchor.querySelector('.frame') || anchor).getBoundingClientRect();
    const tip = tooltip.getBoundingClientRect();
    const width = root.clientWidth;
    const left = Math.max(8, Math.min(box.left + box.width / 2 - tip.width / 2, width - tip.width - 8));
    let top = box.bottom + 10;
    if (top + tip.height > window.innerHeight - 8 && box.top - tip.height - 10 > 8) {
      top = box.top - tip.height - 10;
    }
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
  }

  function hideTip() {
    tooltip.hidden = true;
    if (owner) owner.removeAttribute('aria-describedby');
    owner = null;
  }

  document.addEventListener('pointerover', e => {
    if (e.pointerType === 'touch') return;
    const anchor = e.target.closest('[data-tip]');
    if (anchor) showTip(anchor);
  });
  document.addEventListener('pointerout', e => {
    if (e.pointerType === 'touch') return;
    const anchor = e.target.closest('[data-tip]');
    if (anchor && !anchor.contains(e.relatedTarget)) hideTip();
  });
  document.addEventListener('focusin', e => {
    const anchor = e.target.closest('[data-tip]');
    if (anchor) showTip(anchor);
  });
  document.addEventListener('focusout', hideTip);
  document.addEventListener('pointerdown', e => {
    if (!e.target.closest('[data-tip]')) hideTip();
  });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') hideTip(); });
  // ao navegar com Tab a página rola: a dica do item focado acompanha
  window.addEventListener('scroll', () => {
    if (owner && owner === document.activeElement) place(owner);
    else hideTip();
  }, { passive: true });
  window.addEventListener('resize', hideTip);

  /* ---------- copiar macros ---------- */
  const announcer = el('p', 'sr');
  announcer.setAttribute('aria-live', 'polite');
  document.body.append(announcer);

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch { /* sem permissão: tenta o método antigo */ }
    const area = el('textarea', 'copy-buffer');
    area.value = text;
    area.setAttribute('readonly', '');
    document.body.append(area);
    area.select();
    let done = false;
    try { done = document.execCommand('copy'); } catch { done = false; }
    area.remove();
    return done;
  }

  const timers = new WeakMap();

  document.addEventListener('click', async e => {
    const button = e.target.closest('.copy');
    if (!button) return;
    const block = button.closest('.macro');
    const code = block.querySelector('code');
    const done = await copyText(code.textContent);
    button.focus({ preventScroll: true });
    if (!done) {
      // último recurso: deixa o texto selecionado para copiar com o teclado
      getSelection().selectAllChildren(code);
    }
    const label = button.querySelector('.copy-label');
    const title = block.querySelector('.macro-title').textContent;
    label.textContent = done ? 'Copiado!' : 'Selecionado: Ctrl+C';
    button.classList.toggle('done', done);
    // marca os blocos já copiados, para não se perder entre várias macros
    if (done) block.classList.add('was-copied');
    announcer.textContent = done ? `Copiado: ${title}` : `Selecionado: ${title}. Pressione Ctrl+C`;
    clearTimeout(timers.get(button));
    timers.set(button, setTimeout(() => {
      label.textContent = 'Copiar';
      button.classList.remove('done');
      announcer.textContent = '';
    }, done ? 2000 : 6000));
  });

  /* ---------- impressão: abre o que estiver recolhido ---------- */
  const closed = new Set(); // acumula: o navegador pode avisar mais de uma vez
  window.addEventListener('beforeprint', () => {
    document.querySelectorAll('details:not([open])').forEach(d => { closed.add(d); d.open = true; });
    closeMenu();
    hideTip();
  });
  window.addEventListener('afterprint', () => {
    closed.forEach(d => { d.open = false; });
    closed.clear();
  });
})();
