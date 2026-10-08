/**
 * The platform's xAPI profile — mirror of backend/apps/research/xapi_profile.py.
 * Standard ADL IRIs where one fits; platform IRIs under XAPI_BASE otherwise.
 * The server's export codebook is generated from the Python side, so when a
 * verb/activity/extension is added there, add it here (and vice versa).
 */

export const XAPI_BASE = 'https://heritageplatform.ddns.net/xapi'
export const XAPI_VERSION = '1.0.3'

export const VERBS = {
  experienced: 'http://adlnet.gov/expapi/verbs/experienced',
  attempted: 'http://adlnet.gov/expapi/verbs/attempted',
  answered: 'http://adlnet.gov/expapi/verbs/answered',
  completed: 'http://adlnet.gov/expapi/verbs/completed',
  passed: 'http://adlnet.gov/expapi/verbs/passed',
  failed: 'http://adlnet.gov/expapi/verbs/failed',
  arrived: `${XAPI_BASE}/verbs/arrived`,
  submitted: `${XAPI_BASE}/verbs/submitted`,
  searched: `${XAPI_BASE}/verbs/searched`,
  'used-ai': `${XAPI_BASE}/verbs/used-ai`,
  voided: 'http://adlnet.gov/expapi/verbs/voided',
} as const

export type VerbKey = keyof typeof VERBS

export const ACTIVITY_TYPES = {
  'heritage-item': `${XAPI_BASE}/activities/heritage-item`,
  route: `${XAPI_BASE}/activities/route`,
  'route-stop': `${XAPI_BASE}/activities/route-stop`,
  unit: 'http://adlnet.gov/expapi/activities/lesson',
  question: 'http://adlnet.gov/expapi/activities/cmi.interaction',
  campaign: `${XAPI_BASE}/activities/campaign`,
} as const

export type ActivityTypeKey = keyof typeof ACTIVITY_TYPES

export const EXTENSIONS = {
  city: `${XAPI_BASE}/extensions/city`,
  parish: `${XAPI_BASE}/extensions/parish`,
  unit: `${XAPI_BASE}/extensions/unit`,
  block: `${XAPI_BASE}/extensions/block`,
  study: `${XAPI_BASE}/extensions/study`,
} as const

/** Actor home page; the server replaces every actor with the study pseudonym. */
export const ACCOUNT_HOMEPAGE = `${XAPI_BASE}/participants`

/**
 * Object IRI of a platform activity: `${XAPI_BASE}/activities/<type>/<id>`
 * (e.g. heritage-item/42). The type segment doubles as the activity type IRI.
 */
export function activityId(type: Extract<ActivityTypeKey, 'heritage-item' | 'route' | 'route-stop' | 'campaign'>, id: string | number): string {
  return `${ACTIVITY_TYPES[type]}/${encodeURIComponent(String(id))}`
}

/**
 * The catalogue search has no activity type in the server profile yet; the
 * object is the catalogue itself and the query goes in result.response.
 */
export const CATALOGUE_ACTIVITY = `${XAPI_BASE}/activities/catalogue`
