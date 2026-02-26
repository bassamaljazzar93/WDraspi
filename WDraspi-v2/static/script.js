/* ═══════════════════════════════════════════════════
   WDraspi v2 — Dashboard Script
   Features:
   · Live rear + front camera feeds
   · Weapon detection alerts
   · Sensor grid with sparklines
   · Add/Remove module modal
   · Tab navigation
   · System health polling
   ═══════════════════════════════════════════════════ */

'use strict';

// ── State ────────────────────────────────────────────
const S = {
  lastThreatCount : 0,
  alertHistory    : [],     // full alert log
  sysLog          : [],     // system log lines
  sensorCache     : {},     // latest sensor data
};

// ─────────────────────────────────────────────────────
//  ECG RENDERER  — live heart waveform for MAX30102
// ─────────────────────────────────────────────────────
const ECG = (() => {
  // One ECG instance per canvas element (keyed by canvas id)
  const instances = {};

  // One full ECG beat cycle as normalised Y points (0–1)
  // Modelled after a real Lead-II ECG: flat → P → flat → QRS spike → T → flat
  const BEAT_TEMPLATE = (() => {
    const pts = [];
    const push = (count, val) => { for (let i = 0; i < count; i++) pts.push(val); };

    push(10, 0.50);            // flat baseline (pre-P)
    // P wave (gentle bump)
    push(1, 0.47); push(1, 0.43); push(1, 0.40); push(1, 0.43); push(1, 0.47);
    push(6, 0.50);             // PR segment
    // Q dip
    push(1, 0.52); push(1, 0.56);
    // R spike (tall)
    push(1, 0.45); push(1, 0.22); push(1, 0.05); push(1, 0.22); push(1, 0.45);
    // S dip
    push(1, 0.60); push(1, 0.65); push(1, 0.58);
    // ST segment
    push(4, 0.50);
    // T wave (rounded bump)
    push(1, 0.47); push(1, 0.42); push(1, 0.38); push(1, 0.36);
    push(1, 0.38); push(1, 0.42); push(1, 0.47);
    push(10, 0.50);            // flat after T

    return pts;                // ~60 points per beat
  })();

  const TOTAL_PTS = BEAT_TEMPLATE.length;  // points per beat cycle

  function create(canvasId, bpm) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;

    // Stop any existing instance on this canvas
    if (instances[canvasId]) {
      cancelAnimationFrame(instances[canvasId].raf);
    }

    const ctx    = canvas.getContext('2d');
    const W      = canvas.width  = canvas.offsetWidth  || 200;
    const H      = canvas.height = canvas.offsetHeight || 50;
    const TRAIL  = W;                  // how many x-pixels we keep drawn

    // Speed: pixels per animation frame.
    // At 60 fps, one full beat must scroll across TRAIL pixels in 60/bpm seconds.
    // px_per_frame = TRAIL / (60fps * 60/bpm) = TRAIL * bpm / 3600
    const validBpm = (bpm > 20 && bpm < 250) ? bpm : 72;
    const pxPerFrame = Math.max(1, (TRAIL * validBpm) / 3600);

    // Ring buffer: store the last TRAIL drawn Y values
    const buf = new Float32Array(TRAIL).fill(H * 0.5);

    // Sub-pixel accumulator so we advance smoothly even at low bpm
    let subPx   = 0;
    let beatPos = 0;   // position inside BEAT_TEMPLATE (0..TOTAL_PTS-1)
    let active  = true;

    function frame() {
      if (!active) return;

      subPx += pxPerFrame;
      const steps = Math.floor(subPx);
      subPx -= steps;

      // Advance beat position by `steps` pixels
      for (let i = 0; i < steps; i++) {
        // Map beatPos to template index
        const tIdx = Math.floor((beatPos % TOTAL_PTS));
        const yNorm = BEAT_TEMPLATE[tIdx];
        const yPx   = yNorm * H;

        // Shift buffer left and push new sample
        buf.copyWithin(0, 1);
        buf[TRAIL - 1] = yPx;

        beatPos++;
      }

      // ── Draw ──────────────────────────────────
      ctx.clearRect(0, 0, W, H);

      // Subtle grid lines
      ctx.strokeStyle = '#0d2a44';
      ctx.lineWidth   = 0.5;
      for (let gx = 0; gx < W; gx += 20) {
        ctx.beginPath(); ctx.moveTo(gx, 0); ctx.lineTo(gx, H); ctx.stroke();
      }
      for (let gy = 0; gy < H; gy += H / 4) {
        ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(W, gy); ctx.stroke();
      }

      // Glow shadow
      ctx.shadowColor = '#ff3b3088';
      ctx.shadowBlur  = 6;

      // ECG line — draw from oldest (left) to newest (right)
      ctx.beginPath();
      ctx.strokeStyle = '#ff3b30';
      ctx.lineWidth   = 1.5;
      ctx.lineJoin    = 'round';
      ctx.lineCap     = 'round';

      for (let x = 0; x < TRAIL; x++) {
        const y = buf[x];
        if (x === 0) ctx.moveTo(x, y);
        else          ctx.lineTo(x, y);
      }
      ctx.stroke();

      // Bright "head" dot at the newest point
      ctx.shadowBlur = 14;
      ctx.fillStyle  = '#ff6b60';
      ctx.beginPath();
      ctx.arc(TRAIL - 1, buf[TRAIL - 1], 2.5, 0, Math.PI * 2);
      ctx.fill();

      ctx.shadowBlur = 0;

      instances[canvasId].raf = requestAnimationFrame(frame);
    }

    instances[canvasId] = { raf: requestAnimationFrame(frame), stop() { active = false; } };
  }

  function stop(canvasId) {
    if (instances[canvasId]) {
      instances[canvasId].stop();
      cancelAnimationFrame(instances[canvasId].raf);
      delete instances[canvasId];
    }
  }

  function update(canvasId, bpm) {
    // Recreate with new BPM (speed changes)
    create(canvasId, bpm);
  }

  return { create, stop, update };
})();

