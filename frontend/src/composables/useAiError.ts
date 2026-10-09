import { useI18n } from 'vue-i18n'
import { useAIAvailability } from '@/services/aiAvailability'

/**
 * Shared mapping of an AI-request error to a localized message, used by every
 * component that calls an aiService.* endpoint (contribution wizard, LOM editor,
 * curator review). The backend returns typed errors `{ detail, code }`:
 *
 *   ai_unavailable       503  real outage / disabled / misconfigured
 *   ai_input_too_large   413  the request exceeds the input cap
 *   ai_output_truncated  502  the model ran out of output budget
 *   ai_invalid_output    502  the model answered something unparseable
 *   ai_provider_error    502  the provider failed this one request
 *   ai_timeout           504  the provider took too long
 *   ai_blocked           422  the provider refused the content
 *   ai_rate_limited /
 *   ai_provider_busy /
 *   ai_budget_exceeded   429  throttled / monthly budget reached
 *   ai_stream_busy       429  a design stream of this user is already running
 *   ai_capacity          429  the site is busy (too many streams), try in a minute
 *
 * Uncoded statuses: 401 → the session expired, 403 → not allowed, 400 → the
 * request was rejected (both are per-request, never "the AI is down").
 *
 * The unit-designer stream reports the same `{ detail, code }` as an SSE
 * `error` event (no HTTP status): use resolveAiStreamError / applyAIStreamError.
 *
 * Only a real outage (ai_unavailable / 503) marks the service down — which
 * hides AI actions app-wide. Every other failure is per-request: show a
 * specific message and keep AI enabled so the user can retry or adjust input.
 *
 * Usage:
 *   const { applyAIError } = useAiError()
 *   catch (err) { applyAIError(err, someErrorRef) }
 */
type AiErrorKeys = { unavailable?: string; rateLimited?: string; generic?: string }

const DEFAULT_KEYS: Required<AiErrorKeys> = {
  unavailable: 'ai.unavailable',
  rateLimited: 'ai.rateLimited',
  generic: 'ai.genericError',
}

export interface AiErrorResolution {
  /** i18n key of the message to show. */
  key: string
  /** True only for a real outage — the caller should mark AI unavailable. */
  unavailable: boolean
}

/** Pure mapping (exported for tests): error → message key + outage flag. */
export function resolveAiError(err: any, keys: AiErrorKeys = {}): AiErrorResolution {
  const k = { ...DEFAULT_KEYS, ...keys }
  const status = err?.response?.status
  const data = err?.response?.data
  const code = data && typeof data === 'object' ? data.code : undefined

  // A coded error other than ai_unavailable is per-request even if a proxy
  // rewrote its status; an uncoded 503 (e.g. nginx with the backend down) is a
  // real outage.
  if (code === 'ai_unavailable' || (status === 503 && !code)) return { key: k.unavailable, unavailable: true }
  if (code === 'ai_input_too_large' || status === 413) return { key: 'ai.errors.inputTooLarge', unavailable: false }
  if (code === 'ai_output_truncated') return { key: 'ai.errors.outputTruncated', unavailable: false }
  if (code === 'ai_invalid_output') return { key: 'ai.errors.invalidOutput', unavailable: false }
  if (code === 'ai_blocked') return { key: 'ai.errors.blocked', unavailable: false }
  if (code === 'ai_timeout' || status === 504) return { key: 'ai.errors.timeout', unavailable: false }
  if (code === 'ai_provider_error') return { key: 'ai.errors.providerError', unavailable: false }
  if (code === 'ai_budget_exceeded') return { key: 'ai.errors.budgetExceeded', unavailable: false }
  if (code === 'ai_stream_busy') return { key: 'ai.errors.streamBusy', unavailable: false }
  if (code === 'ai_capacity') return { key: 'ai.errors.capacity', unavailable: false }
  // SSE `error` events carry no HTTP status: map the throttling codes by name.
  if (status === 429 || code === 'ai_rate_limited' || code === 'ai_provider_busy') {
    return { key: k.rateLimited, unavailable: false }
  }
  if (status === 401) return { key: 'ai.errors.sessionExpired', unavailable: false }
  if (status === 403) return { key: 'ai.errors.forbidden', unavailable: false }
  if (status === 400) return { key: 'ai.errors.badRequest', unavailable: false }
  return { key: k.generic, unavailable: false }
}

/**
 * The streaming chat reports failures mid-stream as an SSE `error` event whose
 * data is the same `{ detail, code }` body the JSON assists answer with —
 * wrap it so it resolves through the same table.
 */
export function resolveAiStreamError(payload: unknown, keys: AiErrorKeys = {}): AiErrorResolution {
  const data = payload && typeof payload === 'object' ? payload : {}
  return resolveAiError({ response: { status: undefined, data } }, keys)
}

export function useAiError() {
  const { t } = useI18n()
  const { markUnavailable } = useAIAvailability()

  /**
   * @param keys optional i18n key overrides for callers that use their own
   *   message namespace (e.g. the curator review uses curatorReview.aiReview.*).
   */
  function applyAIError(err: any, target: { value: string }, keys: AiErrorKeys = {}) {
    const { key, unavailable } = resolveAiError(err, keys)
    target.value = t(key)
    if (unavailable) markUnavailable()
  }

  /** Same as applyAIError, for an SSE `error` event payload. */
  function applyAIStreamError(payload: unknown, target: { value: string }, keys: AiErrorKeys = {}) {
    const { key, unavailable } = resolveAiStreamError(payload, keys)
    target.value = t(key)
    if (unavailable) markUnavailable()
  }

  /** Message only (no ref), for callers that keep errors in reactive objects. */
  function aiErrorMessage(err: any, keys: AiErrorKeys = {}): string {
    const { key, unavailable } = resolveAiError(err, keys)
    if (unavailable) markUnavailable()
    return t(key)
  }

  return { applyAIError, applyAIStreamError, aiErrorMessage }
}
