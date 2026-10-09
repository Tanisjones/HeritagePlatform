import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

// Node's experimental localStorage shadows happy-dom's: use an in-memory one.
const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})

const io = vi.hoisted(() => ({
  deleteAccount: vi.fn(),
  exportMyData: vi.fn(),
  logout: vi.fn(),
  purgeOwner: vi.fn(async () => undefined),
  push: vi.fn(async () => undefined),
  saveBlob: vi.fn(),
  toast: vi.fn(),
}))

vi.mock('@/services/privacy', async (orig) => {
  const real = await orig<typeof import('@/services/privacy')>()
  return {
    ...real,
    privacyService: {
      policy: vi.fn(),
      deleteAccount: (...a: unknown[]) => io.deleteAccount(...a),
      exportMyData: (...a: unknown[]) => io.exportMyData(...a),
    },
  }
})
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { id: 42 }, logout: io.logout }) }))
vi.mock('@/stores/outbox', () => ({ useOutboxStore: () => ({ purgeOwner: io.purgeOwner }) }))
vi.mock('@/composables/useDialogs', () => ({ useToast: () => ({ success: io.toast, error: vi.fn(), info: vi.fn() }) }))
vi.mock('@/utils/download', async (orig) => ({
  ...(await orig<typeof import('@/utils/download')>()),
  saveBlob: (...a: unknown[]) => io.saveBlob(...a),
}))
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: io.push }),
  RouterLink: { template: '<a><slot /></a>' },
}))

import DataRightsPanel from '@/components/privacy/DataRightsPanel.vue'
import DeleteAccountDialog from '@/components/privacy/DeleteAccountDialog.vue'
import {
  classifyDeleteError,
  defaultExportFilename,
  filenameFromContentDisposition,
  wipeLocalUserData,
} from '@/services/privacy'

const apiError = (status: number, data: unknown) => ({ response: { status, data } })

beforeEach(() => {
  Object.values(io).forEach((f) => (f as ReturnType<typeof vi.fn>).mockClear?.())
  io.deleteAccount.mockReset()
  io.exportMyData.mockReset()
  document.body.innerHTML = ''
  localStorage.clear()
})

async function openDialog() {
  const w = mount(DataRightsPanel, { attachTo: document.body })
  await w.get('[data-testid="open-delete-account"]').trigger('click')
  await flushPromises()
  const dialog = document.querySelector('[data-testid="delete-account-dialog"]') as HTMLElement
  return { w, dialog }
}

const q = <T extends Element = HTMLElement>(sel: string) => document.querySelector(sel) as T | null

async function fill(password: string, word: string) {
  const pw = q<HTMLInputElement>('#delete-account-password')!
  const cf = q<HTMLInputElement>('#delete-account-confirm')!
  pw.value = password
  pw.dispatchEvent(new Event('input'))
  cf.value = word
  cf.dispatchEvent(new Event('input'))
  await flushPromises()
}

async function submit() {
  q<HTMLFormElement>('[data-testid="delete-account-dialog"] form')!.dispatchEvent(new Event('submit'))
  await flushPromises()
}

