// Central IoT para ESP32 e ESP8266 | Dostoiewsky Carvalho | DostoLab Tecnologia LTDA | https://dostolab.com.br
const state = {
  devices: [],
  selectedDeviceId: null,
  selectedDetail: null,
  selectedMetricKeys: {},
  refreshTimer: null,
  socket: null,
  formMode: null,
  liveHistory: {},  // histórico real-time por device_id — sobrevive a qualquer re-render
};

// Guard contra refreshDashboard() concorrentes
let _refreshInProgress = false;

const overviewCards = document.querySelector('#overview-cards');
const deviceGrid = document.querySelector('#device-grid');
const deviceDetail = document.querySelector('#device-detail');
const devicesCount = document.querySelector('#devices-count');
const detailCaption = document.querySelector('#detail-caption');
const refreshButton = document.querySelector('#refresh-button');
const connectionLabel = document.querySelector('#connection-label');
const detailActions = document.querySelector('#detail-actions');
const newDeviceButton = document.querySelector('#new-device-button');
const deviceFormPanel = document.querySelector('#device-form-panel');
const deviceForm = document.querySelector('#device-form');
const deviceFormTitle = document.querySelector('#device-form-title');
const cancelDeviceButton = document.querySelector('#cancel-device-button');

const formDeviceId = document.querySelector('#form-device-id');
const formName = document.querySelector('#form-name');
const formDescription = document.querySelector('#form-description');
const formDeviceType = document.querySelector('#form-device-type');
const formUniqueIdentifier = document.querySelector('#form-unique-identifier');
const formTelemetryTopic = document.querySelector('#form-telemetry-topic');
const formStatusTopic = document.querySelector('#form-status-topic');
const formCommandTopic = document.querySelector('#form-command-topic');

const overviewTemplate = document.querySelector('#overview-card-template');
const deviceCardTemplate = document.querySelector('#device-card-template');

const LABELS = {
  rssi: 'RSSI',
  uptime: 'Uptime',
  heap_free: 'Heap livre',
  mpuTemp: 'Temp. MPU',
  temperature: 'Temperatura',
  humidity: 'Umidade',
  led_builtin: 'LED',
  buzzer: 'Buzzer',
  potX: 'Joystick X',
  potY: 'Joystick Y',
  accX: 'Aceleração X',
  accY: 'Aceleração Y',
  accZ: 'Aceleração Z',
  gyroX: 'Giro X',
  gyroY: 'Giro Y',
  gyroZ: 'Giro Z',
  touch_raw: 'Touch bruto',
  touch: 'Touch',
  up: 'Botão up',
  down: 'Botão down',
  left: 'Botão left',
  right: 'Botão right',
  fire: 'Botão fire',
  joy: 'Botão joy',
};

const UNITS = {
  rssi: 'dBm',
  mpuTemp: '°C',
  temperature: '°C',
  humidity: '%',
  uptime: 's',
  heap_free: 'bytes',
};

function labelForKey(key) {
  return LABELS[key] || key.replaceAll('_', ' ');
}

function formatRelative(value) {
  if (!value) return 'sem contato';
  const now = Date.now();
  const date = new Date(value).getTime();
  const deltaSeconds = Math.max(0, Math.round((now - date) / 1000));
  if (deltaSeconds < 60) return `${deltaSeconds}s atrás`;
  if (deltaSeconds < 3600) return `${Math.round(deltaSeconds / 60)}min atrás`;
  if (deltaSeconds < 86400) return `${Math.round(deltaSeconds / 3600)}h atrás`;
  return `${Math.round(deltaSeconds / 86400)}d atrás`;
}

function formatValue(value, key = '') {
  if (typeof value === 'boolean') return value ? 'Ligado' : 'Desligado';
  if (typeof value === 'number') {
    const fixed = Number.isInteger(value) ? String(value) : value.toFixed(Math.abs(value) >= 100 ? 0 : 1);
    return UNITS[key] ? `${fixed} ${UNITS[key]}` : fixed;
  }
  if (value === null || value === undefined || value === '') return '-';
  return String(value);
}

