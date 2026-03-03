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

let eventSource = null
let historyTimer = null
let statusTimer = null
let alertsTimer = null
let chart = null

const unackCount = computed(() => alerts.value.filter(a => a.acknowledged === 0).length)
const congestionClass = computed(() => `badge ${live.value.congestion_level.toLowerCase()}`)

async function fetchStatus() {
  const res = await fetch(`${apiBase}/api/status`)
  status.value = await res.json()
}

async function fetchHistory() {
  const res = await fetch(`${apiBase}/api/metrics/history?minutes=60`)
  const json = await res.json()
  const labels = json.points.map(p => new Date(p.ts * 1000).toLocaleTimeString())
  const density = json.points.map(p => Number(p.density_avg))
  const flow = json.points.map(p => Number(p.flow_rate))

  if (!chart) {
    const ctx = document.getElementById('historyChart')
    chart = new Chart(ctx, {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: 'Density (avg)',
            data: density,
            borderColor: '#0369a1',
            tension: 0.25
          },
          {
            label: 'Flow rate (vehicles/min)',
            data: flow,
            borderColor: '#b45309',
            tension: 0.25
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false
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
  if (eventSource) {
    eventSource.close()
  }

  eventSource = new EventSource(`${apiBase}/api/events`)
  eventSource.onmessage = evt => {
    const payload = JSON.parse(evt.data)
    live.value = payload
    reconnecting.value = false
  }
  eventSource.addEventListener('metrics', evt => {
    const payload = JSON.parse(evt.data)
    live.value = payload
    reconnecting.value = false
  })
  eventSource.onerror = () => {
    reconnecting.value = true
  }
}

onMounted(async () => {
  await Promise.all([fetchStatus(), fetchHistory(), fetchAlerts()])
  connectEvents()

  historyTimer = setInterval(fetchHistory, 30_000)
  statusTimer = setInterval(fetchStatus, 5_000)
  alertsTimer = setInterval(fetchAlerts, 10_000)
})

onBeforeUnmount(() => {
  if (eventSource) eventSource.close()
  if (historyTimer) clearInterval(historyTimer)
  if (statusTimer) clearInterval(statusTimer)
  if (alertsTimer) clearInterval(alertsTimer)
  if (chart) chart.destroy()
})
</script>

<template>
  <main class="page">
    <header class="header">
      <h1>Real-Time Traffic Flow Analytics</h1>
      <div class="status-row">
        <span>Model: {{ status.model_loaded ? 'Loaded' : 'Not Loaded' }}</span>
        <span>FPS: {{ status.fps }}</span>
        <span>Frames: {{ status.frame_count }}</span>
        <span>Uptime: {{ Math.floor(status.uptime_sec) }}s</span>
      </div>
    </header>

    <section class="grid">
      <article class="panel">
        <h2>Live Feed</h2>
        <img :src="streamSrc" alt="Live traffic stream" class="stream" />
        <div class="overlay">Detected: {{ live.detection_count }} | FPS: {{ status.fps }}</div>
      </article>

      <article class="panel">
        <h2>Live Metrics</h2>
        <div class="metrics">
          <p><strong>Vehicle density</strong>: {{ live.density }}</p>
          <p><strong>Flow rate</strong>: {{ live.flow_rate }} vehicles/min</p>
          <p><strong>Avg confidence</strong>: {{ live.avg_confidence }}</p>
          <p>
            <strong>Congestion</strong>:
            <span :class="congestionClass">{{ live.congestion_level }}</span>
          </p>
          <p v-if="reconnecting" class="warning">SSE reconnecting...</p>
        </div>
      </article>

      <article class="panel history">
        <h2>Historical Chart (Last 60 Minutes)</h2>
        <div class="chart-wrap">
          <canvas id="historyChart"></canvas>
        </div>
      </article>

      <article class="panel alerts">
        <h2>Alert Feed <span class="count">{{ unackCount }} unacknowledged</span></h2>
        <ul>
          <li v-for="a in alerts" :key="a.id">
            <span>{{ new Date(a.ts * 1000).toLocaleString() }}</span>
            <strong>{{ a.congestion_level }}</strong>
            <span>Peak: {{ a.peak_density }}</span>
          </li>
        </ul>
      </article>
    </section>
  </main>
</template>
