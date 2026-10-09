/**
 * "Sugerir con IA" proposals (Fase 1).
 *
 * The AI assist endpoints used to overwrite whatever the contributor had typed.
 * The mobile flow instead turns a response into a list of per-field proposals
 * (current vs suggested) that the user accepts or discards one by one — nothing
 * changes until they say so. Pure functions; the UI lives in AiProposalCard.
 */

export type ProposalField = 'title' | 'description' | 'historical_period' | 'external_registry_url' | 'tags';

export interface FieldProposal {
  field: ProposalField;
  /** Current value as shown to the user ('' when empty). */
  current: string;
  /** Suggested value ('' never — empty suggestions are dropped). */
  suggested: string;
  /** For `tags`: the suggested tags not already present. */
  addTags?: string[];
}

export interface ProposalTarget {
  title?: string;
  description?: string;
  historical_period?: string;
  external_registry_url?: string;
  tags?: string[];
}

export interface AiSuggestion {
  title?: string | null;
  description?: string | null;
  historical_period?: string | null;
  external_registry_url?: string | null;
  keywords?: string[] | null;
}

const norm = (v: unknown) => (typeof v === 'string' ? v.trim() : '');

export const MAX_TAGS = 10;

/**
 * Build the proposals for an AI response: one per field whose suggestion is
 * non-empty and different from what's there. `allowedPeriods` guards the
 * historical-period vocabulary (an unknown value is dropped, not proposed).
 */
export function buildProposals(
  current: ProposalTarget,
  suggestion: AiSuggestion,
  allowedPeriods: readonly string[] = [],
): FieldProposal[] {
  const out: FieldProposal[] = [];
  const textField = (field: 'title' | 'description' | 'external_registry_url') => {
    const suggested = norm(suggestion[field]);
    const now = norm(current[field]);
    if (suggested && suggested !== now) out.push({ field, current: now, suggested });
  };
  textField('title');
  textField('description');

  const period = norm(suggestion.historical_period);
  if (period && allowedPeriods.includes(period) && period !== norm(current.historical_period)) {
    out.push({ field: 'historical_period', current: norm(current.historical_period), suggested: period });
  }

  textField('external_registry_url');

  const have = new Set((current.tags ?? []).map((t) => t.toLowerCase()));
  const addTags: string[] = [];
  for (const raw of suggestion.keywords ?? []) {
    const tag = norm(raw).replace(/,/g, ' ').replace(/\s+/g, ' ').slice(0, 50);
    if (tag && !have.has(tag.toLowerCase())) {
      have.add(tag.toLowerCase());
      addTags.push(tag);
    }
  }
  const room = Math.max(0, MAX_TAGS - (current.tags?.length ?? 0));
  if (addTags.length && room) {
    const accepted = addTags.slice(0, room);
    out.push({
      field: 'tags',
      current: (current.tags ?? []).join(', '),
      suggested: accepted.join(', '),
      addTags: accepted,
    });
  }
  return out;
}

/** Apply ONE accepted proposal onto the target (mutates and returns it). */
export function acceptProposal<T extends ProposalTarget>(target: T, proposal: FieldProposal): T {
  if (proposal.field === 'tags') {
    const tags = [...(target.tags ?? [])];
    for (const tag of proposal.addTags ?? []) {
      if (tags.length >= MAX_TAGS) break;
      if (!tags.some((t) => t.toLowerCase() === tag.toLowerCase())) tags.push(tag);
    }
    target.tags = tags;
  } else {
    (target as ProposalTarget)[proposal.field] = proposal.suggested;
  }
  return target;
}

/** Remove a proposal from the pending list (accepted or discarded). */
export function withoutProposal(list: FieldProposal[], field: ProposalField): FieldProposal[] {
  return list.filter((p) => p.field !== field);
}

/**
 * The proposal as the user edited it before accepting ("Editar"): free text
 * replaces the suggestion; for `tags` the edited comma list becomes the tags
 * to add (empty entries dropped).
 */
export function withEditedValue(proposal: FieldProposal, value: string): FieldProposal {
  if (proposal.field === 'tags') {
    const addTags = value
      .split(',')
      .map((tag) => tag.trim().replace(/\s+/g, ' ').slice(0, 50))
      .filter(Boolean);
    return { ...proposal, suggested: addTags.join(', '), addTags };
  }
  return { ...proposal, suggested: value.trim() };
}
