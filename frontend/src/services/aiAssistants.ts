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
  /** Accept a proposal → a DRAFT lesson plan (ai_assisted). */
  create: async (unit: DesignerUnit, citySlug?: string | null) =>
    (await api.post<DesignerCreateResponse>('/ai/unit-designer/create/', { unit }, cityParams(citySlug))).data,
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
  propose: async (payload: PhotoProposalRequest, citySlug?: string | null) =>
    (await api.post<PhotoProposalResponse>('/ai/assist/contribution-from-photo/', payload, cityParams(citySlug)))
      .data,
}

export const aiJobService = {
  transcribe: async (media: string, language?: string) =>
    (await api.post<AiJob>('/ai/jobs/', { kind: 'transcribe', media, ...(language ? { language } : {}) })).data,
  get: async (id: string, signal?: AbortSignal) => (await api.get<AiJob>(`/ai/jobs/${id}/`, { signal })).data,
}
