/**
 * V3 Fase 2 — AI assistant clients (JSON endpoints; the designer chat itself
 * streams through services/aiStream.ts). Same axios instance as everything
 * else (JWT + Accept-Language + X-City). Where the record has its own city
 * (a plan, an item), callers pass it and it travels as `?city=`, which the API
 * ranks above X-City — the grounding catalogue must be that record's city,
 * not whatever the user happens to browse.
 *
 * Routes: backend/api/v1/urls.py; views: apps/ai_services/assistant_views.py.
 */
import api from './api'
import { streamSSE, type SSEMessage } from './aiStream'
import { unwrapResults } from '@/utils/pagination'
import type {
  AiJob,
  DesignerCreateResponse,
  DesignerUnit,
  DesignerWireMessage,
  ItemSummary,
  PhotoProposalRequest,
  PhotoProposalResponse,
  QuizGenerateRequest,
  QuizGenerateResponse,
  SummaryLevel,
} from '@/types/ai'

const cityParams = (citySlug?: string | null) => (citySlug ? { params: { city: citySlug } } : {})

export const unitDesignerService = {
  /** POST /ai/chat/unit-designer/ → text/event-stream. */
  chat: (
    payload: { messages: DesignerWireMessage[]; language: string },
    options: { citySlug?: string | null; signal?: AbortSignal; onEvent: (m: SSEMessage) => void },
  ) =>
    streamSSE({
      path: '/ai/chat/unit-designer/',
      body: payload,
      citySlug: options.citySlug,
      signal: options.signal,
      onEvent: options.onEvent,
    }),
  /**
   * Accept a proposal → a DRAFT lesson plan (ai_assisted). The server only
   * accepts a unit it proposed: `proposal_token` comes from the `proposal`
   * event. A 401 is the caller's to handle (no anonymous retry, no redirect —
   * the designer shows its own "session expired" state).
   */
  create: async (unit: DesignerUnit, proposalToken: string | null | undefined, citySlug?: string | null) =>
    (
      await api.post<DesignerCreateResponse>(
        '/ai/unit-designer/create/',
        { unit, proposal_token: proposalToken ?? '' },
        { ...cityParams(citySlug), skipAnonymousRetry: true },
      )
    ).data,
}

export const quizGeneratorService = {
  generate: async (payload: QuizGenerateRequest, citySlug?: string | null) =>
    (await api.post<QuizGenerateResponse>('/ai/assist/quiz-generate/', payload, cityParams(citySlug))).data,
}

export const itemSummaryService = {
  /** Approved summaries for everyone; drafts too for education authors. */
  list: async (heritageItemId: string) =>
    unwrapResults<ItemSummary>(
      (await api.get('/heritage-summaries/', { params: { heritage_item: heritageItemId } })).data,
    ),
  generate: async (
    payload: { heritage_item: string; level: SummaryLevel; language: string },
    citySlug?: string | null,
  ) => (await api.post<ItemSummary>('/heritage-summaries/generate/', payload, cityParams(citySlug))).data,
  /** Editing sends the summary back to draft. */
  update: async (id: string, text: string) =>
    (await api.patch<ItemSummary>(`/heritage-summaries/${id}/`, { text })).data,
  approve: async (id: string) => (await api.post<ItemSummary>(`/heritage-summaries/${id}/approve/`)).data,
}

export const photoAssistService = {
  /**
   * `media` must be the caller's own uploads, not attached to a published
   * item (400 otherwise). The quick flow owns the 401 UX (it parks the draft
   * before sending the user to sign in), so no anonymous retry / redirect.
   */
  propose: async (payload: PhotoProposalRequest, citySlug?: string | null, signal?: AbortSignal) =>
    (
      await api.post<PhotoProposalResponse>('/ai/assist/contribution-from-photo/', payload, {
        ...cityParams(citySlug),
        signal,
        skipAnonymousRetry: true,
      })
    ).data,
}

/** Early uploads the uploader abandons (photo removed, draft discarded). */
export const mediaService = {
  remove: async (id: string) => {
    await api.delete(`/media/${id}/`, { skipAnonymousRetry: true })
  },
  /** Uploader-only metadata edit (e.g. alt_text written after an early upload). */
  update: async (id: string, payload: { alt_text?: string; caption?: string }) => {
    await api.patch(`/media/${id}/`, payload, { skipAnonymousRetry: true })
  },
}

export const aiJobService = {
  /** Education authors only (teacher, curator of any city, staff) — 403 otherwise. */
  transcribe: async (media: string, language?: string) =>
    (await api.post<AiJob>('/ai/jobs/', { kind: 'transcribe', media, ...(language ? { language } : {}) })).data,
  get: async (id: string, signal?: AbortSignal) => (await api.get<AiJob>(`/ai/jobs/${id}/`, { signal })).data,
  /** The caller's jobs for one media file, newest first. */
  listForMedia: async (media: string, signal?: AbortSignal) =>
    unwrapResults<AiJob>((await api.get('/ai/jobs/', { params: { media }, signal })).data),
}
