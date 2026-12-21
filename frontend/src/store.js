import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api, list } from './api'

export const useStore = defineStore('session', () => {
  const user = ref(null)
  const workplace = ref(null)
  const manager = computed(() => workplace.value?.role === 'manager')
  function choose(site) {
    workplace.value = site
    if (site) sessionStorage.setItem('site', site.id)
    else sessionStorage.removeItem('site')
  }
  async function restore() {
    await api.get('auth/csrf/')
    try {
      user.value = (await api.get('auth/me/')).data
    } catch (e) {
      if (![401, 403].includes(e.response?.status)) throw e
    }
    const current = Number(sessionStorage.getItem('site'))
    if (user.value && current) choose((await list('workplaces/')).find((s) => s.id === current))
  }
  return { user, workplace, manager, choose, restore }
})
