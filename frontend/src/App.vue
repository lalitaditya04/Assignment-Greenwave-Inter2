<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  Chart,
  LineController,
  LineElement,
  PointElement,
  LinearScale,
  TimeScale,
  CategoryScale,
  Filler,
  Legend,
  Tooltip
} from 'chart.js'

Chart.register(
  LineController,
  LineElement,
  PointElement,
  LinearScale,
  TimeScale,
  CategoryScale,
  Filler,
  Legend,
  Tooltip
)

const apiBase = import.meta.env.VITE_API_BASE_URL || ''
const streamSrc = `${apiBase}/api/stream`

const status = ref({ frame_count: 0, fps: 0, uptime_sec: 0, model_loaded: false })
const live = ref({
  density: 0,
  flow_rate: 0,
  congestion_level: 'LOW',
  avg_confidence: 0,
  detection_count: 0
})
const alerts = ref([])
const reconnecting = ref(false)
const confidenceThreshold = ref(0.4)

let eventSource = null
let historyTimer = null
let statusTimer = null
let alertsTimer = null
let chart = null

const unackCount = computed(() => alerts.value.filter(a => a.acknowledged === 0).length)
const congestionClass = computed(() => `badge badge--${live.value.congestion_level.toLowerCase()}`)
const modelStatus = computed(() =>
  status.value.model_loaded
    ? { label: 'Model online', dot: 'dot--green' }
    : { label: 'Model offline', dot: 'dot--red' }
)

async function fetchStatus() {
  const res = await fetch(`${apiBase}/api/status`)
  status.value = await res.json()
}

async function fetchSettings() {
  const res = await fetch(`${apiBase}/api/settings`)
  const json = await res.json()
  confidenceThreshold.value = json.confidence_threshold
}

async function updateConfidence(event) {
  const threshold = parseFloat(event.target.value)
  confidenceThreshold.value = threshold
  await fetch(`${apiBase}/api/settings`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ confidence_threshold: threshold })
  })
}

async function fetchHistory() {
  const res = await fetch(`${apiBase}/api/metrics/history?minutes=60`)
  const json = await res.json()
  const labels = json.points.map(p => new Date(p.ts * 1000).toLocaleTimeString())
  const density = json.points.map(p => Number(p.density_avg))
  const flow   = json.points.map(p => Number(p.flow_rate))

  if (!chart) {
    const ctx = document.getElementById('historyChart')
    chart = new Chart(ctx, {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: 'Avg Density',
            data: density,
            borderColor: '#818cf8',
            backgroundColor: 'rgba(129,140,248,0.10)',
            fill: true,
            tension: 0.4,
            pointRadius: 3,
            pointHoverRadius: 6,
          },
          {
            label: 'Flow Rate (veh/min)',
            data: flow,
            borderColor: '#fbbf24',
            backgroundColor: 'rgba(251,191,36,0.10)',
            fill: true,
            tension: 0.4,
            pointRadius: 3,
            pointHoverRadius: 6,
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: {
            position: 'top',
            labels: { boxWidth: 12, font: { size: 11 }, color: '#94a3b8' }
          },
          tooltip: {
            backgroundColor: '#0f172a',
            titleColor: '#e2e8f0',
            bodyColor: '#94a3b8',
            borderColor: 'rgba(255,255,255,0.08)',
            borderWidth: 1,
          }
        },
        scales: {
          x: {
            ticks: { maxRotation: 30, font: { size: 10 }, color: '#64748b' },
            grid: { color: 'rgba(148,163,184,0.08)' }
          },
          y: {
            beginAtZero: true,
            ticks: { font: { size: 10 }, color: '#64748b' },
            grid: { color: 'rgba(148,163,184,0.08)' }
          }
        }
      }
    })
  } else {
    chart.data.labels = labels
    chart.data.datasets[0].data = density
    chart.data.datasets[1].data = flow
    chart.update('none')
  }
}

async function fetchAlerts() {
  const res = await fetch(`${apiBase}/api/alerts?limit=50`)
  const json = await res.json()
  alerts.value = json.alerts || []
}

function connectEvents() {
  if (eventSource) eventSource.close()
  eventSource = new EventSource(`${apiBase}/api/events`)
  eventSource.onmessage = evt => {
    live.value = JSON.parse(evt.data)
    reconnecting.value = false
  }
  eventSource.addEventListener('metrics', evt => {
    live.value = JSON.parse(evt.data)
    reconnecting.value = false
  })
  eventSource.onerror = () => { reconnecting.value = true }
}

function formatUptime(sec) {
  const s = Math.floor(sec)
  if (s < 60) return `${s}s`
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s`
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`
}

onMounted(async () => {
  await Promise.all([fetchStatus(), fetchHistory(), fetchAlerts(), fetchSettings()])
  connectEvents()
  historyTimer = setInterval(fetchHistory, 30_000)
  statusTimer  = setInterval(fetchStatus,  5_000)
  alertsTimer  = setInterval(fetchAlerts,  10_000)
})

