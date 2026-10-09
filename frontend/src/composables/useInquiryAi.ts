import { computed } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useResearchRole } from '@/composables/useResearchRole'
import { useAIAvailability } from '@/services/aiAvailability'

/**
 * Who may use the inquiry AI helpers (research assistant, "Interpretar"):
 * the server's IsInquiryAuthor — education authors (teachers, curators,
 * staff) and researchers. Everyone else gets a 403, so the UI hides the
 * buttons for them; `available` additionally needs GET /ai/status/.
 */
export function useInquiryAi() {
  const authStore = useAuthStore()
  const { canCreateStudy: isResearcher } = useResearchRole()
  const ai = useAIAvailability()
  const allowed = computed(() => authStore.isAuthenticated && (authStore.isEducationAuthor || isResearcher.value))
  const show = computed(() => allowed.value && ai.isAvailable.value)
  return { allowed, show, available: ai.isAvailable, refresh: ai.refresh }
}
