import api from '@/services/api'
import type {
  DataStory,
  DataStoryWrite,
  InquiryCatalogue,
  InquirySpec,
  InterpretResponse,
  Paginated,
  PreviewResponse,
  ResearchAssistResponse,
  ResearchQuestion,
  ResearchQuestionWrite,
  Visualization,
  VisualizationDataResponse,
  VisualizationWrite,
} from '@/types/inquiry'

/**
 * V3 Fase 3 — inquiry API (backend/apps/inquiry). Every call goes through the
 * shared axios client (JWT + Accept-Language + X-City). Lists are city-scoped
 * by X-City; `citySlug` arguments pin a call to one city with `?city=` (it
 * wins over the header), e.g. the builder previewing for a question that
 * belongs to another city than the browsing context.
 */

const cityParam = (citySlug?: string | null) => (citySlug ? { city: citySlug } : {})

/** A DRF list as `{count, results}`, whether paginated or a bare array. */
function asPage<T>(data: Paginated<T> | T[]): Paginated<T> {
  if (Array.isArray(data)) return { count: data.length, results: data }
  return { count: data?.count ?? data?.results?.length ?? 0, next: data?.next ?? null, results: data?.results ?? [] }
}

export interface InquiryListParams {
  mine?: boolean
  status?: string
  question?: string
  visibility?: 'private' | 'group' | 'public'
  page?: number
  city?: string | null
}

function listParams(params: InquiryListParams = {}): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  if (params.mine) out.mine = 'true'
  if (params.status) out.status = params.status
  if (params.question) out.question = params.question
  if (params.visibility) out.visibility = params.visibility
  if (params.page && params.page > 1) out.page = params.page
  if (params.city) out.city = params.city
  return out
}

export const inquiryService = {
  catalogue: (citySlug?: string | null) =>
    api.get<InquiryCatalogue>('/inquiry/catalogue/', { params: cityParam(citySlug) }).then((r) => r.data),

  /** Run an unsaved spec (auth required; 400 `{spec: [...]}` when invalid). */
  preview: (spec: InquirySpec, citySlug?: string | null, signal?: AbortSignal) =>
    api
      .post<PreviewResponse>('/inquiry/preview/', { spec }, { params: cityParam(citySlug), signal })
      .then((r) => r.data),
}

export const questionService = {
  list: (params?: InquiryListParams) =>
    api
      .get<Paginated<ResearchQuestion> | ResearchQuestion[]>('/inquiry/questions/', { params: listParams(params) })
      .then((r) => asPage(r.data)),
  get: (id: string) => api.get<ResearchQuestion>(`/inquiry/questions/${id}/`).then((r) => r.data),
  create: (payload: ResearchQuestionWrite, citySlug?: string | null) =>
    api.post<ResearchQuestion>('/inquiry/questions/', payload, { params: cityParam(citySlug) }).then((r) => r.data),
  update: (id: string, payload: Partial<ResearchQuestionWrite>) =>
    api.patch<ResearchQuestion>(`/inquiry/questions/${id}/`, payload).then((r) => r.data),
  remove: (id: string) => api.delete(`/inquiry/questions/${id}/`),
}

export const visualizationService = {
  list: (params?: InquiryListParams) =>
    api
      .get<Paginated<Visualization> | Visualization[]>('/inquiry/visualizations/', { params: listParams(params) })
      .then((r) => asPage(r.data)),
  /** Every page (capped) of a list — pickers need the whole set. */
  async listAll(params: InquiryListParams = {}, maxPages = 10): Promise<Visualization[]> {
    const out: Visualization[] = []
    for (let page = 1; page <= maxPages; page++) {
      const res = await visualizationService.list({ ...params, page })
      out.push(...res.results)
      if (!res.next || out.length >= res.count) break
    }
    return out
  },
  get: (id: string) => api.get<Visualization>(`/inquiry/visualizations/${id}/`).then((r) => r.data),
  /** The data of a saved visualization (public ones: anyone). */
  data: (id: string) =>
    api.get<VisualizationDataResponse>(`/inquiry/visualizations/${id}/data/`).then((r) => r.data),
  create: (payload: VisualizationWrite, citySlug?: string | null) =>
    api
      .post<Visualization>('/inquiry/visualizations/', payload, { params: cityParam(citySlug) })
      .then((r) => r.data),
  update: (id: string, payload: Partial<VisualizationWrite>) =>
    api.patch<Visualization>(`/inquiry/visualizations/${id}/`, payload).then((r) => r.data),
  remove: (id: string) => api.delete(`/inquiry/visualizations/${id}/`),
  /** Study lead only: clear a study visualization for public use. */
  approvePublication: (id: string) =>
    api.post<Visualization>(`/inquiry/visualizations/${id}/approve-publication/`).then((r) => r.data),
}

export const storyService = {
  list: (params?: InquiryListParams) =>
    api
      .get<Paginated<DataStory> | DataStory[]>('/inquiry/stories/', { params: listParams(params) })
      .then((r) => asPage(r.data)),
  get: (id: string) => api.get<DataStory>(`/inquiry/stories/${id}/`).then((r) => r.data),
  create: (payload: DataStoryWrite, citySlug?: string | null) =>
    api.post<DataStory>('/inquiry/stories/', payload, { params: cityParam(citySlug) }).then((r) => r.data),
  update: (id: string, payload: Partial<DataStoryWrite>) =>
    api.patch<DataStory>(`/inquiry/stories/${id}/`, payload).then((r) => r.data),
  remove: (id: string) => api.delete(`/inquiry/stories/${id}/`),
  /** 400 `{blocks: "…"}` lists the visualizations that must be public first. */
  publish: (id: string) => api.post<DataStory>(`/inquiry/stories/${id}/publish/`).then((r) => r.data),
  unpublish: (id: string) => api.post<DataStory>(`/inquiry/stories/${id}/unpublish/`).then((r) => r.data),
  /** Education authors, published stories only → a draft learning unit. */
  toUnit: (id: string) => api.post<{ lesson: string }>(`/inquiry/stories/${id}/to-unit/`).then((r) => r.data),
}

export const inquiryAiService = {
  /** Question → validated spec + real data (teachers, curators, researchers). */
  researchVisualization: (question: string, language: string, citySlug?: string | null) =>
    api
      .post<ResearchAssistResponse>(
        '/ai/assist/research-visualization/',
        { question, language },
        { params: cityParam(citySlug) },
      )
      .then((r) => r.data),
  interpretVisualization: (visualization: string, language: string) =>
    api
      .post<InterpretResponse>('/ai/assist/interpret-visualization/', { visualization, language })
      .then((r) => r.data),
}
