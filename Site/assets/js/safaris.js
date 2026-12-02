/* Wildara · safari listing: sidebar filters (synced to the URL) and a uniform two-column grid */
(function () {
  'use strict';
  var WA = window.WA, $ = WA.$, $$ = WA.$$;
  var DATA = window.WILDARA_SAFARIS || [];
  var grid = $('#grid'), count = $('#resultCount'), panel = $('#safFilters'), toggle = $('#fToggle');
  var q = new URLSearchParams(location.search);
  var KEYS = ['tier', 'theme', 'travel', 'dest', 'dur'];
  var state = { sort: q.get('sort') || 'days' };
  KEYS.forEach(function (k) { state[k] = q.get(k) || ''; });

  var DUR = { short: [1, 4], mid: [5, 7], long: [8, 99] };
  var TIER_RANK = { Budget: 0, 'Mid-range': 1, Luxury: 2 };
  var DEST = {   // route stops (tools/routes.py) that count as each destination
    serengeti: ['serengeti', 'mara', 'ndutu'], mara: ['mara'], ndutu: ['ndutu'], ngorongoro: ['ngorongoro'],
    tarangire: ['tarangire'], manyara: ['manyara'], eyasi: ['eyasi'], arusha: ['arushanp']
  };
  function stops(s) { return (s.route || []).map(function (r) { return r.k; }); }
  var TEST = {
    tier: function (s, v) { return s.tier === v; },
    theme: function (s, v) { return s.themes.indexOf(v) > -1; },
    travel: function (s, v) { return v === 'flyin' ? !!s.flyin : !s.flyin; },
    dest: function (s, v) {
      if (v === 'zanzibar') return s.themes.indexOf('zanzibar') > -1;          // beach stays, not just the fly-in departure point
      var keys = stops(s);
      return (DEST[v] || [v]).some(function (k) { return keys.indexOf(k) > -1; });
    },
    dur: function (s, v) { var r = DUR[v]; return !r || (s.days >= r[0] && s.days <= r[1]); }
  };
  function matches(s, skip) {
    return KEYS.every(function (k) { return k === skip || !state[k] || TEST[k](s, state[k]); });
  }
  var BIG = 1e9;
  function price(s) { return s.from || BIG; }                                  // "price on request" sorts last
  var SORT = {
    days: function (a, b) { return a.days - b.days || price(a) - price(b); },
    'days-desc': function (a, b) { return b.days - a.days || price(a) - price(b); },
    tier: function (a, b) { return TIER_RANK[a.tier] - TIER_RANK[b.tier] || a.days - b.days; },
    'tier-desc': function (a, b) { return TIER_RANK[b.tier] - TIER_RANK[a.tier] || a.days - b.days; },
    price: function (a, b) { return price(a) - price(b) || a.days - b.days; },
    'price-desc': function (a, b) { return (b.from || -1) - (a.from || -1) || a.days - b.days; }
  };

  function activeCount() { return KEYS.filter(function (k) { return state[k]; }).length; }

  function sync() {
    $$('.fgroup[data-key]').forEach(function (g) {
      var key = g.dataset.key;
      $$('input', g).forEach(function (inp) {
        inp.checked = inp.value === state[key];
        var n = inp.value ? DATA.filter(function (s) { return matches(s, key) && TEST[key](s, inp.value); }).length
                          : DATA.filter(function (s) { return matches(s, key); }).length;
        var c = $('[data-n]', inp.closest('.fopt')); if (c) c.textContent = n;
        inp.closest('.fopt').classList.toggle('is-empty', !n && !!inp.value);
      });
    });
    $('#fDest').value = state.dest; $('#fDur').value = state.dur; $('#fSort').value = state.sort;
    var n = activeCount();
    $('#fReset').hidden = !n;
    var badge = $('#fActive'); badge.hidden = !n; badge.textContent = n;
    var p = new URLSearchParams();
    KEYS.concat('sort').forEach(function (k) { if (state[k] && !(k === 'sort' && state[k] === 'days')) p.set(k, state[k]); });
    history.replaceState(null, '', location.pathname + (p.toString() ? '?' + p : '') + location.hash);
  }

  var first = true;
  function render() {
    sync();
    var list = DATA.filter(function (s) { return matches(s); }).sort(SORT[state.sort] || SORT.days);
    count.innerHTML = '<b>' + list.length + '</b> ' + (list.length === 1 ? 'journey' : 'journeys') + (activeCount() ? ' match your choices' : ' to explore');
    var draw = function () {
      grid.innerHTML = list.length ? list.map(function (s) { return WA.cardHTML(s, '(max-width: 760px) 92vw, (max-width: 1200px) 38vw, 440px'); }).join('')
        : '<div class="empty"><h3>Nothing on this trail, yet.</h3><p>Try widening your filters, or <a class="amber" href="' + WA.link('plan') + '" style="text-decoration:underline">ask us to design one</a>.</p></div>';
      $$('.scard', grid).forEach(function (c, i) { c.setAttribute('data-reveal', ''); c.style.setProperty('--d', i % 2); });
      WA.observe(grid);
    };
    if (first || WA.reduce.matches) { first = false; draw(); return; }
    $$('.scard', grid).forEach(function (c) { c.classList.add('is-hiding'); });
    setTimeout(draw, 220);
  }

  $$('.fgroup[data-key] input').forEach(function (inp) {
    inp.addEventListener('change', function () { state[inp.name] = inp.value; render(); });
  });
  $('#fDest').addEventListener('change', function (e) { state.dest = e.target.value; render(); });
  $('#fDur').addEventListener('change', function (e) { state.dur = e.target.value; render(); });
  $('#fSort').addEventListener('change', function (e) { state.sort = e.target.value; render(); });
  $('#fReset').addEventListener('click', function () { KEYS.forEach(function (k) { state[k] = ''; }); render(); });

  /* small screens: filters open as a panel above the results */
  toggle.addEventListener('click', function () {
    var open = !panel.classList.contains('is-open');
    panel.classList.toggle('is-open', open); toggle.setAttribute('aria-expanded', String(open));
  });

  render();
})();