// ── DOM shortcuts ─────────────────────────────────────
const $  = id => document.getElementById(id);
const $$ = sel => document.querySelectorAll(sel);

// ─────────────────────────────────────────────────────
//  INIT
// ─────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  clockTick();
  setInterval(clockTick, 1000);

  initTabs();
  initModal();
  initVideoFallback();

  poll(updateDetections,   500);
  poll(updateSensors,     1000);
  poll(updateSystemStatus, 2000);
  poll(checkDetectedSensors, 3000);   // auto-detection notifications

  log('System initialised', 'info');
  log('Cameras starting…',  'info');
});

// ─────────────────────────────────────────────────────
//  AUTO-DETECTION NOTIFICATION
// ─────────────────────────────────────────────────────
const S_detected = new Set();

async function checkDetectedSensors() {
  try {
    const d = await fetchJSON('/api/sensors/detected');
    (d.detected || []).forEach(sid => {
      if (!S_detected.has(sid)) {
        S_detected.add(sid);
        log(`✅ Sensor auto-detected: ${sid}`, 'ok');
        showToast(`Sensor Connected: ${sid}`, 'ok');
      }
    });
  } catch(e) { /* skip */ }
}

// ── Toast notification ────────────────────────────────
function showToast(msg, type = 'info') {
  const colors = { info: '#00d4ff', ok: '#00e676', err: '#ff3b30' };
  const t = document.createElement('div');
  t.className = 'toast';
  t.style.cssText = `
    position:fixed; bottom:20px; right:20px; z-index:9999;
    background:#0f1e35; border:1px solid ${colors[type]||colors.info};
    color:${colors[type]||colors.info}; border-radius:8px;
    padding:10px 18px; font-size:12px; letter-spacing:1px;
    box-shadow:0 4px 20px #00000060;
    animation: slideInToast .3s ease;
  `;
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 3500);
}

// ─────────────────────────────────────────────────────
//  CLOCK
// ─────────────────────────────────────────────────────
function clockTick() {
  const now = new Date();
  $('hdrClock').textContent = now.toLocaleTimeString('en-GB');
}

// ─────────────────────────────────────────────────────
//  TABS
// ─────────────────────────────────────────────────────
function initTabs() {
  $$('.nav-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const tab = btn.dataset.tab;
      $$('.nav-btn').forEach(b => b.classList.remove('active'));
      $$('.tab-pane').forEach(p => p.classList.remove('active'));
      btn.classList.add('active');
      $(`tab-${tab}`).classList.add('active');
      if (tab === 'modules') renderSensorsFull();
      if (tab === 'alerts')  renderAlertsHistory();
    });
  });
}

