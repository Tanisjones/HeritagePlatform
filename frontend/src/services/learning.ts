/**
 * V3 Fase 1B — learning API clients (activity quizzes, groups, assignments,
 * the in-platform player, teacher grading) and the lesson package export.
 *
 * Kept out of services/api.ts on purpose: it reuses the same axios instance
 * (JWT + Accept-Language + X-City interceptors) without growing the shared
 * file. Routes: backend/api/v1/urls.py (lesson-activities, learning/*).
 */
import api from './api'
import { unwrapResults } from '@/utils/pagination'
import type {
  ActivityQuestion,
  AnswerResult,
  Assignment,
  AssignmentResults,
  AssignmentWrite,
  Attempt,
  GradePayload,
  GroupMember,
  LearningGroup,
  LearningGroupWrite,
  OpenCampaign,
  PackageExportOptions,
  PackageExportParams,
  PlayLesson,
  StudySummary,
  TeacherAnswer,
} from '@/types/learning'
import type { HeritageItem } from '@/types/heritage'

/** An activity's own quiz: GET (key only for editors) / PUT (replace) / import. */
export const activityQuestionService = {
  list: (activityId: string) =>
    api.get<ActivityQuestion[]>(`/lesson-activities/${activityId}/questions/`),
  /** Replaces the whole list; questions without `id` are created. */
  replace: (activityId: string, questions: ActivityQuestion[]) =>
    api.put<ActivityQuestion[]>(`/lesson-activities/${activityId}/questions/`, questions),
  /** Copies the bound heritage item's bank (lom_general) in — appended. */
  importBank: (activityId: string) =>
    api.post<ActivityQuestion[]>(`/lesson-activities/${activityId}/import-bank/`),
}

export const learningGroupService = {
  /** Groups I own (staff: all). Paginated. */
  list: (params?: Record<string, unknown>) => api.get('/learning/groups/', { params }),
  create: (payload: LearningGroupWrite) => api.post<LearningGroup>('/learning/groups/', payload),
  update: (id: string, payload: Partial<LearningGroupWrite>) =>
    api.patch<LearningGroup>(`/learning/groups/${id}/`, payload),
  delete: (id: string) => api.delete(`/learning/groups/${id}/`),
  members: (id: string) => api.get<GroupMember[]>(`/learning/groups/${id}/members/`),
  /** Learner side. `adult_confirmed` must be literally `true` (decision D-4). */
  join: (code: string, adultConfirmed: boolean) =>
    api.post<LearningGroup>('/learning/groups/join/', { code, adult_confirmed: adultConfirmed }),
  /** Groups I belong to (unpaginated; no join codes). */
  mine: () => api.get<LearningGroup[]>('/learning/groups/mine/'),
  leave: (id: string) => api.post(`/learning/groups/${id}/leave/`),
}

export const assignmentService = {
  /** Assignments of groups I own (paginated). */
  list: (params?: Record<string, unknown>) => api.get('/learning/assignments/', { params }),
  /** Assignments of groups I belong to (paginated). */
  mine: (params?: Record<string, unknown>) =>
    api.get('/learning/assignments/', { params: { mine: 1, ...params } }),
  create: (payload: AssignmentWrite) => api.post<Assignment>('/learning/assignments/', payload),
  update: (id: string, payload: Partial<AssignmentWrite>) =>
    api.patch<Assignment>(`/learning/assignments/${id}/`, payload),
  delete: (id: string) => api.delete(`/learning/assignments/${id}/`),
  results: (id: string) => api.get<AssignmentResults>(`/learning/assignments/${id}/results/`),
}

export const playService = {
  get: (lessonId: string) => api.get<PlayLesson>(`/learning/play/${lessonId}/`),
}

export const attemptService = {
  /** My attempts (paginated, newest first). */
  list: (params?: Record<string, unknown>) => api.get('/learning/attempts/', { params }),
  /** Starts an attempt — or returns the open one (200) for the same lesson/assignment. */
  start: (lesson: string, assignment?: string | null) =>
    api.post<Attempt>('/learning/attempts/', assignment ? { lesson, assignment } : { lesson }),
  answer: (attemptId: string, question: string, response: unknown) =>
    api.post<AnswerResult>(`/learning/attempts/${attemptId}/answer/`, { question, response }),
  progress: (attemptId: string, activity: string) =>
    api.post<Attempt>(`/learning/attempts/${attemptId}/progress/`, { activity }),
  complete: (attemptId: string) => api.post<Attempt>(`/learning/attempts/${attemptId}/complete/`),
  answers: (attemptId: string) => api.get<AnswerResult[]>(`/learning/attempts/${attemptId}/answers/`),
}

