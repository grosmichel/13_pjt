<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useStore } from './store'
import { api, explain } from './api'
import Icon from './components/Icon.vue'
const s = useStore()
const router = useRouter()
const route = useRoute()
const show = ref(false)
const busy = ref(false)
const error = ref('')
const sections = [
  [
    '근무 운영',
    {
      '/dashboard': 'home',
      '/schedules': 'calendar',
      '/my-schedule': 'calendar',
      '/leaves': 'leave',
      '/my-leaves': 'leave',
      '/adjustments': 'adjust',
      '/my-consents': 'adjust',
      '/my-preferences': 'edit',
    },
  ],
  [
    '사업장 설정',
    {
      '/employees': 'users',
      '/settings/shifts': 'clock',
      '/settings/demands': 'bars',
      '/policies': 'policy',
    },
  ],
  ['자료 및 소통', { '/data-management': 'bars', '/datasets': 'books', '/community': 'chat', '/workplaces': 'site' }],
]
const groups = computed(() =>
  sections
    .map(([name, icons]) => ({
      name,
      links: Object.entries(icons)
        .map(([path, icon]) => ({ path, icon, ...router.resolve(path).meta }))
        .filter(
          (item) =>
            item.role === 'global' ||
            (s.workplace && (!item.role || item.role === s.workplace.role)),
        ),
    }))
    .filter((g) => g.links.length),
)
const active = (path) => route.path === path || route.path.startsWith(path + '/')
watch(
  () => route.path,
  () => {
    show.value = false
  },
)
async function logout() {
  if (busy.value) return
  busy.value = true
  try {
    await api.post('auth/logout/')
    s.endSession()
    await router.replace('/login')
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <div v-if="s.user" class="shell" @keydown.esc="show = false">
    <aside>
      <div class="row">
        <router-link to="/workplaces" class="brand" aria-label="Shift Planner · 처음 화면"
          ><i></i>Shift Planner</router-link
        >
        <button class="menu" aria-controls="navigation" :aria-expanded="show" @click="show = !show">
          <Icon :name="show ? 'close' : 'menu'" />{{ show ? '닫기' : '메뉴' }}
        </button>
      </div>
      <nav id="navigation" :class="{ show }" aria-label="주 메뉴">
        <section v-for="group in groups" :key="group.name">
          <h2>{{ group.name }}</h2>
          <router-link
            v-for="item in group.links"
            :key="item.path"
            :to="item.path"
            :class="{ current: active(item.path) }"
            :aria-current="active(item.path) ? 'page' : undefined"
            @click="show = false"
          >
            <Icon :name="item.icon" />{{ item.title }}
          </router-link>
        </section>
      </nav>
    </aside>
    <main>
      <header class="row">
        <router-link to="/workplaces" class="site-link"
          ><Icon name="site" /><span>{{ s.workplace?.name || '사업장 선택' }}</span
          ><Icon name="down" :size="15"
        /></router-link>
        <span v-if="s.user.mode" class="mode"
          ><i></i>{{ s.user.mode === 'demo' ? '실험' : '운영' }} ·
          {{ s.user.mock ? '모의 응답' : '외부 서버 설정' }}</span
        >
        <details class="account push">
          <summary>
            <span class="avatar">{{ s.user.username[0].toUpperCase() }}</span
            ><span class="username">{{ s.user.username }}</span
            ><b v-if="s.workplace">{{ s.manager ? '관리자' : '직원' }}</b
            ><Icon name="down" :size="14" />
          </summary>
          <div class="card">
            <strong>{{ s.user.username }} · #{{ s.user.id }}</strong>
            <p>{{ s.user.email }}</p>
            <router-link to="/account" @click="$event.currentTarget.closest('details').open = false">
              계정 설정
            </router-link>
            <small v-if="s.workplace">사업장 변경 번호 {{ s.workplace.revision }}</small>
          </div>
        </details>
        <button class="signout" aria-label="로그아웃" :disabled="busy" @click="logout">
          <Icon name="exit" :size="17" /><span>로그아웃</span>
        </button>
      </header>
      <section class="content">
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <h1>{{ route.meta.title }}</h1>
        <router-view :key="route.fullPath + '-' + s.workplace?.id" />
      </section>
    </main>
  </div>
  <router-view v-else-if="['public', 'entry'].includes(route.meta.role)" :key="route.path" />
</template>
<style scoped>
.shell {
  display: grid;
  grid-template-columns: 232px minmax(0, 1fr);
  min-height: 100dvh;
}
aside {
  height: 100dvh;
  position: sticky;
  top: 0;
  overflow-y: auto;
  background: linear-gradient(160deg, #142c54, #0c1c36 80%);
  color: white;
  padding: 26px 15px;
  scrollbar-width: thin;
}
nav section {
  margin-top: 26px;
  display: grid;
  gap: 3px;
}
nav h2 {
  font-size: 12px;
  color: #97adcf;
  letter-spacing: 0.045em;
  margin: 0 14px 7px;
}
nav a,
.menu,
.site-link,
.signout,
.account summary,
.mode {
  display: flex;
  align-items: center;
  gap: 9px;
}
nav a {
  padding: 11px 14px;
  gap: 13px;
  border-radius: 9px;
  font-size: 14px;
  color: #d1ddef;
  font-weight: 500;
}
nav a:hover {
  background: #243e65;
  text-decoration: none;
}
nav .current {
  color: white;
  font-weight: 700;
  background: #245edf;
  box-shadow: 0 3px 10px #0519384d;
}
header {
  padding: 13px clamp(14px, 2.3vw, 42px);
  border-bottom: 1px solid var(--line);
  background: #fff;
  min-height: 68px;
}
.site-link {
  color: #172c49;
  max-width: 42%;
}
.site-link span {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
header.row {
  flex-wrap: nowrap;
}
header .mode,
header .account,
header .signout {
  flex: none;
}
.mode {
  font-size: 12px;
  color: #875008;
  background: #fff5df;
  border: 1px solid #f9e6c4;
  padding: 4px 9px;
  border-radius: 20px;
  gap: 6px;
  font-weight: 600;
}
.mode i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #df890a;
}
.account {
  position: relative;
  font-size: 14px;
}
.account summary {
  margin: 0;
  list-style: none;
}
.account b {
  color: #496181;
  font-size: 12px;
}
.account .card {
  position: absolute;
  z-index: 6;
  top: 42px;
  right: 0;
  width: min(240px, 73vw);
  padding: 18px;
  box-shadow: 0 16px 40px #16315c24;
  overflow-wrap: anywhere;
}
.username {
  max-width: 150px;
  text-overflow: ellipsis;
  overflow: hidden;
  white-space: nowrap;
}
.avatar {
  background: #e1ecff;
  color: #1955ca;
  border-radius: 50%;
  width: 32px;
  height: 32px;
  display: grid;
  place-items: center;
}
.signout {
  color: #50647f;
  background: white;
  font-size: 13px;
  border-left: 1px solid var(--line);
  border-radius: 0;
  padding: 6px 0 6px 16px;
}
.content {
  padding: 30px clamp(14px, 2.3vw, 42px) 58px;
}
.menu {
  display: none;
}
@media (max-width: 1050px) {
  .username,
  .signout span {
    display: none;
  }
}
@media (max-width: 820px) {
  .shell {
    display: block;
  }
  aside {
    position: relative;
    height: auto;
    padding: 12px 16px;
  }
  .menu {
    display: flex;
    margin-left: auto;
    background: #ffffff14;
    min-height: 38px;
  }
  nav {
    display: none;
  }
  nav.show {
    display: block;
    padding-bottom: 6px;
  }
  nav section {
    margin-top: 14px;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  nav h2 {
    grid-column: span 2;
    margin-bottom: 2px;
  }
  nav a {
    padding: 11px 9px;
    gap: 8px;
  }
  header.row {
    gap: 8px;
    font-size: 13px;
    padding: 10px 4%;
    min-height: 54px;
  }
  .account summary {
    gap: 4px;
  }
  .account b {
    font-size: 11px;
  }
  .signout {
    padding: 6px;
    width: 42px;
    min-height: 42px;
    border: none;
  }
  .site-link {
    gap: 4px;
    max-width: 100%;
    flex: 1;
  }
  .mode {
    font-size: 11px;
    padding: 3px 6px;
  }
  .content {
    padding-top: 18px;
  }
}
@media (max-width: 480px) {
  .avatar {
    display: none;
  }
  .account:not(:has(b)) .avatar {
    display: grid;
  }
  .account .card {
    right: -24px;
  }
  .site-link svg:first-child {
    display: none;
  }
}
</style>
