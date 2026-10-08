/**
 * Content licences — mirrors backend apps/heritage/licensing.py (SPDX ids where
 * SPDX has one). '' means "not specified": not reusable as an open resource.
 */
export const LICENSE_OPTIONS = [
  { value: 'CC-BY-4.0', label: 'CC BY 4.0', url: 'https://creativecommons.org/licenses/by/4.0/' },
  { value: 'CC-BY-SA-4.0', label: 'CC BY-SA 4.0', url: 'https://creativecommons.org/licenses/by-sa/4.0/' },
  { value: 'CC-BY-NC-4.0', label: 'CC BY-NC 4.0', url: 'https://creativecommons.org/licenses/by-nc/4.0/' },
  { value: 'CC-BY-NC-SA-4.0', label: 'CC BY-NC-SA 4.0', url: 'https://creativecommons.org/licenses/by-nc-sa/4.0/' },
  { value: 'CC-BY-ND-4.0', label: 'CC BY-ND 4.0', url: 'https://creativecommons.org/licenses/by-nd/4.0/' },
  { value: 'CC-BY-NC-ND-4.0', label: 'CC BY-NC-ND 4.0', url: 'https://creativecommons.org/licenses/by-nc-nd/4.0/' },
  { value: 'CC0-1.0', label: 'CC0 1.0', url: 'https://creativecommons.org/publicdomain/zero/1.0/' },
  { value: 'public-domain', labelKey: 'licenses.publicDomain', url: 'https://creativecommons.org/publicdomain/mark/1.0/' },
  { value: 'all-rights-reserved', labelKey: 'licenses.allRightsReserved', url: '' },
] as const

export type LicenseValue = (typeof LICENSE_OPTIONS)[number]['value'] | ''

export function findLicense(value?: string | null) {
  return LICENSE_OPTIONS.find((option) => option.value === value)
}

/** True when the licence allows reuse without asking (an open resource). */
export function isOpenLicense(value?: string | null): boolean {
  return !!findLicense(value)?.url
}
