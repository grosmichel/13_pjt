<script setup>
import { onMounted, ref } from 'vue'
import { api, STATUS_LABELS } from './api'
import ComparePanel from './components/ComparePanel.vue'
import GeneratePanel from './components/GeneratePanel.vue'
import VersionDetail from './components/VersionDetail.vue'

const tab = ref('generate')        // generate | version | compare
const versions = ref([])
const current = ref(null)
const backendError = ref('')

async function refresh() {
  try {
    versions.value = await api.get('/schedules/')
    backendError.value = ''
  } catch (e) {
    backendError.value = `백엔드 연결 실패 (${e.message}). back/에서 python manage.py runserver 실행 여부를 확인하세요.`
  }
}

function open(id) {
  current.value = id
  tab.value = id ? 'version' : 'generate'
  refresh()
}

onMounted(refresh)
</script>

<template>
  <div class="layout">
    <aside>
      <h1>근무표 스케줄러</h1>
      <nav>
        <button :class="{ on: tab === 'generate' }" @click="tab = 'generate'">＋ 새 근무표</button>
        <button :class="{ on: tab === 'compare' }" @click="tab = 'compare'">비교 실험</button>
      </nav>
      <h3 class="small muted" style="margin-top: 1rem">버전</h3>
      <ul class="versions">
        <li
          v-for="v in versions"
          :key="v.id"
          :class="{ on: tab === 'version' && current === v.id }"
          @click="open(v.id)"
        >
          <div>
            <b>#{{ v.id }}</b> {{ v.title }}
            <span v-if="v.confirmed" title="확정">✔</span>
          </div>
          <div class="small">
            <span class="badge" :class="v.status">{{ STATUS_LABELS[v.status] || v.status }}</span>
            <span class="muted"> {{ v.mode }} · {{ v.solver }}</span>
            <span v-if="v.parent" class="muted"> · ← #{{ v.parent }}</span>
          </div>
        </li>
        <li v-if="!versions.length" class="muted small">아직 없음</li>
      </ul>
    </aside>

    <main>
      <p v-if="backendError" class="panel error">{{ backendError }}</p>
      <GeneratePanel v-if="tab === 'generate'" @created="open" />
      <VersionDetail v-else-if="tab === 'version' && current" :id="current" @open="open" @changed="refresh" />
      <ComparePanel v-else-if="tab === 'compare'" />
    </main>
  </div>
</template>

<style scoped>
.layout { display: grid; grid-template-columns: 260px 1fr; min-height: 100vh; }
aside { background: #fff; border-right: 1px solid var(--line); padding: 1rem; overflow-y: auto; max-height: 100vh; position: sticky; top: 0; }
aside h1 { font-size: 1.1rem; margin-bottom: 1rem; }
nav { display: flex; flex-direction: column; gap: .4rem; }
nav button { text-align: left; }
nav button.on { background: #eef2ff; border-color: var(--accent); }
main { padding: 1rem; min-width: 0; }
.versions { list-style: none; padding: 0; margin: 0; }
.versions li { padding: .45rem .5rem; border-radius: 6px; cursor: pointer; margin-bottom: .2rem; }
.versions li:hover { background: #f3f4f6; }
.versions li.on { background: #eef2ff; }
</style>
