import { createRouter, createWebHistory } from 'vue-router'
import { useStore } from './store'
import Access from './views/Access.vue'
import Account from './views/Account.vue'
import JoinWorkplace from './views/JoinWorkplace.vue'
import Workplaces from './views/Workplaces.vue'
import Dashboard from './views/Dashboard.vue'
import Records from './views/Records.vue'
import Schedules from './views/Schedules.vue'
import Leaves from './views/Leaves.vue'
import Adjustments from './views/Adjustments.vue'
import Community from './views/Community.vue'
import Datasets from './views/Datasets.vue'
import DataManagement from './views/DataManagement.vue'
import RuleSettings from './views/RuleSettings.vue'

const pages = [
  ['/login', '로그인', Access, 'public'],
  ['/signup', '회원가입', Access, 'public'],
  ['/account', '계정 설정', Account, 'global'],
  ['/join', '사업장 초대', JoinWorkplace, 'entry'],
  ['/workplaces', '사업장 선택', Workplaces, 'global'],
  ['/dashboard', '대시보드', Dashboard, 'manager'],
  ['/schedules', '근무표', Schedules, 'manager'],
  ['/schedules/create', '근무표 생성', Schedules, 'manager'],
  ['/schedules/:id', '근무표 상세', Schedules, 'manager'],
  ['/my-schedule', '내 근무표', Schedules, 'employee'],
  ['/employees', '직원 관리', Records, 'manager'],
  ['/settings/shifts', '교대 유형', Records, 'manager'],
  ['/settings/demands', '인력 수요', Records, 'manager'],
  ['/my-preferences', '근무 요청', Records],
  ['/leaves', '휴가 관리', Leaves, 'manager'],
  ['/my-leaves', '내 휴가', Leaves, 'employee'],
  ['/adjustments', '조건 조율', Adjustments, 'manager'],
  ['/adjustments/:id', '대안 비교', Adjustments, 'manager'],
  ['/my-consents', '변경 동의', Adjustments, 'employee'],
  ['/policies', '법령 및 규정', Records],
  ['/rules/law', '법령 규칙', RuleSettings, 'manager'],
  ['/rules/company', '사내 규정 규칙', RuleSettings, 'manager'],
  ['/datasets', '근무 사례 추천', Datasets, 'global'],
  ['/data-management', '사업장 데이터', DataManagement, 'manager'],
  ['/datasets/scenarios/:id', '사례 상세', Datasets, 'global'],
  ['/community', '커뮤니티', Community, 'global'],
  ['/community/create', '게시글 작성', Community, 'global'],
  ['/community/:id', '게시글 상세', Community, 'global'],
  ['/workplace-board', '근무 공지와 소통', Community],
  ['/workplace-board/create', '게시글 작성', Community],
  ['/workplace-board/:id', '게시글 상세', Community],
]
export const router = createRouter({
  history: createWebHistory(),
  routes: [
    ...pages.map(([path, title, component, role]) => ({ path, component, meta: { title, role } })),
    { path: '/:any(.*)*', redirect: '/dashboard' },
  ],
  scrollBehavior: () => ({ top: 0 }),
})
router.beforeEach((to) => {
  const s = useStore(),
    role = to.meta.role
  document.title = to.meta.title + ' · Shift Planner'
  if (role === 'entry') return true
  if (role === 'public') return s.user ? (to.query.next === 'join' ? '/join' : '/workplaces') : true
  if (!s.user) return '/login'
  if (role === 'global') return true
  if (!s.workplace) return '/workplaces'
  if (role && s.workplace.role !== role) return s.manager ? '/dashboard' : '/my-schedule'
})