onBeforeUnmount(() => {
  if (eventSource) eventSource.close()
  if (historyTimer) clearInterval(historyTimer)
  if (statusTimer)  clearInterval(statusTimer)
  if (alertsTimer)  clearInterval(alertsTimer)
  if (chart) chart.destroy()
})
</script>

<template>
  <div class="app">

    <!-- ── Top bar ──────────────────────────────────────── -->
    <header class="topbar">
      <div class="topbar__brand">
        <span class="topbar__icon">🚦</span>
        <div>
          <h1 class="topbar__title">Traffic Analytics</h1>
          <p class="topbar__sub">Real-time monitoring dashboard</p>
        </div>
      </div>

      <div class="topbar__chips">
        <!-- model chip — gradient-button default (dark purple) -->
        <div class="g-chip">
          <span :class="['dot', modelStatus.dot]"></span>
          {{ modelStatus.label }}
        </div>

        <!-- stat chips — gradient-button-variant (blue-green) -->
        <div class="g-chip g-chip--variant">
          <span class="g-chip__label">FPS</span>
          <span class="g-chip__val">{{ status.fps }}</span>
        </div>
        <div class="g-chip g-chip--variant">
          <span class="g-chip__label">Frames</span>
          <span class="g-chip__val">{{ status.frame_count.toLocaleString() }}</span>
        </div>
        <div class="g-chip g-chip--variant">
          <span class="g-chip__label">Uptime</span>
          <span class="g-chip__val">{{ formatUptime(status.uptime_sec) }}</span>
        </div>
        <div v-if="reconnecting" class="g-chip g-chip--warn">⚠ SSE reconnecting…</div>
      </div>
    </header>

    <!-- ── Grid ──────────────────────────────────────────── -->
    <main class="grid">

      <!-- Panel 1 — Live Feed -->
      <section class="dc-card">
        <div class="dc-card__inner">
          <div class="card__head">
            <h2 class="card__title">Live Feed</h2>
            <span class="tag">MJPEG</span>
          </div>
          <div class="feed-wrap">
            <img :src="streamSrc" alt="Live traffic stream" class="feed-img" />
            <div class="feed-overlay">
              <span>🎯 {{ live.detection_count }} detected</span>
              <span>⚡ {{ status.fps }} fps</span>
            </div>
          </div>
        </div>
      </section>

      <!-- Panel 2 — Live Metrics -->
      <section class="dc-card">
        <div class="dc-card__inner">
          <div class="card__head">
            <h2 class="card__title">Live Metrics</h2>
            <span :class="congestionClass">{{ live.congestion_level }}</span>
          </div>

          <div class="metric-grid">
            <div class="metric-tile">
              <span class="metric-tile__num">{{ live.density }}</span>
              <span class="metric-tile__label">Vehicles in frame</span>
            </div>
            <div class="metric-tile">
              <span class="metric-tile__num">{{ live.flow_rate }}</span>
              <span class="metric-tile__label">Vehicles / min</span>
            </div>
          </div>

          <div class="metric-row">
            <span class="metric-row__label">Avg confidence</span>
            <span class="metric-row__val">{{ live.avg_confidence }}</span>
          </div>

          <div class="slider-block">
            <div class="slider-block__header">
              <span class="metric-row__label">Confidence threshold</span>
              <span class="slider-block__val">{{ confidenceThreshold.toFixed(2) }}</span>
            </div>
            <input
              type="range"
              min="0.05" max="0.95" step="0.05"
              :value="confidenceThreshold"
              @change="updateConfidence"
              class="slider"
            />
            <div class="slider-block__ticks">
              <span>0.05</span><span>0.50</span><span>0.95</span>
            </div>
          </div>
        </div>
      </section>

      <!-- Panel 3 — Historical Chart -->
      <section class="dc-card dc-card--wide">
        <div class="dc-card__inner">
          <div class="card__head">
            <h2 class="card__title">Historical Chart</h2>
            <span class="tag">Last 60 min · auto-refreshes every 30 s</span>
          </div>
          <div class="chart-wrap">
            <canvas id="historyChart"></canvas>
          </div>
        </div>
      </section>

      <!-- Panel 4 — Alert Feed -->
      <section class="dc-card">
        <div class="dc-card__inner">
          <div class="card__head">
            <h2 class="card__title">Alert Feed</h2>
            <span v-if="unackCount > 0" class="badge badge--high badge--pill">
              {{ unackCount }} unacked
            </span>
            <span v-else class="tag tag--green">All clear</span>
          </div>

          <div v-if="alerts.length === 0" class="empty-state">
            No HIGH congestion alerts yet
          </div>
          <ul v-else class="alert-list">
            <li v-for="a in alerts" :key="a.id" class="alert-item">
              <div class="alert-item__left">
                <span class="alert-item__icon">🔴</span>
                <span class="alert-item__level">{{ a.congestion_level }}</span>
              </div>
              <div class="alert-item__right">
                <span class="alert-item__peak">Peak {{ a.peak_density }} veh</span>
                <span class="alert-item__time">{{ new Date(a.ts * 1000).toLocaleTimeString() }}</span>
              </div>
            </li>
          </ul>
        </div>
      </section>

    </main>
  </div>
</template>
