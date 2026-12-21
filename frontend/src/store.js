import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from './api'

export const useStore = defineStore('session', () => {
  const user = ref(null)
  const workplace = ref(null)
  const sessionNotice = ref('')
  const manager = computed(() => workplace.value?.role === 'manager')
  function choose(site) {
    workplace.value = site
    if (site) sessionStorage.setItem('site', site.id)
    else sessionStorage.removeItem('site')
  }
  function endSession(notice = '') {
    choose(null)
    user.value = null
    sessionNotice.value = notice
  }
  async function restore() {
    await api.get('auth/csrf/')
    try {
      user.value = (await api.get('auth/me/')).data
    } catch (e) {
      if (![401, 403].includes(e.response?.status)) throw e
    }
    const current = Number(sessionStorage.getItem('site'))
    if (!user.value && current) endSession('로그인 세션이 만료되었습니다. 다시 로그인하세요.')
    if (user.value && current) {
      try {
        choose((await api.get('workplaces/' + current + '/')).data)
      } catch (e) {
        if (![401, 403, 404].includes(e.response?.status)) throw e
        choose(null)
      }
    }
  }
  return { user, workplace, manager, sessionNotice, choose, endSession, restore }
})
