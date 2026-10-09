import { describe, it, expect } from 'vitest'
import { resolveAiError } from '@/composables/useAiError'
import es from '@/i18n/locales/es.json'
import en from '@/i18n/locales/en.json'

const httpError = (status: number, data?: unknown) => ({ response: { status, data } })

describe('resolveAiError', () => {
  it('treats only a real outage as unavailable', () => {
    expect(resolveAiError(httpError(503, { detail: 'x', code: 'ai_unavailable' }))).toEqual({
      key: 'ai.unavailable',
      unavailable: true,
    })
    // A bare 503 (e.g. a proxy) is still an outage.
    expect(resolveAiError(httpError(503)).unavailable).toBe(true)
  })

  it.each([
    [413, 'ai_input_too_large', 'ai.errors.inputTooLarge'],
    [502, 'ai_output_truncated', 'ai.errors.outputTruncated'],
    [502, 'ai_invalid_output', 'ai.errors.invalidOutput'],
    [422, 'ai_blocked', 'ai.errors.blocked'],
    [429, 'ai_budget_exceeded', 'ai.errors.budgetExceeded'],
    [429, 'ai_rate_limited', 'ai.rateLimited'],
    [429, 'ai_provider_busy', 'ai.rateLimited'],
    [502, 'ai_provider_error', 'ai.errors.providerError'],
    [504, 'ai_timeout', 'ai.errors.timeout'],
    // Coded per-request errors stay per-request even behind a status rewrite.
    [503, 'ai_provider_error', 'ai.errors.providerError'],
    // Unit-designer stream guards (JSON before the stream starts).
    [429, 'ai_stream_busy', 'ai.errors.streamBusy'],
    [429, 'ai_capacity', 'ai.errors.capacity'],
  ])('%i %s → %s, AI stays enabled', (status, code, key) => {
    expect(resolveAiError(httpError(status, { detail: 'x', code }))).toEqual({ key, unavailable: false })
  })

  it('falls back by status, then to the generic message', () => {
    expect(resolveAiError(httpError(413, '<html>nginx</html>')).key).toBe('ai.errors.inputTooLarge')
    expect(resolveAiError(httpError(429)).key).toBe('ai.rateLimited')
    expect(resolveAiError(httpError(502)).key).toBe('ai.genericError')
    expect(resolveAiError(new Error('Network Error'))).toEqual({ key: 'ai.genericError', unavailable: false })
    // Uncoded 401/403/400 are specific, per-request messages — not the generic one.
    expect(resolveAiError(httpError(401, { detail: 'x' }))).toEqual({ key: 'ai.errors.sessionExpired', unavailable: false })
    expect(resolveAiError(httpError(403, { detail: 'x' }))).toEqual({ key: 'ai.errors.forbidden', unavailable: false })
    expect(resolveAiError(httpError(400, { messages: ['x'] }))).toEqual({ key: 'ai.errors.badRequest', unavailable: false })
  })

  it('honours caller key overrides', () => {
    const keys = {
      unavailable: 'curatorReview.aiReview.unavailable',
      rateLimited: 'curatorReview.aiReview.tooManyRequests',
      generic: 'curatorReview.aiReview.requestFailed',
    }
    expect(resolveAiError(httpError(503), keys).key).toBe(keys.unavailable)
    expect(resolveAiError(httpError(429), keys).key).toBe(keys.rateLimited)
    expect(resolveAiError(httpError(500), keys).key).toBe(keys.generic)
  })

  it('every specific key exists in both locales', () => {
    for (const name of ['inputTooLarge', 'outputTruncated', 'invalidOutput', 'blocked', 'budgetExceeded', 'timeout', 'providerError', 'streamBusy', 'capacity', 'sessionExpired', 'forbidden', 'badRequest']) {
      expect((es as any).ai.errors[name]).toBeTruthy()
      expect((en as any).ai.errors[name]).toBeTruthy()
    }
  })
})