describe('helpers', () => {
  it('reads the filename from Content-Disposition (and never a path)', () => {
    expect(filenameFromContentDisposition('attachment; filename="mis-datos-2026-10-09.json"', 'x.json')).toBe('mis-datos-2026-10-09.json')
    expect(filenameFromContentDisposition("attachment; filename*=UTF-8''mis%20datos.json", 'x.json')).toBe('mis datos.json')
    expect(filenameFromContentDisposition('attachment; filename="../../etc/passwd"', 'x.json')).toBe('passwd')
    expect(filenameFromContentDisposition(undefined, 'x.json')).toBe('x.json')
    // F4 review #7 — the ZIP export: Windows separators, control chars,
    // hidden-file dots and an empty name all fall back safely.
    expect(filenameFromContentDisposition('attachment; filename="mis-datos-2026-10-09.zip"', 'x.zip')).toBe('mis-datos-2026-10-09.zip')
    expect(filenameFromContentDisposition('attachment; filename="..\\..\\win.zip"', 'x.zip')).toBe('win.zip')
    expect(filenameFromContentDisposition("attachment; filename*=UTF-8''a%0Ab%07.zip", 'x.zip')).toBe('ab.zip')
    expect(filenameFromContentDisposition('attachment; filename=".."', 'x.zip')).toBe('x.zip')
    expect(filenameFromContentDisposition('attachment; filename=".bashrc"', 'x.zip')).toBe('bashrc')
  })

  it('names the fallback export after the local date, as a ZIP', () => {
    expect(defaultExportFilename(new Date(2026, 0, 2, 23, 30))).toBe('mis-datos-2026-01-02.zip')
  })

  it('classifies the delete errors of the contract', () => {
    expect(classifyDeleteError(apiError(400, { password: ['Contraseña incorrecta.'] }))).toEqual({ kind: 'password', message: 'Contraseña incorrecta.' })
    expect(classifyDeleteError(apiError(400, { confirm: ['Escribe ELIMINAR.'] }))).toEqual({ kind: 'confirm', message: 'Escribe ELIMINAR.' })
    expect(classifyDeleteError(apiError(400, { detail: 'Eres la única persona responsable de: X.', code: 'sole_study_lead' }))).toEqual({
      kind: 'blocked',
      message: 'Eres la única persona responsable de: X.',
      code: 'sole_study_lead',
    })
    expect(classifyDeleteError(apiError(400, { detail: 'Grupos: 3º B.', code: 'owns_groups' }))).toMatchObject({ kind: 'blocked', code: 'owns_groups' })
    expect(classifyDeleteError(apiError(429, {}))).toEqual({ kind: 'throttled' })
    expect(classifyDeleteError({}).kind).toBe('generic')
  })

  it('wipes the user-scoped local keys only', () => {
    localStorage.setItem('hp_xapi_queue', '{}')
    localStorage.setItem('hp_city', 'riobamba')
    wipeLocalUserData()
    expect(localStorage.getItem('hp_xapi_queue')).toBeNull()
    expect(localStorage.getItem('hp_city')).toBe('riobamba')
  })
})

