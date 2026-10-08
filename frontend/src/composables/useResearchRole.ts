import { computed } from 'vue'
import { useAuthStore } from '@/stores/auth'
import type { StudyRole } from '@/types/research'

/**
 * Research permissions as the UI needs them. Mirrors
 * backend/apps/research/permissions.py — the server enforces every rule; this
 * only decides what to offer.
 *
 *   create a study      profile role 'researcher' (granted by staff) or staff
 *   lead                status, settings, team
 *   lead + researcher   write consent/instruments/campaigns, export, LRS keys
 *   + assistant         read everything, review evidence
 */
export function useResearchRole() {
  const authStore = useAuthStore()
  const isResearcher = computed(
    () =>
      authStore.isAuthenticated &&
      (authStore.user?.profile?.role?.slug === 'researcher' || !!authStore.user?.is_staff),
  )
  return {
    canCreateStudy: isResearcher,
    canSeeTeamArea: isResearcher,
  }
}

export const isLead = (role: StudyRole | null | undefined) => role === 'lead'
/** Data roles: write the study's children, export, manage LRS credentials. */
export const canWriteData = (role: StudyRole | null | undefined) => role === 'lead' || role === 'researcher'
export const canReview = (role: StudyRole | null | undefined) =>
  role === 'lead' || role === 'researcher' || role === 'assistant'