// ─────────────────────────────────────────────────────
//  VIDEO FALLBACK
// ─────────────────────────────────────────────────────
function initVideoFallback() {
  const feeds = [$('rearFeed'), $('frontFeed')];
  feeds.forEach(img => {
    if (!img) return;
    img.addEventListener('error', () => {
      img.style.opacity = '0.3';
      img.alt = 'NO SIGNAL';
    });
    img.addEventListener('load', () => { img.style.opacity = '1'; });
  });
}

// ─────────────────────────────────────────────────────
//  DETECTION UPDATES
// ─────────────────────────────────────────────────────
async function updateDetections() {
  try {
    const d = await fetchJSON('/api/detections');
    const total = d.total_threats || 0;

    // Threat badge
    const badge = $('threatBadge');
    $('threatCount').textContent = total;
    badge.classList.toggle('has-threat', total > 0);

    // Camera counts
    $('cam1Count').textContent = (d.cam_left  || []).length;
    $('cam2Count').textContent = (d.cam_right || []).length;

    // Alert sound
    if (total > S.lastThreatCount) playAlert();
    S.lastThreatCount = total;

    // Collect detections for alert log
    const all = [...(d.cam_left || []), ...(d.cam_right || [])];
    all.forEach(det => {
      const entry = {
        cls   : det.class,
        conf  : det.confidence,
        level : det.level || levelOf(det.confidence),
        cam   : det.camera,
        time  : new Date().toLocaleTimeString('en-GB'),
      };
      S.alertHistory.unshift(entry);
    });
    if (S.alertHistory.length > 200) S.alertHistory.length = 200;

    renderAlerts(all.sort((a,b) => b.confidence - a.confidence).slice(0, 6));

  } catch (e) { /* silently skip */ }
}

function levelOf(conf) {
  if (conf >= 0.80) return 'HIGH';
  if (conf >= 0.65) return 'MEDIUM';
  return 'LOW';
}

function renderAlerts(detections) {
  const c = $('alertsContainer');
  if (!detections.length) {
    c.innerHTML = '<div class="no-alert-msg"><i class="fas fa-shield-check"></i><p>ALL CLEAR — No threats detected</p></div>';
    return;
  }
  c.innerHTML = detections.map(det => {
    const lvl = det.level || levelOf(det.confidence);
    const cls  = lvl === 'HIGH' ? '' : lvl === 'MEDIUM' ? ' medium' : ' low';
    return `
      <div class="alert-item${cls}">
        <div class="alert-tag${cls}">⚠ ${lvl} THREAT — ${det.camera}</div>
        <div class="alert-detail">${det.class} · Confidence ${(det.confidence*100).toFixed(0)}%</div>
        <div class="alert-time">${new Date().toLocaleTimeString('en-GB')}</div>
      </div>`;
  }).join('');
}

function renderAlertsHistory() {
  const c = $('alertsHistoryContainer');
  if (!S.alertHistory.length) {
    c.innerHTML = '<div class="no-alert-msg"><i class="fas fa-shield-check"></i><p>No alerts recorded</p></div>';
    return;
  }
  c.innerHTML = S.alertHistory.map(e => {
    const cls = e.level === 'HIGH' ? '' : e.level === 'MEDIUM' ? ' medium' : ' low';
    return `
      <div class="alert-item${cls}">
        <div class="alert-tag${cls}">⚠ ${e.level} — ${e.cam}</div>
        <div class="alert-detail">${e.cls} · ${(e.conf*100).toFixed(0)}%</div>
        <div class="alert-time">${e.time}</div>
      </div>`;
  }).join('');
}

$('clearAlertsBtn').addEventListener('click', () => {
  S.alertHistory = [];
  $('alertsContainer').innerHTML =
    '<div class="no-alert-msg"><i class="fas fa-shield-check"></i><p>Log cleared</p></div>';
});

