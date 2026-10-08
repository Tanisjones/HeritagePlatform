import api from '@/services/api'
import { unwrapResults } from '@/utils/pagination'
import type {
  Campaign,
  CampaignWrite,
  ConsentForm,
  ConsentFormWrite,
  ConsentPayload,
  FieldEvidence,
  FieldEvidenceSubmit,
  Instrument,
  InstrumentWrite,
  LRSCredential,
  LRSCredentialCreated,
  MyFieldEvidence,
  OpenCampaign,
  Paginated,
  PublicInstrument,
  PublicStudy,
  ReviewStatus,
  RevokeResult,
  Study,
  StudyDashboard,
  StudyMember,
  StudyRole,
  StudyWrite,
  AnswerValue,
} from '@/types/research'

/**
 * Research & data collection API (backend/apps/research). Team endpoints are
 * the study CRUD and its children; participant endpoints live under
 * /research/participation/. Every call goes through the shared axios client
 * (JWT + Accept-Language + X-City).
 */

const MAX_PAGES = 25

/**
 * Fetch every page of a DRF PageNumberPagination list (20/page server-side;
 * the API has no page_size override). Requests `?page=n` relative to the same
 * endpoint instead of following `next` (whose absolute host may be the
 * internal one behind the proxy).
 */
async function listAll<T>(url: string, params: Record<string, unknown> = {}): Promise<T[]> {
  const out: T[] = []
  for (let page = 1; page <= MAX_PAGES; page++) {
    const res = await api.get(url, { params: { ...params, page } })
    const data = res.data as Paginated<T> | T[]
    out.push(...unwrapResults<T>(data))
    if (Array.isArray(data) || !data?.next) break
  }
  return out
}

export const studyService = {
  list: () => listAll<Study>('/research/studies/'),
  get: (id: string) => api.get<Study>(`/research/studies/${id}/`).then((r) => r.data),
  create: (payload: StudyWrite) => api.post<Study>('/research/studies/', payload).then((r) => r.data),
  update: (id: string, payload: Partial<StudyWrite>) =>
    api.patch<Study>(`/research/studies/${id}/`, payload).then((r) => r.data),
  remove: (id: string) => api.delete(`/research/studies/${id}/`),
  dashboard: (id: string) =>
    api.get<StudyDashboard>(`/research/studies/${id}/dashboard/`).then((r) => r.data),
  members: (id: string) => api.get<StudyMember[]>(`/research/studies/${id}/members/`).then((r) => r.data),
  addMember: (id: string, email: string, role: StudyRole) =>
    api.post<StudyMember>(`/research/studies/${id}/members/`, { email, role }).then((r) => r.data),
  removeMember: (id: string, userId: number) =>
    api.delete(`/research/studies/${id}/members/`, { params: { user_id: userId } }),
  /** ZIP of pseudonymised data (blob). */
  exportZip: (id: string) => api.get(`/research/studies/${id}/export/`, { responseType: 'blob' }),
}

export const consentFormService = {
  list: (study: string) => listAll<ConsentForm>('/research/consent-forms/', { study }),
  /** The server assigns the next version number. */
  create: (payload: ConsentFormWrite) =>
    api.post<ConsentForm>('/research/consent-forms/', payload).then((r) => r.data),
  update: (id: number, payload: Partial<ConsentFormWrite>) =>
    api.patch<ConsentForm>(`/research/consent-forms/${id}/`, payload).then((r) => r.data),
  remove: (id: number) => api.delete(`/research/consent-forms/${id}/`),
}

export const instrumentService = {
  list: (study: string) => listAll<Instrument>('/research/instruments/', { study }),
  create: (payload: InstrumentWrite) =>
    api.post<Instrument>('/research/instruments/', payload).then((r) => r.data),
  update: (id: string, payload: Partial<InstrumentWrite>) =>
    api.patch<Instrument>(`/research/instruments/${id}/`, payload).then((r) => r.data),
  remove: (id: string) => api.delete(`/research/instruments/${id}/`),
}

export const campaignService = {
  list: (study: string) => listAll<Campaign>('/research/campaigns/', { study }),
  create: (payload: CampaignWrite) => api.post<Campaign>('/research/campaigns/', payload).then((r) => r.data),
  update: (id: string, payload: Partial<CampaignWrite>) =>
    api.patch<Campaign>(`/research/campaigns/${id}/`, payload).then((r) => r.data),
  remove: (id: string) => api.delete(`/research/campaigns/${id}/`),
  /** Public: open, accepting campaigns in the request city (X-City). */
  open: () => api.get<OpenCampaign[]>('/research/open-campaigns/').then((r) => unwrapResults<OpenCampaign>(r.data)),
}

export const evidenceService = {
  /** Team list (pseudonymised), one page at a time. */
  listForCampaign: (campaign: string, page = 1) =>
    api
      .get<Paginated<FieldEvidence>>('/research/evidence/', { params: { campaign, page } })
      .then((r) => r.data),
  review: (id: string, review_status: ReviewStatus) =>
    api.post<FieldEvidence>(`/research/evidence/${id}/review/`, { review_status }).then((r) => r.data),
  /** Participant: my own evidence (optionally for one campaign). */
  mine: (campaign?: string) =>
    listAll<MyFieldEvidence>('/research/evidence/', { mine: 1, ...(campaign ? { campaign } : {}) }),
  submit: (payload: FieldEvidenceSubmit) =>
    api.post<MyFieldEvidence>('/research/evidence/', payload).then((r) => r.data),
}

export const lrsCredentialService = {
  list: (study: string) => listAll<LRSCredential>('/research/lrs-credentials/', { study }),
  create: (payload: { study: string; label: string; expires_at?: string | null }) =>
    api.post<LRSCredentialCreated>('/research/lrs-credentials/', payload).then((r) => r.data),
  revoke: (id: string) =>
    api.post<LRSCredential>(`/research/lrs-credentials/${id}/revoke/`).then((r) => r.data),
}

export const participationService = {
  join: (code: string) =>
    api.get<PublicStudy>(`/research/participation/join/${encodeURIComponent(code)}/`).then((r) => r.data),
  /** Studies I take part in (active consent). */
  mine: () => api.get<PublicStudy[]>('/research/participation/mine/').then((r) => unwrapResults<PublicStudy>(r.data)),
  consent: (studyId: string, payload: ConsentPayload) =>
    api.post<PublicStudy>(`/research/participation/${studyId}/consent/`, payload).then((r) => r.data),
  revoke: (studyId: string, deleteData: boolean) =>
    api
      .post<RevokeResult>(`/research/participation/${studyId}/revoke/`, { delete_data: deleteData })
      .then((r) => r.data),
  instrument: (id: string) =>
    api.get<PublicInstrument>(`/research/participation/instruments/${id}/`).then((r) => r.data),
  answer: (id: string, answers: Record<string, AnswerValue>) =>
    api.post<{ submitted: boolean }>(`/research/participation/instruments/${id}/`, { answers }).then((r) => r.data),
}

/** A MediaFile as returned by GET /media/{id}/ (only the fields we use). */
export interface MediaFileRef {
  id: string
  file: string | null
  file_type: string
}

export const researchMediaService = {
  get: (id: string) => api.get<MediaFileRef>(`/media/${id}/`).then((r) => r.data),
}
