// Brand Video Studio — shared template engine. Every template: build scenes with STUDIO.scene(), engine handles
// chips (size, pace, style, language, brand), transitions, background, brand pill, captions, music markers and SFX.
(function () {
  const CFG = window.CFG || {};
  const SIZES = { '9:16': [1080, 1920], '1:1': [1080, 1080], '4:5': [1080, 1350], '16:9': [1920, 1080] };
  const [W, H] = SIZES[CFG.size || '9:16'];
  const ORI = H / W > 1.2 ? 'portrait' : (W / H > 1.2 ? 'landscape' : 'square');
  const PACE = { chill: { bpm: 90, shot: 4, tr: 'fade' }, upbeat: { bpm: 112, shot: 2, tr: 'swipe' }, hype: { bpm: 128, shot: 2, tr: 'whip' } }[CFG.pace || 'upbeat'];
  const B = 60 / PACE.bpm, U = Math.min(W, H) / 1080;
  const brand = Object.assign({ name: 'Brand', primary: '#EC4899', secondary: '#F97316', ink: '#16112E', bg: '#FFF7F0', card: '#FFFFFF', on1: '#FFFFFF', dark: false, logo: null }, CFG.brand || {});
  const style = CFG.style || 'corporate';
  document.documentElement.style.fontSize = (10 * U) + 'px';
  const stage = document.createElement('div'); stage.id = 'stage'; document.body.appendChild(stage);
  Object.assign(stage.style, { width: W + 'px', height: H + 'px' }); stage.dataset.style = style; stage.dataset.ori = ORI;
  const rgb=(brand.bg.match(/[0-9a-f]{2}/gi)||['00','00','00']).map(v=>parseInt(v,16));stage.dataset.brandTone=CFG.production?((rgb[0]*.2126+rgb[1]*.7152+rgb[2]*.0722)>160?'light':'dark'):'original';
  const css = stage.style;
  css.setProperty('--c1', brand.primary); css.setProperty('--c2', brand.secondary); css.setProperty('--ink', brand.ink);
  css.setProperty('--bg', brand.bg); css.setProperty('--card', brand.card); css.setProperty('--on1', brand.on1);
  document.body.style.width = W + 'px'; document.body.style.height = H + 'px';

  const cl = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
  const pr = (t, a, d) => d > 0 ? cl((t - a) / d) : (t >= a ? 1 : 0);
  const eo = (p, k = 3) => 1 - Math.pow(1 - cl(p), k), ei = (p, k = 3) => Math.pow(cl(p), k);
  const eio = p => { p = cl(p); return p < .5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2; };
  const back = (p, s = 1.7) => { p = cl(p) - 1; return 1 + p * p * ((s + 1) * p + s); };
  const elastic = p => { p = cl(p); return p === 0 || p === 1 ? p : Math.pow(2, -10 * p) * Math.sin((p * 10 - .75) * (2 * Math.PI / 3)) + 1; };
  function E(tag, cls, parent, html, st) { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; if (st) Object.assign(e.style, st); (parent || stage).appendChild(e); return e; }
  function S(e, o = 1, x = 0, y = 0, s = 1, r = 0) { e.style.opacity = o; e.style.transform = `translate(${x}px,${y}px) scale(${s}) rotate(${r}deg)`; }
  const rem = n => (n * 10 * U) + 'px', px = n => n * U;
  const fmt = n => Math.round(n).toLocaleString('en-US');
  const LANG = CFG.lang || 'en';
  // text in the chosen language: s is a string or {en, ms, zh}. bilingual = English + second line
  function L(s, cls2) {
    if (typeof s === 'string') return s;
    if (LANG === 'bilingual') { const sec = s.ms || s.zh || ''; return `${s.en}<div class="${cls2 || 'sub2'}" style="font-size:.74em;opacity:.8;margin-top:.25em;${s.zh && !s.ms ? 'font-family:Noto Sans CJK SC' : ''}">${sec}</div>`; }
    return s[LANG] || s.en;
  }
  function fit(el, maxW, minRem = 2) { let fs = parseFloat(getComputedStyle(el).fontSize); while (el.scrollWidth > maxW && fs > minRem * 10 * U) { fs -= 2; el.style.fontSize = fs + 'px'; } return el; }
  function kb(img, p, z0 = 1.14, z1 = 1.02, dx = 0, dy = 0) { img.style.transform = `translate(${dx * p}px,${dy * p}px) scale(${z0 + (z1 - z0) * p})`; }
  // kinetic words: wrap each word in a span, animate in with stagger
  function words(el, text) {
    const wrap=value=>String(value||'').split(/(\s+)/).map(w=>/\s+/.test(w)?w:`<span class="kw" style="display:inline-block">${w}</span>`).join('');
    if(text && typeof text==='object'){
      el.innerHTML=wrap(LANG==='bilingual'?text.en:(text[LANG]||text.en));
      if(LANG==='bilingual')E('div','sub2',el,wrap(text.ms||text.zh||''),{fontSize:'.74em',marginTop:'.25em'});
    } else el.innerHTML=wrap(text);
    return [...el.querySelectorAll('.kw')];
  }
  function wordsIn(ws, t, t0, stag = .06, d = .35, kind = 'up') { ws.forEach((w, i) => { const p = pr(t, t0 + i * stag, d); if (kind === 'pop') S(w, cl(p * 3), 0, 0, back(p)); else S(w, eo(p), 0, (1 - eo(p)) * px(40)); }); }

  // ---------------- background per style ----------------
  function bg(parent, opt = {}) {
    parent.classList.add('brand-bg');
    const root = E('div', 'full', parent); const layers = [];
    const c1 = opt.c1 || brand.primary, c2 = opt.c2 || brand.secondary, base = opt.base || brand.bg;
    root.style.background = base;
    if (style === 'flat') {
      [[.15, .12, .55, c1], [.85, .8, .6, c2], [.9, .15, .25, c1]].forEach(([x, y, r, c], i) => { const b = E('div', 'abs', root, null, { left: (x * W - r * W) + 'px', top: (y * H - r * W) + 'px', width: 2 * r * W + 'px', height: 2 * r * W + 'px', borderRadius: '50%', background: c, opacity: .16 }); layers.push([b, i]); });
    } else if (style === 'clay') {
      root.style.background = `linear-gradient(160deg, ${base}, color-mix(in srgb, ${c1} 14%, ${base}))`;
      [[.1, .1, .22, c1], [.92, .55, .18, c2], [.2, .9, .14, c2]].forEach(([x, y, r, c], i) => { const b = E('div', 'abs', root, null, { left: (x * W - r * W) + 'px', top: (y * H - r * W) + 'px', width: 2 * r * W + 'px', height: 2 * r * W + 'px', borderRadius: '50%', background: `radial-gradient(circle at 35% 30%, #fff8, ${c} 45%, color-mix(in srgb, ${c} 70%, #000) 100%)`, opacity: .55, boxShadow: '0 3rem 6rem rgba(0,0,0,.15)' }); layers.push([b, i]); });
    } else if (style === 'anime') {
      root.style.background = `radial-gradient(circle at 50% 45%, color-mix(in srgb, ${c2} 55%, #fff) 0%, ${c1} 70%)`;
      const sl = E('div', 'abs', root, null, { left: -W * .5 + 'px', top: -H * .5 + 'px', width: W * 2 + 'px', height: H * 2 + 'px', background: `repeating-conic-gradient(from 0deg at 50% 50%, rgba(255,255,255,.22) 0deg 1.2deg, transparent 1.2deg 7deg)` }); layers.push([sl, 'spin']);
    } else if (style === 'comic') {
      root.style.background = `radial-gradient(circle at 50% 40%, color-mix(in srgb, ${c2} 35%, #fff), ${c2})`;
      const rays = E('div', 'abs', root, null, { left: -W * .5 + 'px', top: -H * .5 + 'px', width: W * 2 + 'px', height: H * 2 + 'px', background: `repeating-conic-gradient(from 0deg at 50% 50%, rgba(255,255,255,.18) 0deg 10deg, transparent 10deg 20deg)` }); layers.push([rays, 'spin']);
      E('div', 'full', root, null, { backgroundImage: `radial-gradient(rgba(0,0,0,.16) 28%, transparent 30%)`, backgroundSize: `${px(26)}px ${px(26)}px` });
    } else {
      root.style.background = base;
      E('div', 'full', root, null, { background: `radial-gradient(ellipse at 15% 10%, color-mix(in srgb, ${c1} 35%, transparent), transparent 60%), radial-gradient(ellipse at 90% 95%, color-mix(in srgb, ${c2} 28%, transparent), transparent 55%)` });
      E('div', 'full', root, null, { backgroundImage: `repeating-linear-gradient(135deg, rgba(255,255,255,.025) 0 2px, transparent 2px 46px)` });
    }
    root.update = t => layers.forEach(([el, k]) => { if (k === 'spin') el.style.transform = `rotate(${t * 4}deg)`; else el.style.transform = `translate(${Math.sin(t * .5 + k) * px(30)}px,${Math.cos(t * .4 + k * 2) * px(30)}px)`; });
    return root;
  }

  // ---------------- scenes ----------------
  const scenes = []; const SFX = []; const extraDrops = [];
  function scene(nb, build, fn, opt = {}) { const root = E('div', 'sc', stage); const ctx = build(root) || {}; scenes.push(Object.assign({ nb, root, ctx, fn, tr: true, brand: true }, opt)); }
  const swipe = E('div', '', stage); swipe.id = 'fx-swipe'; swipe.style.background = `linear-gradient(90deg, ${brand.secondary}, ${brand.primary})`;
  const flash = E('div', '', stage); flash.id = 'fx-flash';
  let pill = null;
  if (brand.logo) { pill = E('div', '', stage); pill.id = 'brand'; if (brand.logoBg) pill.style.background = brand.logoBg; const im = E('img', '', pill); im.src = brand.logo; }
  const cap = E('div', '', stage); cap.id = 'cap';
  let capTrack = [];
  function captions(list, styleOpt = {}) { capTrack = list; Object.assign(cap.style, styleOpt); }

  function finalize() {
    let sourceAcc=0;
    scenes.forEach(s=>{s.sourceNb=s.nb;s.sourceStart=sourceAcc*B;sourceAcc+=s.nb;s.sourceEnd=sourceAcc*B;});
    if(CFG.production && !CFG.sceneDurations && CFG.template!=='talking-head-remix'){
      const target=Math.round((parseInt(CFG.length||'30s')-2.5)/B),locked=scenes.filter(s=>s.locked).reduce((n,s)=>n+s.nb,0);
      const flex=scenes.filter(s=>!s.locked),weight=flex.reduce((n,s)=>n+s.nb,0),extra=Math.max(0,target-locked-flex.length*2);let remaining=extra;
      flex.forEach((s,i)=>{const share=i===flex.length-1?remaining:Math.floor(extra*s.sourceNb/weight);s.nb=2+share;remaining-=share;});
    }
    let acc = 0; scenes.forEach((s,i) => { if(CFG.sceneDurations?.[i])s.nb=Math.ceil(CFG.sceneDurations[i]/B); s.b0 = acc; s.t0 = acc * B; acc += s.nb; s.t1 = acc * B; });
    window.SCENES=scenes.map(s=>({start:s.t0,end:s.t1,sourceStart:s.sourceStart,sourceEnd:s.sourceEnd,brand:s.brand}));
    window.TOTAL = acc * B;
    if(CFG.production && CFG.captionStyle){cap.dataset.captionStyle=CFG.captionStyle;}
    const breaks = scenes.filter(s => s.musicBreak).map(s => [s.b0, s.b0 + s.nb]);
    const endScene = scenes[scenes.length - 1];
    window.MUSIC = { mood: CFG.music || (CFG.tone === 'funny' ? 'quirky' : (CFG.pace === 'chill' ? 'lofi' : 'house')), bpm: PACE.bpm, beats: acc, drops: scenes.slice(1).filter(s => s.tr).map(s => s.b0).concat(extraDrops), breaks, end: endScene.endHit != null ? endScene.b0 + Math.round(endScene.endHit*endScene.nb/endScene.sourceNb) : acc - 2, intro: scenes[0].musicIntro != null ? Math.round(scenes[0].musicIntro*scenes[0].nb/scenes[0].sourceNb) : 2, tail: 2.5 };
    scenes.slice(1).forEach(s => { if (s.tr) SFX.push({ t: s.t0 - .18, type: PACE.tr === 'fade' ? 'soft' : 'whoosh', realTime:true }); });
    window.SFX = SFX;
    if (pill) { const pos = CFG.logoPos || (ORI === 'portrait' ? 'top-center' : 'top-right'); pill.style.top = rem(CFG.template==='story-from-website' ? (CFG.size==='4:5'?4:ORI==='portrait'?9:2) : (ORI === 'portrait' ? 9 : 4)); if (pos === 'top-center') { pill.style.left = '50%'; pill.style.marginLeft = '-11rem'; } else pill.style.right = rem(4); }
  }
  function render(t) {
    resetLayout();
    if(CFG.production && t<.7)t=.7;
    let cur = scenes.length - 1; for (let i = 0; i < scenes.length; i++) if (t < scenes[i].t1) { cur = i; break; }
    const s = scenes[cur], lt = t - s.t0;
    scenes.forEach((x, i) => { x.root.style.display = 'none'; x.root.style.opacity = 1; x.root.style.filter = ''; x.root.style.transform = ''; });
    flash.style.opacity = 0; swipe.style.display = 'none';
    // fade: previous scene stays under for .4s
    if (PACE.tr === 'fade' && cur > 0 && s.tr && lt < .45) { const p = scenes[cur - 1]; p.root.style.display = 'block'; p.fn(p.ctx, p.sourceNb*B - .001, p.sourceNb*B, t); }
    s.root.style.display = 'block'; window.REAL_LOCAL_TIME=lt; s.fn(s.ctx, lt*s.sourceNb/s.nb, s.sourceNb*B, t);
    if (PACE.tr === 'fade' && cur > 0 && s.tr && lt < .45) s.root.style.opacity = eio(lt / .45);
    // swipe/whip around the boundary
    const nx = scenes[cur + 1]; const nearNext = nx && nx.tr && (s.t1 - t) < .2, nearCur = cur > 0 && s.tr && lt < .2;
    if (PACE.tr === 'swipe' && (nearNext || nearCur)) {
      const p = nearCur ? .5 + lt / .4 : .5 - (s.t1 - t) / .4; const w = W * 1.7;
      swipe.style.display = 'block'; swipe.style.width = w + 'px'; swipe.style.left = (-w - W * .2 + eio(p) * (W * 1.4 + w)) + 'px'; swipe.style.transform = 'skewX(-14deg)';
    }
    if (PACE.tr === 'whip' && (nearNext || nearCur)) {
      const k = nearCur ? 1 - lt / .2 : 1 - (s.t1 - t) / .2; const dir = nearCur ? 1 : -1;
      s.root.style.transform = `translateX(${dir * eio(k) * W * .35}px)`; s.root.style.filter = `blur(${k * 24 * U}px)`;
      if (nearCur && lt < 2 / 30) flash.style.opacity = .35;
    }
    if (pill) pill.style.opacity = s.brand ? 1 : 0;
    // caption track (word-by-word, active word in brand colour)
    const c = capTrack.find(c => t >= c.t0 && t < c.t1);
    if (c) { if (cap.dataset.k !== String(c.t0)) { cap.dataset.k = String(c.t0); cap.innerHTML = c.words.map(w => `<span class="w">${w.w}</span>`).join(' '); } const spans = cap.querySelectorAll('.w'); c.words.forEach((w, i) => { const on = t >= w.t; const act = on && (i === c.words.length - 1 || t < c.words[i + 1].t); spans[i].style.opacity = on ? 1 : .0; spans[i].style.color = act ? (CFG.captionHl || brand.secondary) : '#fff'; spans[i].style.transform = act ? 'scale(1.12)' : 'scale(1)'; }); cap.style.display = 'block'; }
    else cap.style.display = 'none';
    return cur;
  }
  const nativeLook = {'story-from-website':['9:16','flat'],'numbers-that-hit':['1:1','corporate'],'screen-to-showcase':['16:9','anime'],'quiz-drop':['9:16','comic'],'talking-head-remix':['9:16','corporate'],'document-to-explainer':['4:5','clay'],'recap-story-arc':['16:9','corporate']}[CFG.template];
  const adaptive = CFG.production || !nativeLook || CFG.size!==nativeLook[0] || style!==nativeLook[1];
  let adjustments=[];
  function resetLayout(){adjustments.forEach(([e,old])=>e.style.translate=old);adjustments=[];}
  function protectLayout(){
    if(!adaptive)return;
    const cameras=scenes.map(s=>[s.root,s.root.style.transform]);cameras.forEach(([e])=>e.style.transform='');
    const visible=e=>{for(let n=e;n&&n!==stage;n=n.parentElement){const c=getComputedStyle(n);if(c.display==='none'||c.visibility==='hidden'||Number(c.opacity)<.5)return false;}return true;};
    const pillBox=pill&&visible(pill)?pill.getBoundingClientRect():null;
    const targets=new Set();
    stage.querySelectorAll('.sc *').forEach(e=>{
      if(e instanceof SVGElement || e.children.length || !/[\p{L}\p{N}]/u.test(e.textContent) || !visible(e))return;
      let target=e.closest('.cap1,.plate,.panel,.bub,.ccard')||e;
      if(e.classList.contains('kw'))target=e.parentElement;
      if(target.closest('.sc'))targets.add(target);
    });
    targets.forEach(e=>{
      const range=document.createRange();range.selectNodeContents(e);
      let box=range.getBoundingClientRect();if(box.width<1||box.height<1)return;
      const margin=px(32),limit=W-2*margin;
      if(box.width>limit && !e.querySelector('img')){
        const fs=parseFloat(getComputedStyle(e).fontSize);e.style.fontSize=Math.max(px(30),fs*limit/box.width*.96)+'px';
        e.style.overflowWrap='anywhere';box=range.getBoundingClientRect();
      }
      let dx=box.left<margin?margin-box.left:box.right>W-margin?W-margin-box.right:0;
      let dy=box.top<px(20)?px(20)-box.top:box.bottom>H-px(30)?H-px(30)-box.bottom:0;
      if(pillBox && box.left+dx<pillBox.right+px(12) && box.right+dx>pillBox.left-px(12) && box.top+dy<pillBox.bottom+px(12) && box.bottom+dy>pillBox.top-px(12))dy=pillBox.bottom+px(24)-box.top;
      if(dx||dy){const old=e.style.translate;const parts=(old||'0px 0px').split(' ');const ox=parseFloat(parts[0])||0,oy=parseFloat(parts[1])||0;adjustments.push([e,old]);e.style.translate=`${ox+dx}px ${oy+dy}px`;}
    });
    cameras.forEach(([e,t])=>e.style.transform=t);
  }
  const pending = new Set();
  function seq(img, dir, t, fps = 30, n = null, ext = 'jpg') { if(CFG.production && CFG.template==='screen-to-showcase')t=window.REAL_LOCAL_TIME||0; let f = Math.floor(t * fps) + 1; if (n) f = Math.min(n, Math.max(1, f)); const src = `${dir}/${String(f).padStart(5, '0')}.${ext}`; if (!img.src.endsWith(src)) { img.src = src; pending.add(img); } }
  async function settle() { const a = [...pending]; pending.clear(); await Promise.all(a.map(i => i.decode().catch(() => 0))); protectLayout(); return true; }
  window.ready = () => { if(CFG.production && !brand.logo)document.querySelectorAll('img').forEach(i=>{if(i.hasAttribute('src') && (!i.getAttribute('src') || ['null','undefined'].includes(i.getAttribute('src')))){i.replaceWith(document.createTextNode(brand.name));}}); return Promise.all([...document.images].map(i => i.complete ? (i.decode ? i.decode().catch(() => 0) : 0) : new Promise(r => { i.onload = i.onerror = r; }))).then(() => document.fonts.ready).then(() => true); };
  window.render = render;
  window.STUDIO = { CFG, W, H, ORI, U, B, PACE, brand, style, LANG, stage, cl, pr, eo, ei, eio, back, elastic, E, S, rem, px, fmt, L, fit, kb, words, wordsIn, bg, scene, finalize, render, captions, seq, settle, SFX, extraDrops, flash };
})();
