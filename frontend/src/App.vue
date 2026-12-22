<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useStore } from './store'
import { api, explain } from './api'
import Icon from './components/Icon.vue'
import ThemeToggle from './components/ThemeToggle.vue'
const s = useStore()
const router = useRouter()
const route = useRoute()
const show = ref(false)
const busy = ref(false)
const error = ref('')
const active = (path) => route.path === path || route.path.startsWith(path + '/')
const settings = ['/workplaces', '설정', 'site']
const managerLinks = [
  ['/dashboard', '대시보드', 'home'],
  ['/schedules', '근무표 관리', 'calendar', [
    ['/schedules', '근무표 목록'], ['/workplace-board', '근무 공지와 소통'], ['/datasets', '근무 사례 추천'],
  ]],
  ['/employees', '직원 및 근무 조건', 'users', [
    ['/employees', '직원·계약'], ['/settings/shifts', '교대 유형'], ['/settings/demands', '인력 수요'],
    ['/my-preferences', '근무사항'], ['/data-management', '사업장 데이터'],
  ]],
  ['/leaves', '휴가 및 조율', 'leave', [
    ['/leaves', '휴가 관리'], ['/adjustments', '조건 조율'],
  ]],
  ['/rules/law', '법령 및 규정', 'policy', [
    ['/rules/law', '법령 규칙'], ['/rules/company', '사내 규정 규칙'], ['/policies', '법령 원문·규정 문서'],
  ]],
  settings,
]
const employeeLinks = [
  ['/my-schedule', '내 근무표', 'calendar', [
    ['/my-schedule', '월간 달력'], ['/my-preferences', '날짜별 근무사항'],
  ]],
  ['/my-leaves', '휴가 신청 및 내역', 'leave'],
  ['/my-consents', '변경 동의', 'adjust'],
]
const links = computed(() => !s.workplace ? [settings] : s.manager ? managerLinks : employeeLinks)
function inArea([path, , , children = []]) {
  return active(path) || children.some(([child]) => active(child)) ||
    (path === '/my-schedule' && active('/workplace-board'))
}
const tabs = computed(() => links.value.find(inArea)?.[3] || [])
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
        <p v-if="s.workplace" class="navigation-role">{{ s.manager ? '사업장 관리' : '나의 근무 관리' }}</p>
        <section>
          <router-link
            v-for="item in links"
            :key="item[0]"
            :to="item[0]"
            :class="{ current: inArea(item) }"
            :aria-current="inArea(item) ? 'page' : undefined"
            @click="show = false"
          >
            <Icon :name="item[2]" :size="17" />{{ item[1] }}
          </router-link>
        </section>
        <!-- 좁은 화면에서는 상단 막대 대신 메뉴 안에 사업장과 계정을 둔다. -->
        <section class="mobile-account">
          <router-link to="/workplaces" @click="show = false"
            ><Icon name="site" :size="17" />{{ s.workplace?.name || '사업장 선택' }}</router-link
          >
          <router-link to="/account" @click="show = false"
            ><span class="avatar">{{ s.user.username[0].toUpperCase() }}</span>{{ s.user.username
            }}<b v-if="s.workplace">{{ s.manager ? '관리자' : '직원' }}</b></router-link
          >
          <ThemeToggle />
          <button class="signout" :disabled="busy" @click="logout">
            <Icon name="exit" :size="17" />로그아웃
          </button>
        </section>
      </nav>
    </aside>
    <main>
      <header class="row">
        <router-link to="/workplaces" class="site-link"
          ><Icon name="site" /><span>{{ s.workplace?.name || '사업장 선택' }}</span
          ><Icon name="down" :size="15"
        /></router-link>
        <details class="account push">
          <summary>
            <span class="avatar">{{ s.user.username[0].toUpperCase() }}</span
            ><span class="username">{{ s.user.username }}</span
            ><b v-if="s.workplace">{{ s.manager ? '관리자' : '직원' }}</b
            ><Icon name="down" :size="14" />
          </summary>
          <div class="card">
            <strong>{{ s.user.username }}</strong>
            <p>{{ s.user.email }}</p>
            <router-link to="/account" @click="$event.currentTarget.closest('details').open = false">
              계정 설정
            </router-link>
          </div>
        </details>
        <ThemeToggle class="header-theme" />
        <button class="signout" aria-label="로그아웃" :disabled="busy" @click="logout">
          <Icon name="exit" :size="17" /><span>로그아웃</span>
        </button>
      </header>
      <section class="content">
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <h1>{{ route.meta.title }}</h1>
        <nav v-if="tabs.length" class="section-tabs" aria-label="업무 하위 메뉴">
          <router-link v-for="[path, label] in tabs" :key="path" :to="path"
            :aria-current="active(path) ? 'page' : undefined">{{ label }}</router-link>
        </nav>
        <router-view :key="route.path === '/workplaces' ? route.fullPath : route.fullPath + '-' + s.workplace?.id" />
      </section>
    </main>
  </div>
  <template v-else-if="['public', 'entry'].includes(route.meta.role)">
    <div class="guest-theme"><ThemeToggle /></div>
    <router-view :key="route.path" />
  </template>