describe('delete-account dialog', () => {
  it('is a labelled modal that explains the effects and takes focus', async () => {
    const { dialog } = await openDialog()
    expect(dialog.getAttribute('role')).toBe('dialog')
    expect(dialog.getAttribute('aria-modal')).toBe('true')
    expect(q(`#${dialog.getAttribute('aria-labelledby')}`)!.textContent).toMatch(/Eliminar tu cuenta/)
    expect(dialog.textContent).toMatch(/ya no muestran tu nombre/)
    expect(dialog.textContent).toMatch(/datos de investigación/)
    expect(document.activeElement).toBe(q('#delete-account-password'))
  })

  it('keeps Tab inside and closes on Escape, returning focus to the opener', async () => {
    const { w } = await openDialog()
    const cancel = q<HTMLButtonElement>('[data-testid="delete-cancel"]')!
    const submitBtn = q<HTMLButtonElement>('[data-testid="delete-submit"]')!
    // DOM order: password, confirm, cancel, submit (last) → Tab wraps to the first.
    submitBtn.focus()
    submitBtn.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true }))
    expect(document.activeElement).toBe(q('#delete-account-password'))
    expect(cancel).toBeTruthy()
    q('#delete-account-password')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()
    expect(q('[data-testid="delete-account-dialog"]')).toBeNull()
    expect(document.activeElement).toBe(w.get('[data-testid="open-delete-account"]').element)
  })

  it('validates password and the confirmation word before calling the API', async () => {
    await openDialog()
    await submit()
    expect(io.deleteAccount).not.toHaveBeenCalled()
    expect(q('[data-testid="delete-password-error"]')!.textContent).toMatch(/contraseña/)
    expect(q('#delete-account-password')!.getAttribute('aria-invalid')).toBe('true')

    await fill('secreta', 'eliminar ya')
    await submit()
    expect(io.deleteAccount).not.toHaveBeenCalled()
    expect(q('[data-testid="delete-confirm-error"]')!.textContent).toMatch(/ELIMINAR/)
    expect(q('#delete-account-confirm')!.getAttribute('aria-describedby')).toContain('delete-account-confirm-error')
  })

  it('on 204: purges local data, logs out and goes to / with a confirmation', async () => {
    io.deleteAccount.mockResolvedValueOnce({ status: 204 })
    localStorage.setItem('hp_xapi_queue', '{"owner":"42"}')
    await openDialog()
    await fill('secreta', 'ELIMINAR')
    await submit()
    expect(io.deleteAccount).toHaveBeenCalledWith({ password: 'secreta', confirm: 'ELIMINAR' })
    expect(io.purgeOwner).toHaveBeenCalledWith(42)
    expect(localStorage.getItem('hp_xapi_queue')).toBeNull()
    expect(io.logout).toHaveBeenCalledTimes(1)
    expect(io.toast).toHaveBeenCalledWith(expect.stringMatching(/se ha eliminado/), 12000)
    expect(io.push).toHaveBeenCalledWith({ path: '/', query: { cuenta: 'eliminada' } })
    expect(q('[data-testid="delete-account-dialog"]')).toBeNull()
  })

  it('accepts the confirmation word typed in lower case (the field only looks upper-case) and sends it upper-cased', async () => {
    io.deleteAccount.mockResolvedValueOnce({ status: 204 })
    await openDialog()
    await fill('secreta', '  eliminar ')
    await submit()
    expect(io.deleteAccount).toHaveBeenCalledWith({ password: 'secreta', confirm: 'ELIMINAR' })
  })

  it('shows a wrong password next to the field and keeps the session', async () => {
    // The UI's own (translated) message, not the server's raw text.
    io.deleteAccount.mockRejectedValueOnce(apiError(400, { password: ['raw server text'] }))
    await openDialog()
    await fill('mala', 'ELIMINAR')
    await submit()
    expect(q('[data-testid="delete-password-error"]')!.textContent).toMatch(/no es correcta/)
    expect(document.activeElement).toBe(q('#delete-account-password'))
    expect(io.logout).not.toHaveBeenCalled()
  })

  it('shows the server message when the user is a study\'s sole lead, and does not log out', async () => {
    io.deleteAccount.mockRejectedValueOnce(
      apiError(400, { detail: 'Eres la única persona responsable de: Paseo vs aula. Añade otra persona responsable antes de eliminar tu cuenta.', code: 'sole_study_lead' }),
    )
    await openDialog()
    await fill('secreta', 'ELIMINAR')
    await submit()
    const alert = q('[data-testid="delete-form-error"]')!
    expect(alert.getAttribute('role')).toBe('alert')
    expect(alert.textContent).toMatch(/No podemos eliminar tu cuenta: eres la única persona responsable/)
    expect(q('[data-testid="delete-form-detail"]')!.textContent).toMatch(/única persona responsable de: Paseo vs aula/)
    expect(io.logout).not.toHaveBeenCalled()
    expect(io.push).not.toHaveBeenCalled()
  })

  it('explains learning groups that still have participants (owns_groups), with the server detail', async () => {
    io.deleteAccount.mockRejectedValueOnce(apiError(400, { detail: 'Grupos con participantes: 3º B.', code: 'owns_groups' }))
    await openDialog()
    await fill('secreta', 'ELIMINAR')
    await submit()
    expect(q('[data-testid="delete-form-error"]')!.textContent).toMatch(/grupos de aprendizaje con participantes/)
    expect(q('[data-testid="delete-form-detail"]')!.textContent).toBe('Grupos con participantes: 3º B.')
    expect(io.logout).not.toHaveBeenCalled()
  })

  it('explains throttling (429)', async () => {
    io.deleteAccount.mockRejectedValueOnce(apiError(429, { detail: 'Request was throttled.' }))
    await openDialog()
    await fill('secreta', 'ELIMINAR')
    await submit()
    expect(q('[data-testid="delete-form-error"]')!.textContent).toMatch(/Demasiados intentos/)
  })
})

describe('download my data', () => {
  it('saves the JSON blob under the server-provided filename', async () => {
    const blob = new Blob(['{"account":{}}'], { type: 'application/json' })
    io.exportMyData.mockResolvedValueOnce({ data: blob, headers: { 'content-disposition': 'attachment; filename="mis-datos-2026-10-09.json"' } })
    const w = mount(DataRightsPanel)
    await w.get('[data-testid="export-my-data"]').trigger('click')
    await flushPromises()
    expect(io.saveBlob).toHaveBeenCalledWith(blob, 'mis-datos-2026-10-09.json')
    expect(w.get('[role="status"]').text()).toMatch(/mis-datos-2026-10-09.json/)
  })

  it('reports a failed export', async () => {
    io.exportMyData.mockRejectedValueOnce(apiError(500, {}))
    const w = mount(DataRightsPanel)
    await w.get('[data-testid="export-my-data"]').trigger('click')
    await flushPromises()
    expect(io.saveBlob).not.toHaveBeenCalled()
    expect(w.get('[role="alert"]').text()).toMatch(/No se pudieron descargar/)
  })
})

describe('DeleteAccountDialog alone', () => {
  it('emits close from Cancelar', async () => {
    const w = mount(DeleteAccountDialog, { attachTo: document.body })
    await flushPromises()
    q<HTMLButtonElement>('[data-testid="delete-cancel"]')!.click()
    expect(w.emitted('close')).toHaveLength(1)
    w.unmount()
  })
})
