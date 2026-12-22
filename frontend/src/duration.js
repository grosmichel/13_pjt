export function formatDuration(minutes) {
  const hours = Math.floor(minutes / 60)
  const remainder = minutes % 60
  if (!hours) return `${remainder}분`
  return remainder ? `${hours}시간 ${remainder}분` : `${hours}시간`
}
