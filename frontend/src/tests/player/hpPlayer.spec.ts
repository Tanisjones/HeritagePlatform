/// <reference types="node" />
/**
 * The package runtime (backend/apps/education/player/hp-player.js) is a plain
 * script shipped inside every exported SCORM/cmi5 package. It is tested here,
 * against fake LMS APIs, because this is where the browser test tooling lives.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

// Vitest runs from frontend/.
const runtimePath = resolve(process.cwd(), '../backend/apps/education/player/hp-player.js')

let HP: any

function memoryStorage(): Storage {
  const data = new Map<string, string>()
  return {
    get length() { return data.size },
    clear: () => data.clear(),
    getItem: (k: string) => (data.has(k) ? data.get(k)! : null),
    key: (i: number) => Array.from(data.keys())[i] ?? null,
    removeItem: (k: string) => { data.delete(k) },
    setItem: (k: string, v: string) => { data.set(k, String(v)) },
  }
}

beforeAll(() => {
  // Recent Node versions shadow the DOM's localStorage with an unusable
  // global; give the runtime a working one.
  const storage = memoryStorage()
  Object.defineProperty(window, 'localStorage', { value: storage, configurable: true })
  Object.defineProperty(globalThis, 'localStorage', { value: storage, configurable: true })
  ;(window as any).HP_NO_AUTOBOOT = true
  new Function(readFileSync(runtimePath, 'utf-8')).call(window)
  HP = (window as any).HPPlayer
})

const unit = {
  id: 'u1',
  title: 'La Riobamba colonial',
  language: 'es',
  city: 'riobamba',
  license_label: 'CC BY-SA 4.0',
  activities: [
    { id: 'a1', title: 'Lee', kind: 'content', instructions: '<p>Texto</p>', questions: [] },
    {
      id: 'a2',
      title: 'Quiz',
      kind: 'quiz',
      questions: [
        {
          id: 'q1', question_type: 'single_choice', prompt: '¿Siglo?', points: 2, feedback: '1534',
          choices: [{ id: 'a', text: 'XVI', correct: true }, { id: 'b', text: 'XIX' }],
        },
        { id: 'q2', question_type: 'short_answer', prompt: 'Explica', correct_response: '', points: 1 },
      ],
    },
  ],
}

function fakeScorm2004() {
  const values: Record<string, string> = { 'cmi.completion_status': 'not attempted', 'cmi.interactions._count': '0' }
  const calls: string[] = []
  return {
    values,
    calls,
    Initialize: () => { calls.push('Initialize'); return 'true' },
    GetValue: (k: string) => values[k] ?? '',
    SetValue: (k: string, v: string) => { values[k] = v; calls.push(`${k}=${v}`); return 'true' },
    Commit: () => 'true',
    Terminate: () => { calls.push('Terminate'); return 'true' },
  }
}

function fakeScorm12() {
  const values: Record<string, string> = { 'cmi.core.lesson_status': 'not attempted', 'cmi.interactions._count': '0' }
  return {
    values,
    LMSInitialize: () => 'true',
    LMSGetValue: (k: string) => values[k] ?? '',
    LMSSetValue: (k: string, v: string) => { values[k] = v; return 'true' },
    LMSCommit: () => 'true',
    LMSFinish: () => 'true',
  }
}

function click(root: HTMLElement, label: string) {
  const button = Array.from(root.querySelectorAll('button')).find((b) => b.textContent === label)
  if (!button) throw new Error(`No button "${label}"`)
  button.click()
}

async function flush() {
  await new Promise((r) => setTimeout(r, 0))
}

describe('grading (same rules as the server)', () => {
  it('grades every question type', () => {
    const single = unit.activities[1]!.questions[0]!
    expect(HP.grade(single, 'a').correct).toBe(true)
    expect(HP.grade(single, 'b').correct).toBe(false)
    const multiple = { question_type: 'multiple_choice', choices: [{ id: 'x', correct: true }, { id: 'y', correct: true }, { id: 'z' }] }
    expect(HP.grade(multiple, ['y', 'x']).correct).toBe(true)
    expect(HP.grade(multiple, ['x']).correct).toBe(false)
    expect(HP.grade({ question_type: 'true_false', correct_response: 'true' }, ' TRUE ').correct).toBe(true)
    expect(HP.grade({ question_type: 'short_answer', correct_response: 'Pedro  Vicente' }, 'pedro vicente').correct).toBe(true)
    expect(HP.grade({ question_type: 'short_answer', correct_response: '' }, 'algo').correct).toBeNull()
  })

  it('scores only auto-gradable questions (teacher-graded ones are pending)', () => {
    const score = HP.scoreOf(unit, { q1: { correct: true, response: 'a' }, q2: { correct: null, response: 't' } })
    // q2 has no expected answer: it can't count towards the package score.
    expect(score).toMatchObject({ raw: 2, max: 2, answered: 1, pending: 1 })
  })

  it('honours 0-point questions and de-duplicates multiple answers', () => {
    const u = { activities: [{ questions: [{ id: 'z', question_type: 'true_false', correct_response: 'true', points: 0 }, { id: 'm', question_type: 'multiple_choice', points: 1, choices: [{ id: 'x', correct: true }, { id: 'y' }] }] }] }
    expect(HP.scoreOf(u, { z: { correct: true }, m: { correct: true } })).toMatchObject({ raw: 1, max: 1 })
    expect(HP.grade(u.activities[0]!.questions[1], ['x', 'x']).correct).toBe(true)
  })

  it('packs state as valid JSON within the limit, dropping text before progress', () => {
    const many = { id: 'u', activities: [{ questions: Array.from({ length: 40 }, (_, i) => ({ id: `11111111-2222-3333-4444-${String(i).padStart(12, '0')}`, question_type: 'short_answer' })) }] }
    const answers: Record<string, unknown> = {}
    many.activities[0]!.questions.forEach((q) => { answers[q.id] = { response: 'respuesta larga '.repeat(20), correct: null } })
    const state = { index: 1, answers, consent: 'accepted', token: 'tok', registration: 'r', done: true }
    const packed = HP.packState(state, many, 4096)
    expect(packed.length).toBeLessThanOrEqual(4096)
    const back = HP.unpackState(packed, many)
    expect(back).toMatchObject({ index: 1, consent: 'accepted', token: 'tok', done: true })
    expect(Object.keys(back.answers)).toHaveLength(40)
    expect(HP.unpackState('garbage')).toBeNull()
  })

  it('formats SCORM times and identifiers', () => {
    expect(HP.scorm12Time(3725)).toBe('0001:02:05')
    expect(HP.isoDuration(61.4)).toBe('PT61S')
    expect(HP.scorm12Id('q_1f2e-a b')).toBe('q_1f2e-a_b')
  })
})

describe('SCORM 2004 session', () => {
  let root: HTMLElement
  beforeEach(() => {
    document.body.innerHTML = '<main id="hp-app"></main>'
    root = document.getElementById('hp-app')!
    localStorage.clear()
  })

  it('reports completion and score only when the learner finishes', async () => {
    const api = fakeScorm2004()
    const player = new HP.Player(root, unit, { mastery_score: 0.5 }, new HP.Scorm2004(api))
    await player.run()
    expect(api.values['cmi.completion_status']).toBe('incomplete')
    expect(api.values['cmi.success_status']).toBeUndefined()

    click(root, 'Siguiente')
    ;(root.querySelector('input[value="a"]') as HTMLInputElement).checked = true
    click(root, 'Comprobar')
    expect(root.textContent).toContain('¡Correcto!')
    expect(api.values['cmi.interactions.0.result']).toBe('correct')
    expect(api.values['cmi.interactions.0.type']).toBe('choice')
    expect(api.values['cmi.completion_status']).toBe('incomplete')

    click(root, 'Finalizar')
    await flush()
    expect(api.values['cmi.completion_status']).toBe('completed')
    expect(api.values['cmi.score.raw']).toBe('2')
    expect(api.values['cmi.score.max']).toBe('2')
    expect(api.values['cmi.success_status']).toBe('passed')
    expect(root.textContent).toContain('Puntuación: 2 de 2')
    // Closing the tab after finishing must not turn the attempt into "suspend".
    window.dispatchEvent(new Event('pagehide'))
    expect(api.values['cmi.exit']).toBe('normal')
    expect(api.calls).toContain('Terminate')
  })

  it('locks a question once checked (no trying every option)', async () => {
    const api = fakeScorm2004()
    await new HP.Player(root, unit, {}, new HP.Scorm2004(api)).run()
    click(root, 'Siguiente')
    ;(root.querySelector('input[value="b"]') as HTMLInputElement).checked = true
    click(root, 'Comprobar')
    const inputs = root.querySelectorAll('input[name="q-q1"]')
    expect(Array.from(inputs).every((i) => (i as HTMLInputElement).disabled)).toBe(true)
    expect(api.values['cmi.interactions._count'] ?? '0').toBe('0')
    expect(api.values['cmi.interactions.1.id']).toBeUndefined()
  })

  it('never claims success for a unit without a pass mark', async () => {
    const api = fakeScorm2004()
    const player = new HP.Player(root, unit, {}, new HP.Scorm2004(api))
    await player.run()
    click(root, 'Siguiente')
    click(root, 'Finalizar')
    await flush()
    expect(api.values['cmi.completion_status']).toBe('completed')
    expect(api.values['cmi.success_status']).toBeUndefined()
  })

  it('resumes from suspend data', async () => {
    const api = fakeScorm2004()
    api.values['cmi.suspend_data'] = HP.packState({ index: 1, answers: {}, consent: null, registration: 'r', done: false }, unit)
    await new HP.Player(root, unit, {}, new HP.Scorm2004(api)).run()
    expect(root.querySelector('h2')!.textContent).toBe('Quiz')
  })
})

describe('SCORM 1.2 session', () => {
  it('uses the 1.2 data model (0-100 score, lesson_status)', async () => {
    document.body.innerHTML = '<main id="hp-app"></main>'
    const root = document.getElementById('hp-app')!
    const api = fakeScorm12()
    const player = new HP.Player(root, unit, { mastery_score: 0.8 }, new HP.Scorm12(api))
    await player.run()
    expect(api.values['cmi.core.lesson_status']).toBe('incomplete')
    click(root, 'Siguiente')
    ;(root.querySelector('input[value="b"]') as HTMLInputElement).checked = true
    click(root, 'Comprobar')
    expect(api.values['cmi.interactions.0.result']).toBe('wrong')
    expect(api.values['cmi.interactions.0.student_response']).toBe('b') // 2nd option → letter b
    click(root, 'Finalizar')
    await flush()
    expect(api.values['cmi.core.score.raw']).toBe('0')
    expect(api.values['cmi.core.lesson_status']).toBe('failed')
  })
})

describe('adapter detection', () => {
  it('prefers cmi5 launch parameters, then SCORM 2004, then 1.2, then standalone', () => {
    const win: any = { location: { search: '' }, API_1484_11: fakeScorm2004(), parent: null }
    win.parent = win
    expect(HP.detectAdapter(win, 'u').kind).toBe('scorm2004')
    const win12: any = { location: { search: '' }, API: fakeScorm12() }
    win12.parent = win12
    expect(HP.detectAdapter(win12, 'u').kind).toBe('scorm12')
    const lone: any = { location: { search: '' } }
    lone.parent = lone
    expect(HP.detectAdapter(lone, 'u').kind).toBe('standalone')
    const cmi5: any = {
      location: { search: '?endpoint=https://lrs/x/&fetch=https://lms/f&actor=%7B%22account%22%3A%7B%22name%22%3A%221%22%7D%7D&registration=r&activityId=urn:a' },
    }
    cmi5.parent = cmi5
    expect(HP.detectAdapter(cmi5, 'u').kind).toBe('cmi5')
  })
})

describe('"LMS + study" mode', () => {
  const study = {
    study: { id: 's1', title: 'Estudio', consent_version: 1, consent_title: 'Consentimiento', consent_body: 'Texto', data_uses: ['Análisis'] },
    lrs: {
      endpoint: 'https://plataforma/api/v1/xapi', key: 'k', secret: 's', iri_base: 'https://p/xapi',
      verbs: { attempted: 'v:attempted', answered: 'v:answered', experienced: 'v:experienced', completed: 'v:completed' },
    },
  }
  let root: HTMLElement
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    document.body.innerHTML = '<main id="hp-app"></main>'
    root = document.getElementById('hp-app')!
    localStorage.clear()
    fetchMock = vi.fn().mockImplementation(async (url: string) => ({
      ok: true, status: String(url).endsWith('/consent') ? 201 : 200,
      json: async () => (String(url).endsWith('/consent') ? { accepted: true, participant_token: 'tok-1' } : []),
    }))
    vi.stubGlobal('fetch', fetchMock)
  })

  it('declining sends nothing to the platform and the LMS still works', async () => {
    const api = fakeScorm2004()
    api.values['cmi.learner_id'] = '42'
    await new HP.Player(root, unit, study, new HP.Scorm2004(api)).run()
    expect(root.textContent).toContain('Consentimiento')
    click(root, 'No participar')
    click(root, 'Siguiente')
    click(root, 'Finalizar')
    await flush()
    expect(fetchMock).not.toHaveBeenCalled()
    expect(api.values['cmi.completion_status']).toBe('completed')
  })

  it('accepting needs both confirmations, records consent, then reports xAPI', async () => {
    const api = fakeScorm2004()
    api.values['cmi.learner_id'] = '42'
    await new HP.Player(root, unit, study, new HP.Scorm2004(api)).run()
    const accept = Array.from(root.querySelectorAll('button')).find((b) => b.textContent === 'Acepto participar')!
    expect(accept.hasAttribute('disabled')).toBe(true)
    for (const box of root.querySelectorAll('input[type="checkbox"]')) {
      ;(box as HTMLInputElement).checked = true
      box.dispatchEvent(new Event('change'))
    }
    expect(accept.hasAttribute('disabled')).toBe(false)
    accept.click()
    await flush()
    const [consentUrl, consentInit] = fetchMock.mock.calls[0] as [string, any]
    expect(consentUrl).toBe('https://plataforma/api/v1/xapi/consent')
    const consentBody = JSON.parse(consentInit.body)
    expect(consentBody).toMatchObject({ version: 1, adult_confirmed: true, revoke: false })
    expect(consentBody.actor.account.name).toBe('42')
    expect(consentInit.headers.Authorization).toBe('Basic ' + btoa('k:s'))

    click(root, 'Siguiente')
    ;(root.querySelector('input[value="a"]') as HTMLInputElement).checked = true
    click(root, 'Comprobar')
    await flush()
    const sent = fetchMock.mock.calls
      .filter(([url]) => String(url).endsWith('/statements'))
      .flatMap(([, init]) => JSON.parse(init.body))
    const answered = sent.find((st: any) => st.verb.id === 'v:answered')
    expect(answered.result.success).toBe(true)
    expect(answered.context.extensions['https://p/xapi/extensions/study']).toBe('s1')
    expect(consentBody.actor.account.homePage).toBe('urn:hp:package:k')
    const statementCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/statements'))!
    expect((statementCall[1] as any).headers['X-HP-Participant-Token']).toBe('tok-1')
  })

  it('reports nothing when the LMS gives no learner id', async () => {
    const api = fakeScorm2004()  // no cmi.learner_id
    await new HP.Player(root, unit, study, new HP.Scorm2004(api)).run()
    expect(root.textContent).not.toContain('Consentimiento')
    click(root, 'Siguiente')
    click(root, 'Finalizar')
    await flush()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('keeps a failed consent pending and retries it; nothing is sent meanwhile', async () => {
    fetchMock.mockRejectedValueOnce(new Error('offline'))
    const api = fakeScorm2004()
    api.values['cmi.learner_id'] = '7'
    const player = new HP.Player(root, unit, study, new HP.Scorm2004(api))
    await player.run()
    for (const box of root.querySelectorAll('input[type="checkbox"]')) {
      ;(box as HTMLInputElement).checked = true
      box.dispatchEvent(new Event('change'))
    }
    click(root, 'Acepto participar')
    await flush()
    expect(player.state.consent).toBe('pending')
    expect(fetchMock.mock.calls.filter(([u]) => String(u).endsWith('/statements'))).toHaveLength(0)
    await player.sendConsent()
    await flush()
    expect(player.state.consent).toBe('accepted')
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith('/statements'))).toBe(true)
  })
})

describe('cmi5 session', () => {
  function launch(mode: string, fetchMock: ReturnType<typeof vi.fn>) {
    fetchMock.mockImplementation(async (url: string, init?: any) => {
      const u = String(url)
      if (u === 'https://lms/fetch') return { ok: true, json: async () => ({ 'auth-token': 'T' }) }
      if (u.includes('stateId=LMS.LaunchData')) return { ok: true, json: async () => ({ launchMode: mode, moveOn: 'Completed', contextTemplate: {} }) }
      if (u.includes('stateId=hp-state')) return { ok: init?.method === 'PUT', text: async () => '' }
      return { ok: true, json: async () => ({}) }
    })
    return new HP.Cmi5({ endpoint: 'https://lrs/x/', fetch: 'https://lms/fetch', actor: JSON.stringify({ account: { homePage: 'h', name: '1' } }), registration: 'reg-1', activityId: 'urn:au' })
  }
  const verbs = (fetchMock: ReturnType<typeof vi.fn>) => fetchMock.mock.calls
    .filter(([u, init]) => String(u).endsWith('/statements') && init?.method === 'POST')
    .map(([, init]) => JSON.parse(init.body).verb.id.split('/').pop())

  beforeEach(() => {
    document.body.innerHTML = '<main id="hp-app"></main>'
    sessionStorage.clear()
  })

  it('Browse launches never record completion or success', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const adapter = launch('Browse', fetchMock)
    const root = document.getElementById('hp-app')!
    await new HP.Player(root, unit, { mastery_score: 0.5 }, adapter).run()
    click(root, 'Siguiente')
    click(root, 'Finalizar')
    await flush(); await flush()
    expect(verbs(fetchMock)).toEqual(['initialized', 'terminated'])
  })

  it('a reload reuses the session token (the fetch URL is single-use)', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    await launch('Normal', fetchMock).start()
    await launch('Normal', fetchMock).start()
    expect(fetchMock.mock.calls.filter(([u]) => String(u) === 'https://lms/fetch')).toHaveLength(1)
    expect(verbs(fetchMock)).toEqual(['initialized'])
  })
})