// ─────────────────────────────────────────────────────
//  SENSOR UPDATES
// ─────────────────────────────────────────────────────
async function updateSensors() {
  try {
    const data = await fetchJSON('/api/sensors');
    if (data.error) return;

    // Normalise: the new sensor_handler returns sensor objects keyed by
    // sensor-id string (e.g. "SGP40") or port path. Make sure each object
    // has an `id` field that matches its key.
    Object.keys(data).forEach(k => {
      if (!data[k].id) data[k].id = k;
      // Flatten old-style nested config (backwards compat)
      if (data[k].config) {
        const cfg = data[k].config;
        data[k].name        = data[k].name        || cfg.name        || k;
        data[k].icon        = data[k].icon        || cfg.icon        || '🔌';
        data[k].unit        = data[k].unit        || cfg.unit        || '';
        data[k].description = data[k].description || cfg.description || '';
        data[k].alert_threshold = data[k].alert_threshold ?? cfg.alert_threshold ?? null;
      }
    });

    S.sensorCache = data;
    renderSensorsGrid($('sensorsGrid'), data, false);

    // Module counts
    const ids = Object.keys(data);
    const activeCount = ids.filter(k => data[k].status === 'active').length;
    $('activeModules').textContent = activeCount;
    $('totalModules').textContent  = ids.length;

    // Raise global alert if any sensor has alert=true
    const anyAlert = ids.some(k => data[k].alert);
    document.body.classList.toggle('global-alert', anyAlert);

  } catch (e) { /* skip */ }
}

function renderSensorsGrid(container, data, large) {
  if (!container) return;
  const ids = Object.keys(data).sort((a,b) => a - b);
  container.innerHTML = ids.map(id => sensorCard(data[id])).join('');

  // Start / update ECG animation for every heart_rate sensor rendered
  ids.forEach(id => {
    const s = data[id];
    if (s.type !== 'heart_rate') return;
    if (s.status !== 'active') return;

    const ecgId  = `ecg-${String(s.id || s.port || 'hr').replace(/[^a-z0-9]/gi,'_')}`;
    const bpm    = (typeof s.value === 'number' && s.value > 0) ? s.value : 72;

    // requestAnimationFrame so canvas has a layout size before we read offsetWidth
    requestAnimationFrame(() => ECG.update(ecgId, bpm));
  });
}

