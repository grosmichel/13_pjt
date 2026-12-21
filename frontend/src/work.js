import { ref, onBeforeUnmount } from 'vue'
import { useStore } from './store'
import { api, list, explain } from './api'

export function useWork() {
  const store = useStore()
  const busy = ref(false),
    error = ref(''),
    note = ref('')
  const id = store.workplace.id
  const base = 'workplaces/' + id + '/'
  let active = true
  onBeforeUnmount(() => {
    active = false
  })
  async function run(task, success = '') {
    if (busy.value) return
    error.value = note.value = ''
    busy.value = true
    try {
      await task()
      note.value = success
    } catch (e) {
      error.value = explain(e)
    } finally {
      busy.value = false
    }
  }
  async function write(path, fields = {}, method = 'post', withId = false) {
    const data = { ...fields, expected_revision: store.workplace.revision }
    if (withId) data.request_id = crypto.randomUUID()
    const response = await api({
      url: base + path,
      method,
      data,
      timeout: path.endsWith('/analyze/') ? 110000 : 60000,
    })
    // 사업장을 전환한 뒤 도착한 이전 요청은 현재 사업장의 상태를 바꾸지 않는다.
    if (!active || store.workplace?.id !== id) throw Error('화면이 변경되었습니다.')
    let site
    try {
      site = (await api.get(base)).data
    } catch {
      throw Error(
        '요청은 처리됐지만 최신 정보를 가져오지 못했습니다. 다시 제출하기 전에 새로고침하세요.',
      )
    }
    if (!active || store.workplace?.id !== id) throw Error('화면이 변경되었습니다.')
    if (site.id !== id) throw Error('소속이 변경되었습니다. 새로고침하세요.')
    store.choose(site)
    return response.data
  }
  return { store, busy, error, note, run, write, base, rows: (path) => list(base + path) }
}
