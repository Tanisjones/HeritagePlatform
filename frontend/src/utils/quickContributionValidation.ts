import type { QuickContributionFields } from '@/types/contribution';

/**
 * Step validation for the mobile contribution flow (Fase 1). Pure: the flow
 * component feeds it the draft and renders the returned i18n keys, so the
 * rules are unit-tested without mounting anything.
 *
 *   capture → at least one file, OR the contributor chose "Solo texto";
 *             every image has its alternative text
 *   where   → a valid point; a parish when the city has parishes
 *   what    → title, description, type and category (the API's required set)
 *   review  → all of the above
 */

export const QUICK_STEPS = ['capture', 'where', 'what', 'review'] as const;
export type QuickStep = (typeof QUICK_STEPS)[number];

export interface QuickDraftState {
  mediaCount: number;
  textOnly: boolean;
  /** A recording still in progress can't be submitted. */
  recording?: boolean;
  /** Images still being downscaled. */
  processing?: boolean;
  /** Images without (valid) alternative text — each needs one (WCAG 1.1.1). */
  imagesWithoutAlt?: number;
  fields: Pick<QuickContributionFields, 'title' | 'description' | 'heritage_type' | 'heritage_category' | 'parish' | 'location'>;
  /** False for cities without parishes (admin-created): the select is hidden, not required. */
  parishesAvailable: boolean;
}

const P = 'contribution.quick.errors';

function validPoint(location: QuickDraftState['fields']['location'] | null | undefined): boolean {
  const c = location?.coordinates;
  if (!Array.isArray(c) || c.length < 2) return false;
  const [lng, lat] = c;
  return Number.isFinite(lng) && Number.isFinite(lat) && Math.abs(lat) <= 90 && Math.abs(lng) <= 180;
}

export function validateStep(step: QuickStep, state: QuickDraftState): string[] {
  const errors: string[] = [];
  switch (step) {
    case 'capture':
      if (state.recording) errors.push(`${P}.stillRecording`);
      else if (state.processing) errors.push(`${P}.stillProcessing`);
      else if (state.mediaCount === 0 && !state.textOnly) errors.push(`${P}.needCapture`);
      if (state.imagesWithoutAlt) errors.push('a11y.altText.missing');
      break;
    case 'where':
      if (!validPoint(state.fields.location)) errors.push(`${P}.needLocation`);
      if (state.parishesAvailable && !state.fields.parish) errors.push(`${P}.needParish`);
      break;
    case 'what':
      if (!state.fields.title?.trim()) errors.push(`${P}.needTitle`);
      if (!state.fields.description?.trim()) errors.push(`${P}.needDescription`);
      if (!state.fields.heritage_type) errors.push(`${P}.needType`);
      if (!state.fields.heritage_category) errors.push(`${P}.needCategory`);
      break;
    case 'review':
      for (const s of QUICK_STEPS) {
        if (s !== 'review') errors.push(...validateStep(s, state));
      }
      break;
  }
  return errors;
}

export function isStepValid(step: QuickStep, state: QuickDraftState): boolean {
  return validateStep(step, state).length === 0;
}

/** The first step with a problem (where "Enviar" should send the user back to), or null. */
export function firstInvalidStep(state: QuickDraftState): QuickStep | null {
  for (const s of QUICK_STEPS) {
    if (s !== 'review' && !isStepValid(s, state)) return s;
  }
  return null;
}