function sensorCard(s) {
  const active    = s.status === 'active';
  const detecting = ['detecting','connecting','BOOTING','READY','WARMING_UP'].some(x => s.status === x || (s.status||'').startsWith(x));
  const stale     = s.status === 'stale';
  const alert     = s.alert;

  const cardCls = [
    'sensor-card',
    active    ? 's-active'    : '',
    alert     ? 's-alert'     : '',
    detecting ? 's-detecting' : '',
    stale     ? 's-stale'     : '',
  ].filter(Boolean).join(' ');

  const badgeCls = alert    ? 'alert'       :
                   active   ? 'active'       :
                   detecting? 'detecting'    :
                   stale    ? 'disconnected' : 'disconnected';

  const badgeTxt = alert    ? '⚠ ALERT'   :
                   active   ? 'ACTIVE'     :
                   detecting? 'DETECTING'  :
                   stale    ? 'STALE'      : 'OFFLINE';

  // Primary value display — smart formatting per sensor type
  let val = '--';
  if (detecting) {
    val = '···';
  } else if (active) {
    const t = s.type || '';
    if (t === 'mmwave_human') {
      // PRESENCE field: 0 or 1
      val = s.value == 1 ? '👤 YES' : '— NO';
    } else if (t === 'smoke') {
      // Show level label instead of raw ADC
      val = (s.extras && s.extras.SMOKE_LEVEL) ? s.extras.SMOKE_LEVEL : String(Math.round(s.value));
    } else if (t === 'heart_rate') {
      const bpm = Math.round(s.value);
      val = (bpm > 0) ? `${bpm}` : '--';
    } else if (typeof s.value === 'number') {
      val = s.value.toFixed(1);
    } else {
      val = s.value;
    }
  }

  // ── ECG waveform for heart rate sensor ──────────────
  const isHR = (s.type === 'heart_rate');
  const ecgId = `ecg-${String(s.id || s.port || 'hr').replace(/[^a-z0-9]/gi,'_')}`;

  // Sparkline (used for non-HR sensors)
  const hist  = (s.history || []).map(h => h.value);
  const spark = sparkline(hist);
  const min   = hist.length ? Math.min(...hist).toFixed(1) : '--';
  const max   = hist.length ? Math.max(...hist).toFixed(1) : '--';

  // ID display — handle both numeric IDs and string IDs like "SGP40"
  const idRaw  = String(s.id || '');
  const idDisp = /^\d+$/.test(idRaw)
    ? `MOD-${idRaw.padStart(3,'0')}`
    : idRaw;                            // e.g. "SGP40", "C1001"

  // Port info (new sensor_handler provides this)
  const portBadge = s.port && s.port !== 'manual'
    ? `<span class="sc-port">${s.port.split('/').pop()}</span>`
    : '';

  // Extra fields (new sensors: GAS_ALERT, FALL, SPO2, etc.)
  const extras = s.extras || {};
  // Filter out invalid/empty values — "--" means no reading
  const extraKeys = Object.keys(extras).filter(k => {
    const v = extras[k];
    return v !== '--' && v !== undefined && v !== null && v !== '';
  });

  // Build extras with smart formatting per sensor type
  const fmtExtra = (k, v) => {
    const label = k.replace(/_/g,' ');
    // Highlight dangerous extras
    const danger = (k === 'GAS_ALERT' && v !== 'NONE') ||
                   (k === 'FALL'      && v === '1')    ||
                   (k === 'ALERT'     && v !== 'NONE') ||
                   (k === 'SMOKE_LEVEL' && (v === 'High' || v === 'Critical'));
    const cls = danger ? 'sc-extra sc-extra-danger' : 'sc-extra';
    // Pretty display
    if (k === 'FALL')     v = v === '1' ? '⚠ FALL DETECTED' : 'No Fall';
    if (k === 'PRESENCE') v = v === '1' ? 'Person Present'  : 'No Person';
    if (k === 'WARMED_UP') v = v === 'YES' ? '✓ Ready'       : '⏳ Warming';
    return `<span class="${cls}"><b>${label}:</b> ${v}</span>`;
  };

  const extrasHTML = extraKeys.length
    ? `<div class="sc-extras">${extraKeys.slice(0,4).map(k => fmtExtra(k, extras[k])).join('')}</div>`
    : '';

  // Alert threshold label
  const thr = s.alert_threshold;
  const thrHTML = thr
    ? `<div class="sc-alert-bar" title="Alert: ${thr.min}–${thr.max} ${s.unit}"></div>`
    : '';

  // Description tooltip
  const desc = s.description ? `title="${s.description}"` : '';

  return `
    <div class="${cardCls}" ${desc}>
      <div class="sc-top">
        <span class="sc-icon">${s.icon || '🔌'}</span>
        <span class="sc-id">${idDisp}</span>
        <div style="display:flex;gap:4px;align-items:center">
          ${portBadge}
          <span class="sc-badge ${badgeCls}">${badgeTxt}</span>
        </div>
      </div>
      <div class="sc-name">${s.name}</div>

      ${isHR ? (() => {
        // ── Heart rate card: BPM + SpO2 side-by-side ──
        const bpm      = (active && s.value > 0) ? Math.round(s.value) : null;
        const spo2Raw  = extras['SPO2'];
        const spo2Val  = (spo2Raw && spo2Raw !== '--' && parseInt(spo2Raw) > 0)
                           ? parseInt(spo2Raw) : null;

        // SpO2 colour: ≥95 green, 90-94 orange, <90 red
        const spo2Color = !spo2Val          ? 'var(--txt2)'   :
                           spo2Val >= 95    ? 'var(--green)'  :
                           spo2Val >= 90    ? 'var(--orange)' : 'var(--red)';

        const beatDur = bpm ? (60 / bpm).toFixed(2) : '1';

        return `
        <div class="sc-hr-row">
          <div class="sc-hr-block">
            <div class="sc-hr-label">HEART RATE</div>
            <div class="sc-hr-val">
              <span style="color:var(--red);font-size:26px;font-weight:700;line-height:1">
                ${bpm ?? '--'}
              </span>
              <span class="sc-hr-unit">BPM</span>
              ${bpm ? `<span style="font-size:13px;animation:heartbeat ${beatDur}s ease-in-out infinite">❤️</span>` : ''}
            </div>
          </div>
          <div class="sc-hr-divider"></div>
          <div class="sc-hr-block">
            <div class="sc-hr-label">SpO₂</div>
            <div class="sc-hr-val">
              <span style="color:${spo2Color};font-size:26px;font-weight:700;line-height:1">
                ${spo2Val ?? '--'}
              </span>
              <span class="sc-hr-unit" style="color:${spo2Color}">${spo2Val ? '%' : ''}</span>
              ${spo2Val && spo2Val < 90 ? '<span style="font-size:12px;margin-left:2px">⚠</span>' : ''}
            </div>
          </div>
        </div>`;
      })() : `
      <div style="display:flex;align-items:baseline;gap:4px">
        <span class="sc-value">${val}</span>
        <span class="sc-unit">${s.unit}</span>
      </div>`}

      ${isHR
        ? `<div class="sc-ecg-wrap">
             <canvas class="sc-ecg-canvas" id="${ecgId}"></canvas>
             <div class="sc-ecg-label">ECG</div>
           </div>`
        : `<div class="sc-graph">${spark}</div>
           <div class="sc-stats">
             <span class="sc-stat">MIN: ${min}</span>
             <span class="sc-stat">MAX: ${max}</span>
           </div>`
      }
      ${isHR
        ? (() => {
            // For HR card: show only BOARD_TEMP and ALERT in extras (SPO2 shown above)
            const hrExtraKeys = extraKeys.filter(k => !['SPO2'].includes(k));
            return hrExtraKeys.length
              ? `<div class="sc-extras">${hrExtraKeys.map(k => fmtExtra(k, extras[k])).join('')}</div>`
              : '';
          })()
        : extrasHTML}
      ${thrHTML}
    </div>`;
}

