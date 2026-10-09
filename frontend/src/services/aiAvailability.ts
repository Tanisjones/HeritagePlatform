import { computed, ref } from 'vue'
import { aiService } from '@/services/api'

const available = ref<boolean | null>(null)
const askAnonymous = ref(false)
const loading = ref(false)

export function useAIAvailability() {
  const isAvailable = computed(() => available.value === true)
  const isKnown = computed(() => available.value !== null)

  async function refresh() {
    if (loading.value) return
    loading.value = true
    try {
      const res = await aiService.status()
      available.value = Boolean(res.available)
      askAnonymous.value = Boolean(res.ask_heritage_anonymous)
    } catch {
      available.value = false
    } finally {
      loading.value = false
    }
  }

  function markUnavailable() {
    available.value = false
  }

  /** "Pregúntale al patrimonio" is open to signed-out visitors. */
  const askOpenToVisitors = computed(() => askAnonymous.value)

  return { isAvailable, isKnown, loading, refresh, markUnavailable, askOpenToVisitors }
}