export const gradingService = {
  /** An attempt's answers, teacher shape (group owner only). Paginated. */
  /** Paginated `{results: TeacherAnswer[]}`. */
  list: (attemptId: string, page = 1) =>
    api.get<{ results: TeacherAnswer[]; next: string | null }>('/learning/answers/', {
      params: { attempt: attemptId, page },
    }),
  grade: (answerId: number, payload: GradePayload) =>
    api.post<AnswerResult>(`/learning/answers/${answerId}/grade/`, payload),
}

/** Read-only lookups into other apps (research is owned by another module). */
export const learningLookupService = {
  /** Studies I belong to, with `my_role`. */
  async myStudies(): Promise<StudySummary[]> {
    return unwrapResults<StudySummary>((await api.get('/research/studies/')).data)
  },
  /** Open campaigns of one city (`?city=` wins over the X-City header). */
  async openCampaigns(citySlug?: string | null): Promise<OpenCampaign[]> {
    const params = citySlug ? { city: citySlug } : undefined
    return unwrapResults<OpenCampaign>((await api.get('/research/open-campaigns/', { params })).data)
  },
  heritageItem: (id: string) => api.get<HeritageItem>(`/heritage-items/${id}/`),
}

// --- lesson package export ---------------------------------------------------

/**
 * Wire params for GET /lesson-plans/{id}/export-scorm/. `study` only in the
 * "LMS + estudio" mode; `mastery` converts the percentage to 0..1 and is
 * omitted when empty (the package then reports completion only).
 * Throws RangeError on an out-of-range pass mark so the dialog can block.
 */
export function buildPackageExportParams(options: PackageExportOptions): PackageExportParams {
  const params: PackageExportParams = { variant: options.variant }
  if (options.study) params.study = options.study
  const raw = options.masteryPercent
  if (raw !== null && raw !== undefined && String(raw).trim() !== '') {
    const percent = Number(raw)
    if (!Number.isFinite(percent) || percent < 0 || percent > 100) {
      throw new RangeError('mastery')
    }
    params.mastery = Math.round(percent * 100) / 10000
  }
  return params
}

export const lessonPackageService = {
  export: (planId: string, params: PackageExportParams) =>
    api.get<Blob>(`/lesson-plans/${planId}/export-scorm/`, { params, responseType: 'blob' }),
}

/**
 * Message out of a failed blob request: the export returns `{error}` (400) or
 * `{detail}` (403) as JSON inside the Blob.
 */
export async function blobErrorMessage(err: unknown, fallback: string): Promise<string> {
  const data = (err as { response?: { data?: unknown } })?.response?.data
  let text = ''
  try {
    if (data instanceof Blob) text = await data.text()
    else if (typeof data === 'string') text = data
    else if (data && typeof data === 'object') text = JSON.stringify(data)
  } catch {
    return fallback
  }
  if (!text) return fallback
  try {
    const parsed = JSON.parse(text) as Record<string, unknown>
    for (const key of ['error', 'detail']) {
      if (typeof parsed[key] === 'string' && parsed[key]) return parsed[key] as string
    }
    const first = Object.values(parsed)[0]
    if (Array.isArray(first) && typeof first[0] === 'string') return first[0]
    if (typeof first === 'string' && first) return first
  } catch {
    /* not JSON (an HTML error page): fall back */
  }
  return fallback
}

/**
 * Every page of a paginated list (DRF PageNumberPagination, page size fixed
 * server-side), following `next` by page number rather than its absolute URL
 * so the request keeps the configured API base.
 */
export async function fetchAllPages<T>(
  fetchPage: (page: number) => Promise<{ data: unknown }>,
  maxPages = 10,
): Promise<T[]> {
  const out: T[] = []
  for (let page = 1; page <= maxPages; page += 1) {
    const { data } = await fetchPage(page)
    out.push(...unwrapResults<T>(data))
    if (!(data as { next?: string | null })?.next) break
  }
  return out
}