function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function metricEntries(snapshot) {
  const payload = snapshot.last_payload || {};
  const status = snapshot.last_status || {};
  const keys = ['mpuTemp', 'temperature', 'humidity', 'rssi', 'potX', 'potY', 'touch_raw', 'uptime', 'led_builtin', 'buzzer'];
  const entries = [];
  for (const key of keys) {
    const value = key in payload ? payload[key] : status[key];
    if (value === undefined) continue;
    entries.push([labelForKey(key), formatValue(value, key)]);
  }
  return entries.slice(0, 6);
}

function parseHashDeviceId() {
  const match = window.location.hash.match(/^#device\/(\d+)$/);
  return match ? Number(match[1]) : null;
}

function setHashDeviceId(deviceId) {
  const nextHash = `#device/${deviceId}`;
  if (window.location.hash !== nextHash) window.location.hash = nextHash;
}

async function fetchJson(path, options = {}) {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const message = payload?.detail?.message || payload?.message || `Falha em ${path}`;
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
}

function renderOverview(devices) {
  const online = devices.filter((device) => device.is_online).length;
  const offline = devices.length - online;
  const latest = devices.map((device) => device.last_contact).filter(Boolean).sort().at(-1);
  const cards = [
    ['Devices monitorados', devices.length],
    ['Online agora', online],
    ['Offline', offline],
    ['Último evento', latest ? formatRelative(latest) : 'sem dados'],
  ];

  overviewCards.replaceChildren(...cards.map(([label, value]) => {
    const fragment = overviewTemplate.content.cloneNode(true);
    fragment.querySelector('.overview-label').textContent = label;
    fragment.querySelector('.overview-value').textContent = String(value);
    return fragment;
  }));
}

function selectDevice(deviceId) {
  // ÚNICO ponto que escreve em state.selectedDeviceId (interação do usuário)
  state.selectedDeviceId = deviceId;
  setHashDeviceId(deviceId);
  renderDevices(state.devices);
  loadSelectedDevice();
}

function renderDevices(devices) {
  devicesCount.textContent = `${devices.length} item(ns)`;
  if (!devices.length) {
    deviceGrid.innerHTML = '<div class="empty-state">Nenhum device recebido ainda.</div>';
    return;
  }

  deviceGrid.replaceChildren(...devices.map((device) => {
    const fragment = deviceCardTemplate.content.cloneNode(true);
    const article = fragment.querySelector('.device-card');
    const metricsContainer = fragment.querySelector('.device-card-metrics');
    const statusPill = fragment.querySelector('.device-card-pill');
    const openButton = fragment.querySelector('.device-open-button');

    // Atributo data-device-id permite patch cirúrgico via applyDeviceUpdate()
    article.dataset.deviceId = String(device.id);

    article.classList.toggle('is-active', device.id === state.selectedDeviceId);
    openButton.addEventListener('click', () => selectDevice(device.id));
    article.addEventListener('dblclick', () => selectDevice(device.id));

    fragment.querySelector('.device-card-title').textContent = device.name;
    fragment.querySelector('.device-card-type').textContent = device.device_type;
    fragment.querySelector('.device-last-contact').textContent = `Último contato: ${formatRelative(device.last_contact)}`;
    statusPill.textContent = device.is_online ? 'Online' : 'Offline';
    statusPill.className = `device-card-pill ${device.is_online ? 'is-online' : 'is-offline'}`;

    const metrics = metricEntries(device);
    if (!metrics.length) {
      metricsContainer.innerHTML = '<div class="metric-chip"><small>Sem métricas</small><strong>Aguardando payload</strong></div>';
    } else {
      metricsContainer.replaceChildren(...metrics.map(([label, value]) => {
        const chip = document.createElement('div');
        chip.className = 'metric-chip';
        chip.innerHTML = `<small>${escapeHtml(label)}</small><strong>${escapeHtml(value)}</strong>`;
        return chip;
      }));
    }

    return fragment;
  }));
}

// ─── Patch cirúrgico de card individual (sem re-render do grid) ───────────────
function patchDeviceCard(device) {
  const card = deviceGrid.querySelector(`[data-device-id="${device.id}"]`);
  if (!card) {
    // Device novo — rebuild completo necessário
    renderDevices(state.devices);
    return;
  }

  const pill = card.querySelector('.device-card-pill');
  if (pill) {
    pill.textContent = device.is_online ? 'Online' : 'Offline';
    pill.className = `device-card-pill ${device.is_online ? 'is-online' : 'is-offline'}`;
  }
  const lastContact = card.querySelector('.device-last-contact');
  if (lastContact) lastContact.textContent = `Último contato: ${formatRelative(device.last_contact)}`;

  const metricsContainer = card.querySelector('.device-card-metrics');
  if (metricsContainer) {
    const metrics = metricEntries(device);
    if (!metrics.length) {
      metricsContainer.innerHTML = '<div class="metric-chip"><small>Sem métricas</small><strong>Aguardando payload</strong></div>';
    } else {
      metricsContainer.replaceChildren(...metrics.map(([label, value]) => {
        const chip = document.createElement('div');
        chip.className = 'metric-chip';
        chip.innerHTML = `<small>${escapeHtml(label)}</small><strong>${escapeHtml(value)}</strong>`;
        return chip;
      }));
    }
  }
}

// ─── Patch cirúrgico do Gráfico SVG (Sem render total) ───────────────────────
function patchChart(detail) {
  const target = document.getElementById('chart-target');
  if (target) {
    target.innerHTML = buildChart(detail, getSelectedMetricKey(detail));
  }
}

// ─── Patch cirúrgico do painel de detalhe (sem re-render completo) ────────────
function patchDetailValues(detail) {
  // Caption
  if (detailCaption) {
    detailCaption.textContent = `${detail.unique_identifier} · ${formatRelative(detail.last_contact)}`;
  }

  // Badge de status
  const badge = deviceDetail.querySelector('.detail-badge');
  if (badge) {
    badge.textContent = detail.is_online ? 'Online' : 'Offline';
    badge.className = `detail-badge ${detail.is_online ? 'is-online' : 'is-offline'}`;
  }

  // Nota "Atualizado X"
  for (const note of deviceDetail.querySelectorAll('.panel-note')) {
    if (note.textContent.startsWith('Atualizado')) {
      note.textContent = `Atualizado ${formatRelative(detail.last_contact)}`;
      break;
    }
  }

  // Metric chips
  const metricGrid = deviceDetail.querySelector('.metric-grid');
  if (metricGrid) {
    const metrics = metricEntries(detail);
    if (metrics.length) {
      metricGrid.replaceChildren(...metrics.map(([label, value]) => {
        const chip = document.createElement('div');
        chip.className = 'metric-chip';
        chip.innerHTML = `<small>${escapeHtml(label)}</small><strong>${escapeHtml(value)}</strong>`;
        return chip;
      }));
    }
  }

  // PRE tags (status e payload bruto)
  const preElements = deviceDetail.querySelectorAll('pre');
  if (preElements.length >= 2) {
    preElements[0].textContent = JSON.stringify(detail.last_status || {}, null, 2);
    preElements[1].textContent = JSON.stringify(detail.last_payload || {}, null, 2);
  }

  // State cards
  const stateValues = deviceDetail.querySelectorAll('.state-card strong');
  if (stateValues.length >= 2) {
    stateValues[0].textContent = formatRelative(detail.last_contact);
    stateValues[1].textContent = detail.is_online ? 'Online' : 'Offline';
  }
}

// ─── Atualização cirúrgica disparada pelo WebSocket ───────────────────────────
function applyDeviceUpdate(device) {
  // 1. Atualiza devices em memória
  const idx = state.devices.findIndex((d) => d.id === device.id);
  if (idx !== -1) {
    state.devices[idx] = { ...state.devices[idx], ...device };
  } else {
    state.devices.push(device);
  }

  // 2. Patch do card na lista (sem re-render do grid inteiro)
  patchDeviceCard(state.devices.find((d) => d.id === device.id) || device);

  // 3. Patch do painel de detalhe SE for o device ativo — NÃO altera state.selectedDeviceId
  if (device.id === state.selectedDeviceId && state.selectedDetail) {
    state.selectedDetail.last_payload = device.last_payload;
    state.selectedDetail.last_status  = device.last_status;
    state.selectedDetail.last_contact = device.last_contact;
    state.selectedDetail.is_online    = device.is_online;

    // Acumula no liveHistory persistente (sobrevive a qualquer re-render)
    if (device.last_payload && Object.keys(device.last_payload).length > 0) {
      if (!state.liveHistory[device.id]) state.liveHistory[device.id] = [];
      state.liveHistory[device.id].push({
        recorded_at: new Date().toISOString(),
        payload: device.last_payload,
      });
      // Capé de 120 pontos (~1 min a 2Hz)
      if (state.liveHistory[device.id].length > 120) {
        state.liveHistory[device.id].shift();
      }
    }

    patchDetailValues(state.selectedDetail);
    patchChart(state.selectedDetail);
  }

  // 4. Atualiza contadores do overview
  renderOverview(state.devices);
}

function openCreateForm() {
  state.formMode = 'create';
  deviceFormTitle.textContent = 'Novo device';
  formDeviceId.value = '';
  deviceForm.reset();
  formDeviceType.value = 'esp32';
  deviceFormPanel.classList.remove('is-hidden');
  formName.focus();
}

function openEditForm(detail) {
  state.formMode = 'edit';
  deviceFormTitle.textContent = 'Editar device';
  formDeviceId.value = String(detail.id);
  formName.value = detail.name || '';
  formDescription.value = detail.description || '';
  formDeviceType.value = detail.device_type || 'generic';
  formUniqueIdentifier.value = detail.unique_identifier || '';
  formTelemetryTopic.value = detail.telemetry_topic || '';
  formStatusTopic.value = detail.status_topic || '';
  formCommandTopic.value = detail.command_topic || '';
  deviceFormPanel.classList.remove('is-hidden');
  formName.focus();
}

function closeForm() {
  state.formMode = null;
  deviceFormPanel.classList.add('is-hidden');
}

function autoFillTopicsFromIdentifier() {
  const uniqueId = formUniqueIdentifier.value.trim();
  if (!uniqueId) return;
  if (!formTelemetryTopic.value.trim()) formTelemetryTopic.value = `dostolab/${uniqueId}/telemetry`;
  if (!formStatusTopic.value.trim()) formStatusTopic.value = `dostolab/${uniqueId}/status`;
  if (!formCommandTopic.value.trim()) formCommandTopic.value = `dostolab/${uniqueId}/cmd`;
}

function buildYTicks(min, max, steps = 4) {
  const ticks = [];
  const spread = max - min || 1;
  for (let i = 0; i <= steps; i += 1) {
    const value = min + (spread * i) / steps;
    ticks.push(Number(value.toFixed(2)));
  }
  return ticks;
}

function getSelectedMetricKey(detail) {
  const saved = state.selectedMetricKeys[detail.id];
  if (saved && detail.metric_keys.includes(saved)) return saved;
  return detail.metric_keys[0] || null;
}

function setSelectedMetricKey(deviceId, metricKey) {
  state.selectedMetricKeys[deviceId] = metricKey;
  // NÃO chama renderDetail() — isso destruía o chart e apagava o liveHistory
  // Apenas atualiza o gráfico cirurgicamente
  if (state.selectedDetail && state.selectedDetail.id === deviceId) {
    patchChart(state.selectedDetail);
  }
}

function buildChart(detail, metricKey) {
  // Prioridade absoluta: liveHistory acumulado via WebSocket
  // Fallback: history da API HTTP (carga inicial do banco)
  const live = state.liveHistory[detail.id];
  const history = (live && live.length >= 2) ? live : (detail.history || []);

  if (!history.length) return '<p class="empty-note">Sem leituras recentes suficientes para o gráfico.</p>';
  if (!metricKey) return '<p class="empty-note">Nenhuma métrica numérica disponível.</p>';

  const series = history
    .map((item) => ({ recorded_at: item.recorded_at, value: Number(item.payload?.[metricKey]) }))
    .filter((item) => Number.isFinite(item.value));

  if (series.length < 2) return `<p class="empty-note">Leituras insuficientes para ${escapeHtml(labelForKey(metricKey))}.</p>`;

  const width = 820;
  const height = 280;
  const padding = { top: 18, right: 24, bottom: 44, left: 56 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const values = series.map((item) => item.value);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const spread = max - min || 1;
  const ticks = buildYTicks(min, max, 4);

  const linePoints = series.map((item, index) => {
    const x = padding.left + (index / (series.length - 1)) * plotWidth;
    const y = padding.top + plotHeight - ((item.value - min) / spread) * plotHeight;
    return { x, y, value: item.value, recorded_at: item.recorded_at };
  });

  const areaPath = `${linePoints.map((point, index) => `${index === 0 ? 'M' : 'L'}${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(' ')} L${linePoints.at(-1).x.toFixed(1)},${(padding.top + plotHeight).toFixed(1)} L${linePoints[0].x.toFixed(1)},${(padding.top + plotHeight).toFixed(1)} Z`;
  const linePath = linePoints.map((point, index) => `${index === 0 ? 'M' : 'L'}${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(' ');
  const yGrid = ticks.map((value) => {
    const y = padding.top + plotHeight - ((value - min) / spread) * plotHeight;
    return `
      <path class="chart-gridline" d="M${padding.left} ${y.toFixed(1)} H${width - padding.right}" />
      <text class="chart-label" x="${padding.left - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end">${value.toFixed(1)}</text>
    `;
  }).join('');

  const xLabels = [0, Math.floor((linePoints.length - 1) / 2), linePoints.length - 1]
    .filter((value, index, arr) => arr.indexOf(value) === index)
    .map((index) => {
      const point = linePoints[index];
      const label = new Date(point.recorded_at).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
      return `<text class="chart-label" x="${point.x.toFixed(1)}" y="${height - 12}" text-anchor="middle">${label}</text>`;
    })
    .join('');

  const lastValue = series.at(-1)?.value;
  const lastTime = series.at(-1)?.recorded_at;
  return `
    <div class="chart-meta">
      <div>
        <div class="chart-title">${escapeHtml(labelForKey(metricKey))}</div>
        <div class="chart-caption">Último valor: ${escapeHtml(formatValue(lastValue, metricKey))}</div>
      </div>
      <div class="chart-caption">Faixa: ${min.toFixed(1)} até ${max.toFixed(1)}${UNITS[metricKey] ? ` ${UNITS[metricKey]}` : ''} · Última leitura ${escapeHtml(formatRelative(lastTime))}</div>
    </div>
    <div class="chart-frame">
      <svg class="chart-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" role="img" aria-label="Gráfico ${escapeHtml(labelForKey(metricKey))}">
        ${yGrid}
        <path class="chart-axis" d="M${padding.left} ${padding.top + plotHeight} H${width - padding.right}" />
        <path class="chart-axis" d="M${padding.left} ${padding.top} V${padding.top + plotHeight}" />
        <path class="chart-area" d="${areaPath}" />
        <path class="chart-line" d="${linePath}" />
        ${linePoints.map((point) => `<circle class="chart-point" cx="${point.x.toFixed(1)}" cy="${point.y.toFixed(1)}" r="3" />`).join('')}
        ${xLabels}
      </svg>
    </div>
  `;
}

function renderDetailActions(detail) {
  detailActions.innerHTML = '';
  if (!detail) return;

  const editButton = document.createElement('button');
  editButton.className = 'ghost-button';
  editButton.type = 'button';
  editButton.textContent = 'Editar device';
  editButton.addEventListener('click', () => openEditForm(detail));

  const deleteButton = document.createElement('button');
  deleteButton.className = 'danger-button';
  deleteButton.type = 'button';
  deleteButton.textContent = 'Excluir device';
  deleteButton.addEventListener('click', async () => {
    const ok = window.confirm(`Excluir o device "${detail.name}"? Essa ação remove o cadastro, o estado atual e as leituras recentes.`);
    if (!ok) return;
    try {
      await fetchJson(`/api/v1/devices/${detail.id}`, { method: 'DELETE' });
      connectionLabel.textContent = `Device ${detail.name} excluído`;
      state.selectedDeviceId = null;
      await refreshDashboard();
      renderDetailActions(state.selectedDetail);
    } catch (error) {
      connectionLabel.textContent = error.message;
    }
  });

  detailActions.append(editButton, deleteButton);
}

function renderDetail(detail) {
  state.selectedDetail = detail || null;
  renderDetailActions(detail);
  if (!detail) {
    detailCaption.textContent = 'Selecione um device';
    deviceDetail.className = 'device-detail empty-state';
    deviceDetail.textContent = 'Nenhum device selecionado.';
    return;
  }

  const metricKey = getSelectedMetricKey(detail);
  detailCaption.textContent = `${detail.unique_identifier} · ${formatRelative(detail.last_contact)}`;
  deviceDetail.className = 'device-detail';

  const metrics = metricEntries(detail).map(([label, value]) => `<div class="metric-chip"><small>${escapeHtml(label)}</small><strong>${escapeHtml(value)}</strong></div>`).join('');

  const commands = detail.commands.length ? detail.commands.map((command) => `
    <button class="command-button" type="button" data-action="${escapeHtml(command.supported_action)}" data-key="${escapeHtml(command.command_key)}" data-value="${escapeHtml(command.preset_value ?? '')}">
      ${escapeHtml(command.name)}
    </button>
  `).join('') : '<div class="empty-note">Nenhum comando disponível para este device.</div>';

  const topics = [['Telemetria', detail.telemetry_topic], ['Status', detail.status_topic], ['Comando', detail.command_topic]]
    .map(([label, topic]) => `<div class="topic-card"><span>${escapeHtml(label)}</span><strong>${escapeHtml(topic)}</strong></div>`)
    .join('');

  const stateCards = [
    ['Último contato', formatRelative(detail.last_contact)],
    ['Status do device', detail.is_online ? 'Online' : 'Offline'],
    ['Tópico de comando', detail.command_topic],
  ].map(([label, value]) => `<div class="state-card"><small>${escapeHtml(label)}</small><strong>${escapeHtml(String(value))}</strong></div>`).join('');

  const metricOptions = detail.metric_keys.map((key) => `<option value="${escapeHtml(key)}" ${key === metricKey ? 'selected' : ''}>${escapeHtml(labelForKey(key))}</option>`).join('');

  deviceDetail.innerHTML = `
    <div class="detail-heading">
      <div>
        <div class="detail-status">
          <h3>${escapeHtml(detail.name)}</h3>
          <span class="detail-badge ${detail.is_online ? 'is-online' : 'is-offline'}">${detail.is_online ? 'Online' : 'Offline'}</span>
        </div>
        <p class="detail-copy">${escapeHtml(detail.description || 'Sem descrição.')}</p>
      </div>
    </div>
    <div class="detail-grid">
      <div class="detail-column">
        <section class="surface">
          <div class="panel-title-row panel-title-row-wrap">
            <div>
              <h2>Indicadores principais</h2>
              <span class="panel-note">Atualizado ${formatRelative(detail.last_contact)}</span>
            </div>
          </div>
          <div class="metric-grid">${metrics || '<div class="metric-chip"><small>Sem leitura</small><strong>Aguardando dados</strong></div>'}</div>
        </section>
        <section class="surface">
          <div class="panel-title-row panel-title-row-wrap">
            <div>
              <h2>Gráfico operacional</h2>
              <span class="panel-note">Leituras recentes para análise visual, sem tela de histórico bruto</span>
            </div>
          </div>
          <div class="chart-controls">
            <label>
              <span class="panel-note">Métrica</span>
              <select id="metric-select">${metricOptions}</select>
            </label>
          </div>
          <div id="chart-target">${buildChart(detail, metricKey)}</div>
        </section>
      </div>
      <div class="detail-column">
        <section class="surface">
          <div class="panel-title-row panel-title-row-wrap">
            <div>
              <h2>Comandos rápidos</h2>
              <span class="panel-note">MQTT em ${escapeHtml(detail.command_topic)}</span>
            </div>
          </div>
          <div class="command-grid">${commands}</div>
        </section>
        <section class="surface">
          <div class="panel-title-row panel-title-row-wrap">
            <div>
              <h2>Tópicos</h2>
              <span class="panel-note">Padrão dostolab</span>
            </div>
          </div>
          <div class="topic-list">${topics}</div>
        </section>
        <section class="surface">
          <div class="panel-title-row panel-title-row-wrap">
            <div>
              <h2>Estado atual</h2>
              <span class="panel-note">Resumo atual do device e payloads mais recentes</span>
            </div>
          </div>
          <div class="states-grid">${stateCards}</div>
          <div class="topic-list">
            <div>
              <p class="panel-note">Status</p>
              <pre>${escapeHtml(JSON.stringify(detail.last_status || {}, null, 2))}</pre>
            </div>
            <div>
              <p class="panel-note">Último payload</p>
              <pre>${escapeHtml(JSON.stringify(detail.last_payload || {}, null, 2))}</pre>
            </div>
          </div>
        </section>
      </div>
    </div>
  `;

  deviceDetail.querySelectorAll('.command-button').forEach((button) => {
    button.addEventListener('click', async () => {
      const rawValue = button.dataset.value;
      let value = null;
      if (rawValue !== '') {
        const numeric = Number(rawValue);
        value = Number.isFinite(numeric) ? numeric : rawValue;
      }
      await publishCommand(button.dataset.key, button.dataset.action, value);
    });
  });

  const metricSelect = deviceDetail.querySelector('#metric-select');
  if (metricSelect) {
    metricSelect.addEventListener('change', (event) => setSelectedMetricKey(detail.id, event.target.value));
  }
}

async function publishCommand(commandKey, action, value = null) {
  if (!state.selectedDeviceId) return;
  try {
    await fetchJson(`/api/v1/devices/${state.selectedDeviceId}/commands`, {
      method: 'POST',
      body: JSON.stringify({ command_key: commandKey, action, value }),
    });
    connectionLabel.textContent = `Comando ${action} enviado para ${labelForKey(commandKey)}`;
    // Não chama loadSelectedDevice() — o WebSocket já atualiza o estado via applyDeviceUpdate
  } catch (error) {
    connectionLabel.textContent = error.message;
  }
}

async function refreshDashboard() {
  // Impede chamadas concorrentes: se um refresh já está em curso, descarta o novo
  if (_refreshInProgress) return;
  _refreshInProgress = true;
  try {
    const devices = await fetchJson('/api/v1/devices');
    state.devices = devices;
    const hashDeviceId = parseHashDeviceId();
    if (hashDeviceId) state.selectedDeviceId = hashDeviceId;
    if (!state.selectedDeviceId && devices.length) {
      state.selectedDeviceId = devices[0].id;
      setHashDeviceId(state.selectedDeviceId);
    }
    if (state.selectedDeviceId && !devices.find((device) => device.id === state.selectedDeviceId)) {
      state.selectedDeviceId = devices[0]?.id || null;
      if (state.selectedDeviceId) setHashDeviceId(state.selectedDeviceId);
    }
    renderOverview(devices);
    renderDevices(devices);
    await loadSelectedDevice();
  } finally {
    _refreshInProgress = false;
  }
}

async function loadSelectedDevice() {
  if (!state.selectedDeviceId) {
    renderDetail(null);
    return;
  }
  try {
    const detail = await fetchJson(`/api/v1/devices/${state.selectedDeviceId}?history_limit=60`);
    // Seed do liveHistory com dados do DB na primeira carga do device
    // Não sobrescreve se já tiver dados real-time acumulados
    if (!state.liveHistory[detail.id] || state.liveHistory[detail.id].length === 0) {
      if (detail.history && detail.history.length > 0) {
        state.liveHistory[detail.id] = detail.history.map((h) => ({
          recorded_at: h.recorded_at,
          payload: h.payload,
        }));
      }
    }
    renderDetail(detail);
  } catch (error) {
    detailCaption.textContent = error.message;
    renderDetail(null);
  }
}

function scheduleRefresh() {
  window.clearTimeout(state.refreshTimer);
  state.refreshTimer = window.setTimeout(() => {
    refreshDashboard().catch((error) => {
      connectionLabel.textContent = error.message;
    });
  }, 400);
}

function connectSocket() {
  const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws';
  state.socket = new WebSocket(`${protocol}://${window.location.host}/ws/live`);

  state.socket.addEventListener('open', () => {
    connectionLabel.textContent = 'Stream MQTT/WebSocket ativo';
    state.socket.send('hello');
  });

  state.socket.addEventListener('message', (event) => {
    let data;
    try {
      data = JSON.parse(event.data);
    } catch (_) {
      // payload não-JSON: ignorar silenciosamente
      return;
    }

    if (data.type === 'hello') return; // handshake inicial — ignorar

    // Atualização cirúrgica: NÃO re-busca a lista, NÃO re-renderiza o grid inteiro,
    // NÃO altera state.selectedDeviceId — elimina a oscilação de device
    if (data.type === 'device_update' && data.device) {
      applyDeviceUpdate(data.device);
      return;
    }

    // Eventos desconhecidos: ignorar. NÃO chamar scheduleRefresh() —
    // isso dispararia renderDetail() que destroi o chart-target e apaga o histórico RAM
  });

  state.socket.addEventListener('close', () => {
    connectionLabel.textContent = 'Stream reconectando...';
    window.setTimeout(connectSocket, 1500);
  });

  state.socket.addEventListener('error', () => {
    connectionLabel.textContent = 'Erro no stream ao vivo';
  });
}

window.addEventListener('hashchange', async () => {
  const deviceId = parseHashDeviceId();
  // Ignora se já é o device selecionado (evita duplo loadSelectedDevice no startup)
  if (deviceId && deviceId !== state.selectedDeviceId) {
    state.selectedDeviceId = deviceId;
    renderDevices(state.devices);
    await loadSelectedDevice();
  }
});

refreshButton.addEventListener('click', () => {
  refreshDashboard().catch((error) => { connectionLabel.textContent = error.message; });
});
newDeviceButton.addEventListener('click', openCreateForm);
cancelDeviceButton.addEventListener('click', closeForm);
formUniqueIdentifier.addEventListener('blur', autoFillTopicsFromIdentifier);

deviceForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const payload = {
    name: formName.value.trim(),
    description: formDescription.value.trim(),
    device_type: formDeviceType.value.trim(),
    unique_identifier: formUniqueIdentifier.value.trim(),
    telemetry_topic: formTelemetryTopic.value.trim(),
    status_topic: formStatusTopic.value.trim(),
    command_topic: formCommandTopic.value.trim(),
  };

  try {
    if (state.formMode === 'edit' && formDeviceId.value) {
      await fetchJson(`/api/v1/devices/${formDeviceId.value}`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      });
      connectionLabel.textContent = `Device ${payload.name} atualizado`;
    } else {
      const created = await fetchJson('/api/v1/devices', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      state.selectedDeviceId = created.id;
      connectionLabel.textContent = `Device ${payload.name} criado`;
    }
    closeForm();
    await refreshDashboard();
  } catch (error) {
    connectionLabel.textContent = error.message;
  }
});

// Inicia o WebSocket real-time (substitui o polling de 30s)
connectSocket();

// Carga inicial dos devices via HTTP
refreshDashboard().catch((error) => { connectionLabel.textContent = error.message; });
