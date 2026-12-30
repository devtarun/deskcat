// The landing page: measures itself, passes on what the visitor does, and draws what the cat's own
// Python (worker.js, tools/stage.py) says. Nothing here decides what the cat does.
{
  const $ = id => document.getElementById(id), root = document.documentElement;
  const rand = (a, b) => a + Math.random() * (b - a), clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const calm = matchMedia('(prefers-reduced-motion: reduce)');

  // --- drawing -------------------------------------------------------------------------
  const cell = Object.fromEntries(SHEET.poses.map((p, i) => [p, [i % SHEET.cols, Math.floor(i / SHEET.cols)]]));
  function pose(el, name) {
    if (el.pose === name) return;
    el.pose = name;
    el.style.setProperty('--c', cell[name][0]);
    el.style.setProperty('--r', cell[name][1]);
  }

  const file = coat => `url(art/${coat.toLowerCase().replace(' ', '-')}.png)`;
  $('coatlist').innerHTML = SHEET.coats.map(c =>
    `<button type="button" data-coat="${c}"><i class="cat" style="--sheet:${file(c)}"></i><span>${c}</span></button>`).join('');
  let coat;
  function wear(name) {
    coat = name;
    root.style.setProperty('--sheet', file(coat));
    for (const b of $('coatlist').children) b.setAttribute('aria-pressed', b.dataset.coat === coat);
    try { localStorage.setItem('coat', coat) } catch {}
  }
  let saved;
  try { saved = localStorage.getItem('coat') } catch {}
  wear(SHEET.coats.includes(saved) ? saved : 'Ginger');

  const reels = [...document.querySelectorAll('.cat[data-f]')].map(el => ({ el, frames: el.dataset.f.split(' '), ms: +el.dataset.ms }));
  const seen = new Set();
  const watcher = new IntersectionObserver(es => es.forEach(e => e.isIntersecting ? seen.add(e.target) : seen.delete(e.target)));
  for (const r of reels) { pose(r.el, r.frames[0]); watcher.observe(r.el); }

  // --- the wallpaper --------------------------------------------------------------------
  const SKIES = {
    day: { sky: ['#4fb0f2', '#74c4fa', '#9ad8ff', '#c9ecff'], cloud: ['#ffffff', '#dff2ff'], hills: [['#8fce7a', '#7bbd6b'], ['#63b058', '#4f9a4c'], ['#3f8a44', '#33763c']] },
    night: { sky: ['#101a3c', '#18264f', '#233768', '#345083'], cloud: ['#40598c', '#344b7c'], hills: [['#2b5560', '#254a57'], ['#1f434b', '#1a3a43'], ['#163239', '#122a31']], stars: true },
    dusk: { sky: ['#2c2350', '#46306a', '#74427a', '#b85f74'], cloud: ['#8d5583', '#74477a'], hills: [['#4c4a6e', '#434163'], ['#37395a', '#30314f'], ['#282b45', '#232b3f']], stars: true },
  };
  const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];
  function paint(canvas) {
    const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
    const S = SKIES[canvas.dataset.sky === 'dusk' ? 'dusk' : dark ? 'night' : 'day'];
    const w = Math.ceil(canvas.clientWidth / 4), h = Math.ceil(canvas.clientHeight / 4);
    if (!w || !h) return;
    canvas.width = w; canvas.height = h;
    const c = canvas.getContext('2d'), img = c.createImageData(w, h), land = Math.min(80, h * .4);
    const sky = S.sky.map(rgb), cloud = S.cloud.map(rgb), hills = S.hills.map(p => p.map(rgb));
    const ridge = [
      x => h - land * (.72 + .2 * Math.sin(x / 43 + 1)),
      x => h - land * (.46 + .2 * Math.sin(x / 61 + 3.4)),
      x => h - land * (.2 + .1 * Math.sin(x / 37 + 5))];
    const puffs = [];
    const places = w < 215 ? [[.86, .86, .9]] : canvas.dataset.sky === 'dusk' ? [[.6, .1, .8], [.9, .2, 1]] : [[.56, .2, .8], [.74, .36, 1.1], [.99, .34, .9]];
    for (const [fx, fy, size] of places) // clear of the words
      for (const [dx, dy, r] of [[-15, 2, 6], [-6, -3, 9], [6, -1, 8], [16, 3, 5]])
        puffs.push([fx * w + dx * size, fy * (h - land) + dy * size, r * size, fy * (h - land) + 5 * size]);
    for (let x = 0; x < w; x++) {
      const tops = ridge.map(f => Math.round(f(x)));
      for (let y = 0; y < h; y++) {
        const grain = (BAYER[y % 4 * 4 + x % 4] + .5) / 16;
        let k = sky[clamp(Math.floor(y / (h - land * .6) * 3 + grain), 0, 3)];
        if (S.stars && y < h * .13 && (x * 7919 + y * 104729) % 641 === 0) k = [255, 246, 214];
        for (const [px, py, r, base] of puffs)
          if (y < base && (x - px) ** 2 + (y - py) ** 2 < r * r) { k = cloud[y > base - 3 ? 1 : 0]; if (y <= base - 3) break; }
        tops.forEach((t, i) => { if (y >= t) k = hills[i][(y - t) / 26 + grain > 1 ? 1 : 0]; });
        img.data.set([...k, 255], (y * w + x) * 4);
      }
    }
    c.putImageData(img, 0, 0);
  }
  const papers = [...document.querySelectorAll('.paper')], repaint = () => papers.forEach(paint);
  const sizer = new ResizeObserver(es => es.forEach(e => paint(e.target)));
  papers.forEach(p => sizer.observe(p));
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', repaint);
  const themer = new MutationObserver(repaint);
  themer.observe(root, { attributes: true, attributeFilter: ['data-theme'] });

  // --- the ropes ------------------------------------------------------------------------
  const knob = new Image(), trees = [...document.querySelectorAll('.tree')];
  const swinging = document.querySelector('[data-for~=dangle] .tree');
  function string(tree, points) { // in cells, from the hook
    const c = tree.querySelector('canvas').getContext('2d');
    c.clearRect(0, 0, 48, 24); c.fillStyle = '#6b5a50';
    for (let i = 1; i < points.length; i++) for (let j = 0; j <= 8; j++) {
      const [a, b] = [points[i - 1], points[i]];
      c.fillRect(Math.floor(24 + a[0] + (b[0] - a[0]) * j / 8), Math.floor(a[1] + (b[1] - a[1]) * j / 8), 1, 1);
    }
    const [x, y] = points.at(-1);
    c.drawImage(knob, Math.round(24 + x) - 4, Math.round(y) - 4);
  }
  knob.onload = () => trees.forEach(t => string(t, [0, 1, 2, 3].map(i => [0, i * 19 / 3])));
  knob.src = 'art/knob.png';
  trees.forEach(t => watcher.observe(t));

  // --- the cat: everything it does is decided by the Python in worker.js ---------------------
  const BAR = 56, body = $('cat'), sprite = body.firstElementChild, me = $('me'), say = $('say'), box = $('askbox');
  const home = document.querySelector('.things'), prop = name => home.querySelector('.' + name);
  const shell = document.querySelector('.terminal'), icons = [...document.querySelectorAll('.taskbar img')];
  const floor = () => innerHeight - BAR;
  // As big as the furniture while that is in view, and smaller among the words.
  const size = () => innerWidth > 600 && scrollY < innerHeight * .4 ? 4 : 2;
  const mouse = { x: innerWidth / 2, y: 0, at: 0 }, pictures = new Map();
  let worker = null, awake = false, waiting = false, last = 0, events = [], drawn = null, minimised = 0;
  const tell = (...event) => { if (awake) events.push(event); };

  // Where a thing stands, if the cat could walk up to it: on the taskbar, and drawn to its scale.
  function spot(name, cells, ground) {
    const r = prop(name).getBoundingClientRect(), s = r.width / cells, x = r.left + r.width / 2;
    return s === size() && Math.abs(r.top + ground * s - floor()) < 8 && x < innerWidth ? x : null;
  }
  function treeAt() {
    const r = prop('tree').getBoundingClientRect();
    return { x: r.left + r.width / 2, s: r.width / 52, foot: r.top + 59 * r.width / 52 };
  }
  function look() {
    const tree = treeAt(), r = shell.getBoundingClientRect(), min = shell.querySelector('.min').getBoundingClientRect();
    return {
      width: innerWidth, floor: floor(), scale: size(), cursor: [mouse.x, mouse.y], idle: (performance.now() - mouse.at) / 1000,
      hour: new Date().getHours(), windows: r.width && !minimised ? [[1, r.left, r.top, r.right, r.bottom, min.left + min.width / 2]] : [],
      icons: icons.map(i => { const b = i.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }),
      house: spot('house', 52, 51), tree: spot('tree', 52, 59), food: spot('food', 20, 12), water: spot('water', 20, 12),
      rope: seen.has(prop('tree')) ? [tree.x, tree.s] : null, card: seen.has(swinging), greet: scrollY < innerHeight * .4,
    };
  }

  function draw(canvas, name) {
    if (canvas.shows === name) return;
    const image = pictures.get(name);
    canvas.shows = name;
    canvas.width = image.width; canvas.height = image.height;
    canvas.getContext('2d').putImageData(image, 0, 0);
  }
  const spare = document.createElement('canvas');
  function furnish(name, picture) {
    const img = prop(name);
    if (img.shows === picture) return;
    draw(spare, img.shows = picture);
    img.src = spare.toDataURL();
  }
  const put = (el, x, y, rest = '') => { el.style.transform = `translate(${x}px,${y}px)${rest}`; };
  function effects(list, s) {
    const layer = $('fx');
    while (layer.children.length < list.length) layer.append(document.createElement('i'));
    [...layer.children].forEach((el, i) => {
      el.hidden = i >= list.length;
      if (el.hidden) return;
      const [kind, x, y, k] = list[i], [w, h] = SHEET.props[kind];
      if (el.kind !== kind + s) { el.kind = kind + s; el.style.cssText = `width:${w * s}px;height:${h * s}px;background-image:url(art/${kind}.png)`; }
      put(el, x - w * s / 2, y - h * s / 2, ` scale(${k})`);
    });
  }
  function speak(message) {
    const words = message ? [message.title, message.detail, message.button].join('\n') : '';
    if (say.words !== words) {
      say.words = words;
      say.hidden = !message;
      say.textContent = message ? message.title : '';
      if (!message) return;
      const add = (tag, name, text) => { const el = document.createElement(tag); el.className = name; el.textContent = text; say.append(el); return el; };
      if (message.detail) add('span', message.ok ? 'good' : 'bad', message.detail);
      if (message.button) add('button', 'choice', message.button).type = 'button';
      const x = add('button', 'x', '');
      x.type = 'button'; x.setAttribute('aria-label', 'Dismiss');
    }
    if (message) above(say, message.x, message.y - 12);
  }
  function above(el, x, y) {
    const w = el.offsetWidth, h = el.offsetHeight;
    put(el, Math.round(clamp(x - w / 2, 8, innerWidth - w - 8)), Math.round(Math.max(8, y - h)));
  }

  function show(out) {
    const s = size(), [name, x, y, face] = out.cat, [ball, bx, by] = out.ball;
    for (const [key, [w, h, data]] of Object.entries(out.pictures))
      pictures.set(key, new ImageData(Uint8ClampedArray.from(atob(data), c => c.charCodeAt(0)), w, h));
    drawn = out;
    sprite.hidden = true; me.hidden = false;
    body.style.setProperty('--s', s);
    draw(me, name);
    me.style.transform = face < 0 ? 'scaleX(-1)' : '';
    put(body, Math.round(x), Math.round(y));
    const el = $('ball');
    draw(el, ball);
    el.style.width = el.style.height = 10 * s + 'px';
    put(el, Math.round(bx - 5 * s), Math.round(by - 9 * s));
    for (const n of ['house', 'food', 'water']) furnish(n, out[n]);
    if (out.rope.length) string(prop('tree'), out.rope);
    if (out.card.length) string(swinging, out.card);
    effects(out.held ? [...out.fx, [...out.held, 1]] : out.fx, s);
    // The cat eats from behind the bowl, so for as long as that takes there is one in front.
    const dish = $('dish'), meal = { eat: 'food', drink: 'water' }[out.doing];
    dish.hidden = !meal;
    if (meal) {
      const from = prop(meal), r = from.getBoundingClientRect();
      if (dish.src !== from.src) dish.src = from.src;
      dish.style.width = r.width + 'px';
      put(dish, r.left, r.top);
    }
    icons.forEach((icon, i) => icon.style.visibility = out.toy && out.toy[0] === i ? 'hidden' : '');
    $('toy').hidden = !out.toy;
    if (out.toy) {
      const icon = icons[out.toy[0]], r = icon.getBoundingClientRect();
      if ($('toy').src !== icon.src) $('toy').src = icon.src;
      $('toy').style.width = r.width + 'px'; $('toy').style.height = r.height + 'px';
      put($('toy'), Math.round(out.toy[1] - r.width / 2), Math.round(out.toy[2] - r.height / 2));
    }
    speak(out.say);
    if (!box.hidden) above(box, x + 28 * s, y + 12 * s);
    if (out.reply) { $('reply').textContent = out.reply[0]; $('reply').className = out.reply[1] ? 'heard' : ''; }
    if (out.minimise) minimise(true);
    label(out.resting ? 'Wake up' : 'Nap time');
  }
  // What the cat minimises comes back by itself.
  function minimise(on) {
    clearTimeout(minimised);
    shell.classList.toggle('mini', on);
    minimised = setTimeout(() => on ? minimise(false) : minimised = 0, on ? 6000 : 400);
  }

  function tick(ms) {
    requestAnimationFrame(tick);
    if (!calm.matches && !drawn?.resting) for (const r of reels) if (seen.has(r.el)) {
      const name = r.frames[Math.floor(ms / r.ms) % r.frames.length];
      if (name === 'reach2' && r.el.pose !== name) tell('card_hit', rand(90, 150), -40);
      pose(r.el, name);
    }
    if (!awake || waiting || ms - last < (drawn?.asleep && !events.length ? 95 : 30)) return;
    waiting = true;
    const view = look();
    if (!drawn) view.x = innerWidth * .42;
    worker.postMessage({ turn: JSON.stringify([(ms - last) / 1000, view, events]) });
    last = ms; events = [];
  }
  requestAnimationFrame(tick);

  // --- waking up ------------------------------------------------------------------------
  const label = text => { const b = $('nap').querySelector('span'); if (b.textContent !== text) { b.textContent = text; $('nap').setAttribute('aria-label', text); } };
  function lost(why) { // the page reads just as well with the cat asleep
    console.warn('The cat stays asleep:', why);
    worker?.terminate();
    awake = false; worker = null; drawn = null;
    for (const el of [me, say, box, $('toy'), $('dish'), $('nap')]) el.hidden = true;
    icons.forEach(i => i.style.visibility = '');
    $('fx').textContent = '';
    sprite.hidden = false;
  }
  function wake() {
    if (worker) return;
    label('Waking up');
    const disk = location.protocol === 'file:'; // where pages may not read the files beside them
    const base = disk ? 'https://cdn.jsdelivr.net/pyodide/v0.29.0/full/' : new URL('pyodide/', location.href).href;
    try { worker = new Worker(disk ? URL.createObjectURL(new Blob([`(${deskcat})()`])) : 'worker.js'); }
    catch (e) { return lost(e); }
    worker.onerror = e => lost(e.message);
    worker.onmessage = ({ data }) => {
      if (data.error) return lost(data.error);
      if (data.ready) { awake = true; last = performance.now(); mouse.at = last; return tell('wear', coat); }
      waiting = false;
      show(JSON.parse(data.drawn));
    };
    worker.postMessage({ base, source: SOURCE });
  }
  body.style.setProperty('--s', size());
  pose(sprite, 'sleep0');
  const settle = () => { if (!drawn) { body.style.setProperty('--s', size()); put(body, Math.round(innerWidth * .42 - 28 * size()), Math.round(floor() - 48 * size())); } };
  settle();
  addEventListener('resize', settle); addEventListener('scroll', settle, { passive: true });
  label('Wake up');
  if (!calm.matches && !navigator.connection?.saveData) document.readyState === 'complete' ? wake() : addEventListener('load', wake);

  // --- the visitor -----------------------------------------------------------------------
  $('nap').onclick = () => awake ? tell('rest', !drawn?.resting) : wake();
  addEventListener('pointermove', e => { mouse.x = e.clientX; mouse.y = e.clientY; });
  for (const type of ['pointermove', 'pointerdown', 'keydown', 'scroll']) addEventListener(type, () => mouse.at = performance.now(), { passive: true });

  // Follow a press until it ends. Reports drags, and the speed it was let go at.
  function drag(el, { start, move, end }) {
    let from = null, on = false, trail = [];
    el.addEventListener('pointerdown', e => {
      if (e.button) return;
      from = [e.clientX, e.clientY]; on = false; trail = [];
      el.setPointerCapture(e.pointerId);
    });
    el.addEventListener('pointermove', e => {
      if (!from) return;
      if (!on && Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 6) { on = true; start(...from); }
      if (on) { trail = [...trail, [e.clientX, e.clientY, e.timeStamp]].slice(-5); move(e.clientX, e.clientY); }
    });
    const stop = e => {
      if (!from) return;
      from = null;
      if (!on) return;
      el.dragged = true; setTimeout(() => el.dragged = false);
      const a = trail[0], b = trail.at(-1), t = (b[2] - a[2]) / 1000;
      const still = !t || e.timeStamp - b[2] > 90;
      end(still ? 0 : (b[0] - a[0]) / t, still ? 0 : (b[1] - a[1]) / t);
    };
    el.addEventListener('pointerup', stop);
    el.addEventListener('pointercancel', stop);
  }
  let pair = 0, paired = -9e9, opening = 0, near = false;
  $('pet').onclick = e => {
    if (e.currentTarget.dragged || !awake) return;
    if (drawn?.say) return tell('click');
    tell('click');
    // Two clicks open the box, but five are for a belly rub, so wait to see if there are more.
    pair = e.timeStamp - paired < 400 ? pair + 1 : 1; paired = e.timeStamp;
    clearTimeout(opening);
    if (pair === 2) opening = setTimeout(ask, 400);
  };
  $('pet').addEventListener('pointermove', e => {
    if (!e.buttons && e.pointerType !== 'touch') tell('rub', Math.abs(e.movementX) + Math.abs(e.movementY));
  });
  drag($('pet'), { start: () => tell('grab'), move() {}, end: (vx, vy) => tell('drop', vx, vy) });
  drag($('ball'), {
    start: () => tell('ball_grab'),
    move: (x, y) => tell('ball_move', x, y),
    end: (vx, vy) => tell('ball_drop', vx, vy),
  });
  $('ball').addEventListener('click', () => {
    if (!$('ball').dragged) tell('ball_drop', (drawn?.ball[1] < innerWidth / 2 ? 1 : -1) * 130 * size(), -170 * size());
  });
  for (const name of ['food', 'water']) prop(name).onclick = () => tell('fill', name);
  const line = prop('tree').querySelector('canvas');
  drag(line, {
    start: (x, y) => {
      const r = line.getBoundingClientRect(), s = r.width / 48, end = drawn?.rope.at(-1);
      near = !!end && Math.hypot(x - r.left - (24 + end[0]) * s, y - r.top - end[1] * s) < 11 * s;
    },
    move: (x, y) => { if (near) tell('rope_move', x, y + floor() - treeAt().foot); }, // the cat thinks it stands on the taskbar
    end: (vx, vy) => { if (near) tell('rope_drop', vx, vy); },
  });

  // --- asking for something --------------------------------------------------------------
  function ask() {
    if (!awake || drawn?.doing === 'held') return;
    box.hidden = false;
    tell('asking', true); tell('type', $('wish').value);
    $('wish').focus({ preventScroll: true });
  }
  $('wish').oninput = () => tell('type', $('wish').value);
  $('wish').onblur = () => { if (!box.hidden) { box.hidden = true; tell('asking', false); } };
  $('wish').onkeydown = e => { if (e.key === 'Escape') { $('wish').value = ''; $('wish').blur(); } };
  box.onsubmit = e => {
    e.preventDefault();
    if (!$('reply').classList.contains('heard')) return;
    const text = $('wish').value;
    $('wish').value = '';
    $('wish').blur();
    tell('ask', text);
  };

  // The box in the pictures types to itself.
  watcher.observe($('typed'));
  let row = 0, typed = 99;
  setInterval(() => {
    if (calm.matches || drawn?.resting || !seen.has($('typed'))) return;
    if (++typed > SHEET.says[row][0].length + 34) { row = (row + 1) % SHEET.says.length; typed = 0; }
    const [text, heard] = SHEET.says[row];
    $('typed').textContent = text.slice(0, typed);
    $('heard').textContent = typed >= text.length ? heard : '';
  }, 85);

  // As on the desktop: a message brings up the window it is about, and its cross doesn't.
  say.onclick = e => {
    if (e.target.closest('.choice')) return tell('press');
    const about = !e.target.closest('.x') && drawn?.say?.window;
    tell('dismiss');
    if (!about || !shell.offsetWidth) return;
    if (shell.classList.contains('mini')) minimise(false);
    shell.scrollIntoView({ block: 'center' });
    shell.classList.add('front');
    setTimeout(() => shell.classList.remove('front'), 1200);
  };

  $('coatlist').onclick = e => {
    const b = e.target.closest('button');
    if (b) { wear(b.dataset.coat); tell('wear', coat, true); }
  };
  for (const button of document.querySelectorAll('[data-copies]')) button.onclick = async () => {
    const what = $(button.dataset.copies);
    try { await navigator.clipboard.writeText(what.textContent); button.textContent = 'Copied'; }
    catch { getSelection().selectAllChildren(what); button.textContent = 'Selected'; }
    setTimeout(() => button.textContent = 'Copy', 2000);
  };

  const links = [...document.querySelectorAll('.taskbar a')];
  links.forEach(a => a.setAttribute('aria-label', a.textContent.trim()));
  const places = links.map(a => document.querySelector(a.getAttribute('href')));
  function where() {
    let i = places.findLastIndex(p => p.getBoundingClientRect().top < innerHeight / 2);
    links.forEach((a, j) => j === Math.max(0, i) ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current'));
  }
  addEventListener('scroll', where, { passive: true });
  where();
  const time = () => $('clock').textContent = new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  time(); setInterval(time, 10000);
}
