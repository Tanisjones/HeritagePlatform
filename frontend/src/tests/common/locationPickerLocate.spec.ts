import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

// A fixed GPS fix for the "Mi ubicación" control ([lng, lat], GeoJSON order).
vi.mock('@/composables/useGeolocation', () => ({
  useGeolocation: () => ({ getCurrent: vi.fn(async () => [-78.65, -1.67]) }),
}))

import LocationPickerMap from '@/components/map/LocationPickerMap.vue'

async function clickLocate(wrapper: ReturnType<typeof mount>) {
  const btn = wrapper.element.querySelector('a.hp-map-btn[title]') as HTMLAnchorElement | null
  expect(btn).not.toBeNull()
  btn!.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
  await flushPromises()
}

describe('LocationPickerMap — "Mi ubicación"', () => {
  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('in the picker, locating moves the pin and emits update:latlng', async () => {
    const wrapper = mount(LocationPickerMap, {
      props: { latlng: [-1.6, -78.6] as [number, number] },
      attachTo: document.body,
    })
    await clickLocate(wrapper)
    expect(wrapper.emitted('update:latlng')?.[0]).toEqual([[-1.67, -78.65]])
    wrapper.unmount()
  })

  it('read-only: locating only pans, never emits', async () => {
    const wrapper = mount(LocationPickerMap, {
      props: { latlng: [-1.6, -78.6] as [number, number], readonly: true },
      attachTo: document.body,
    })
    await clickLocate(wrapper)
    expect(wrapper.emitted('update:latlng')).toBeUndefined()
    wrapper.unmount()
  })
})