</template>
<style scoped>
.shell {
  display: grid;
  grid-template-columns: 218px minmax(0, 1fr);
  min-height: 100dvh;
}
aside {
  height: 100dvh;
  position: sticky;
  top: 0;
  overflow-y: auto;
  background: var(--sidebar);
  border-inline-end: 1px solid var(--line);
  padding: 23px 13px;
  scrollbar-width: thin;
}
.guest-theme {
  position: absolute;
  z-index: 2;
  inset-block-start: 14px;
  inset-inline-end: 14px;
}
#navigation section {
  margin-top: 12px;
  display: grid;
  gap: 3px;
}
.navigation-role {
  font-size: 12px;
  color: var(--muted);
  margin: 24px 12px 0;
}
#navigation a,
.menu,
.site-link,
.signout,
.account summary,
.mode {
  display: flex;
  align-items: center;
  gap: 9px;
}
#navigation a {
  min-height: 44px;
  padding: 9px 11px;
  gap: 10px;
  border-radius: 7px;
  font-size: 14px;
  color: var(--text);
}
#navigation a:hover {
  background: var(--hover);
  text-decoration: none;
}
#navigation .current {
  color: var(--blue-ink);
  font-weight: 700;
  background: var(--blue-soft);
}
aside .brand { color: var(--navy); font-size: 19px; }
.section-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin: -10px 0 18px;
  border-bottom: 1px solid var(--line);
}
.section-tabs a {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  padding: 0 5px;
  border-bottom: 2px solid transparent;
  color: var(--muted);
  font-size: 14px;
}
.section-tabs a[aria-current='page'] {
  color: var(--blue);
  border-color: currentColor;
}
header {
  padding: 13px clamp(14px, 2.3vw, 42px);
  border-bottom: 1px solid var(--line);
  background: var(--panel);
  min-height: 68px;
}
.site-link {
  color: var(--text);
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
  color: var(--muted);
  border: 1px solid var(--line);
  padding: 4px 9px;
  border-radius: 20px;
  gap: 6px;
  font-weight: 600;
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
  color: var(--muted);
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
  background: var(--blue-soft);
  color: var(--blue-ink);
  border-radius: 50%;
  width: 32px;
  height: 32px;
  display: grid;
  place-items: center;
}
.signout {
  color: var(--muted);
  background: var(--panel);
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
#navigation .mobile-account {
  display: none;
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
    background: var(--blue-soft);
    color: var(--navy);
    min-height: 38px;
  }
  .header-theme {
    position: absolute;
    z-index: 1;
    inset-block-start: 10px;
    inset-inline-end: 108px;
  }
  #navigation {
    display: none;
  }
  #navigation.show {
    display: block;
    padding-bottom: 6px;
  }
  main > header.row {
    display: none;
  }
  #navigation .mobile-account {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    border-top: 1px solid var(--line);
    padding-top: 12px;
  }
  .mobile-account a {
    flex: 1 1 100%;
  }
  .mobile-account b {
    margin-left: auto;
    color: var(--muted);
    font-size: 11px;
  }
  .mobile-account .avatar {
    display: grid;
    width: 26px;
    height: 26px;
  }
  .mobile-account .signout {
    flex: 1;
    width: auto;
    justify-content: center;
  }
  #navigation section {
    margin-top: 14px;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  #navigation a {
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
