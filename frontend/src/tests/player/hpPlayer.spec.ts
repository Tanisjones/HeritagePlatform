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

  it('scores only graded answers and counts pending ones', () => {
    const score = HP.scoreOf(unit, { q1: { correct: true, response: 'a' }, q2: { correct: null, response: 't' } })
    expect(score).toMatchObject({ raw: 2, max: 3, answered: 1, pending: 1 })
  })

  it('round-trips compact suspend data under the SCORM 1.2 limit', () => {
    const state = { index: 1, answers: { q1: { response: 'a', correct: true }, q2: { response: 'x'.repeat(5000), correct: null } }, consent: 'accepted', registration: 'r', done: false }
    const packed = HP.packState(state)
    expect(packed.length).toBeLessThan(4096)
    expect(HP.unpackState(packed)).toMatchObject({ index: 1, consent: 'accepted', answers: { q1: { correct: true } } })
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
    expect(api.values['cmi.score.max']).toBe('3')
    expect(api.values['cmi.success_status']).toBe('passed') // 2/3 ≥ 0.5
    expect(root.textContent).toContain('Puntuación: 2 de 3')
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
    api.values['cmi.suspend_data'] = HP.packState({ index: 1, answers: {}, consent: null, registration: 'r', done: false })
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
    fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({}) })
    vi.stubGlobal('fetch', fetchMock)
  })

  it('declining sends nothing to the platform and the LMS still works', async () => {
    const api = fakeScorm2004()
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
  })
})