function sparkline(values) {
  if (!values || values.length < 2)
    return '<svg><line x1="0" y1="15" x2="100%" y2="15" stroke="#1a3a5c" stroke-width="1"/></svg>';

  const W = 160, H = 30;
  const mn = Math.min(...values), mx = Math.max(...values);
  const range = mx - mn || 1;
  const pts = values.map((v, i) => {
    const x = (i / (values.length - 1)) * W;
    const y = H - ((v - mn) / range) * H;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');

  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <polyline points="${pts}" fill="none" stroke="#00d4ff" stroke-width="1.5"
      stroke-linejoin="round" stroke-linecap="round"/>
    <polyline points="0,${H} ${pts} ${W},${H}" fill="#00d4ff0d" stroke="none"/>
  </svg>`;
}

function renderSensorsFull() {
  renderSensorsGrid($('sensorsGridFull'), S.sensorCache, true);
}

// ─────────────────────────────────────────────────────
//  SYSTEM STATUS
// ─────────────────────────────────────────────────────
async function updateSystemStatus() {
  try {
    const d = await fetchJSON('/api/system_status');

    // CPU
    const cpu = d.cpu_percent || 0;
    $('cpuVal').textContent = cpu.toFixed(1) + '%';
    $('cpuBar').style.width = cpu + '%';
    $('cpuBar').className   = 'bar-fill' + (cpu > 85 ? ' hot' : '');

    // Memory
    const mem = d.memory_percent || 0;
    $('memVal').textContent = mem.toFixed(1) + '%';
    $('memBar').style.width = mem + '%';

    // Temp / uptime / yolo
    $('tempVal').textContent   = d.temperature ? d.temperature + '°C' : '--°C';
    $('uptimeVal').textContent = fmtUptime(d.uptime || 0);
    $('yoloStatus').textContent= d.yolo_ready ? 'READY' : 'OFF';

    // Camera pill status
    const cs = d.camera_status || {};
    setPill('pillCamL',  cs.rear_left);
    setPill('pillCamR',  cs.rear_right);
    setPill('pillCamF',  cs.front);

    log(`CPU ${cpu.toFixed(0)}%  MEM ${mem.toFixed(0)}%  TEMP ${d.temperature}°C`, 'sys');

  } catch(e) { /* skip */ }
}

function setPill(id, online) {
  const el = $(id);
  if (!el) return;
  el.className = 'cam-pill ' + (online ? 'online' : 'offline');
}

function fmtUptime(sec) {
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = Math.floor(sec % 60);
  if (d) return `${d}d ${h}h`;
  if (h) return `${h}h ${m}m`;
  if (m) return `${m}m ${s}s`;
  return `${s}s`;
}

// ─────────────────────────────────────────────────────
//  ADD MODULE MODAL
// ─────────────────────────────────────────────────────
function initModal() {
  const openModal = () => {
    $('modalBackdrop').style.display = 'flex';
    $('modId').focus();
    $('modalMsg').textContent = '';
    $('modalMsg').className   = 'modal-msg';
  };
  const closeModal = () => { $('modalBackdrop').style.display = 'none'; };

  $('addModuleBtn')?.addEventListener('click', openModal);
  $('addModuleBtn2')?.addEventListener('click', openModal);
  $('modalClose').addEventListener('click', closeModal);
  $('modalCancel').addEventListener('click', closeModal);
  $('modalBackdrop').addEventListener('click', e => { if (e.target === $('modalBackdrop')) closeModal(); });

  // Live preview
  const updatePreview = () => {
    $('previewIcon').textContent = $('modIcon').value || '🔌';
    $('previewName').textContent = $('modName').value || 'New Module';
    const id = $('modId').value;
    $('previewId').textContent   = id ? `MOD-${String(id).padStart(3,'0')}` : 'MOD-???';
  };
  [$('modId'), $('modName'), $('modIcon')].forEach(el => el?.addEventListener('input', updatePreview));

  // Auto-fill on type select
  $('modType').addEventListener('change', () => {
    const map = {
      heartrate  : ['Heart Rate Monitor', 'BPM',     '❤️'],
      gas        : ['Gas Sensor',         'PPM',     '💨'],
      temperature: ['Temperature Sensor', '°C',      '🌡️'],
      humidity   : ['Humidity Sensor',    '%',       '💧'],
      motion     : ['Motion Detector',    'Status',  '🏃'],
      pressure   : ['Pressure Sensor',   'hPa',     '🎚️'],
      light      : ['Light Sensor',       'Lux',     '💡'],
      sound      : ['Sound Level',        'dB',      '🔊'],
      gps        : ['GPS Tracker',        'm/s',     '📡'],
      uv         : ['UV Sensor',          'mW/cm²',  '☀️'],
      radiation  : ['Radiation Detector', 'μSv/h',   '☢️'],
      custom     : ['Custom Sensor',      'units',   '🔌'],
    };
    const t = $('modType').value;
    if (map[t]) {
      $('modName').value = map[t][0];
      $('modUnit').value = map[t][1];
      $('modIcon').value = map[t][2];
      updatePreview();
    }
  });

  // Register
  $('modalRegister').addEventListener('click', async () => {
    const id   = parseInt($('modId').value);
    const name = $('modName').value.trim();
    const type = $('modType').value;
    const unit = $('modUnit').value.trim();

    if (!id || !name || !unit) {
      showModalMsg('Please fill in ID, Name and Unit', 'err');
      return;
    }

    const body = {
      id, name, type, unit,
      icon       : $('modIcon').value || '🔌',
      alert_min  : parseFloat($('modAlertMin').value) || null,
      alert_max  : parseFloat($('modAlertMax').value) || null,
      description: $('modDesc').value.trim(),
    };

    try {
      $('modalRegister').disabled = true;
      const res = await fetch('/api/sensors/add', {
        method : 'POST',
        headers: {'Content-Type': 'application/json'},
        body   : JSON.stringify(body),
      });
      const json = await res.json();
      if (json.success) {
        showModalMsg('✓ ' + json.message, 'ok');
        log(`Module registered: [${id}] ${name}`, 'ok');
        setTimeout(() => { $('modalBackdrop').style.display = 'none'; }, 1200);
      } else {
        showModalMsg('✗ ' + json.error, 'err');
      }
    } catch(e) {
      showModalMsg('✗ Network error', 'err');
    } finally {
      $('modalRegister').disabled = false;
    }
  });
}

function showModalMsg(msg, type) {
  const el = $('modalMsg');
  el.textContent = msg;
  el.className   = `modal-msg ${type}`;
}

// ─────────────────────────────────────────────────────
//  ALERT SOUND
// ─────────────────────────────────────────────────────
function playAlert() {
  const a = $('alertSound');
  if (!a) return;
  a.currentTime = 0;
  a.play().catch(() => {});
}

// ─────────────────────────────────────────────────────
//  SYSTEM LOG
// ─────────────────────────────────────────────────────
function log(msg, type = 'info') {
  const time = new Date().toLocaleTimeString('en-GB');
  const colors = { info:'#5a7fa0', ok:'#00e676', err:'#ff3b30', sys:'#00d4ff' };
  const color  = colors[type] || colors.info;
  const line   = `<span style="color:${color}">[${time}] ${msg}</span><br>`;
  S.sysLog.push(line);
  if (S.sysLog.length > 300) S.sysLog.shift();
  const area = $('logArea');
  if (area) {
    area.innerHTML = S.sysLog.join('');
    area.scrollTop = area.scrollHeight;
  }
}

// ─────────────────────────────────────────────────────
//  HELPERS
// ─────────────────────────────────────────────────────
async function fetchJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(r.status);
  return r.json();
}

function poll(fn, intervalMs) {
  fn();
  setInterval(fn, intervalMs);
}

console.log('🚀 WDraspi v2 dashboard loaded');
