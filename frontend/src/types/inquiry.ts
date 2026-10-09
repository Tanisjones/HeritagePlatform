/**
 * V3 Fase 3 — "Investigar" (inquiry): research questions, declarative
 * visualizations and data stories. Mirrors backend/apps/inquiry
 * (engine.py for the spec + result kinds, serializers.py for the records).
 */
import type { FeatureCollection, Geometry } from 'geojson'

export type ChartKind =
  | 'bar'
  | 'stacked_bar'
  | 'pie'
  | 'treemap'
  | 'line'
  | 'timeline'
  | 'table'
  | 'map_points'
  | 'heatmap'
  | 'choropleth'
  | 'network'
  | 'terms'

export type Measure = 'count' | 'share' | 'per_1000' | 'participants' | 'mean'

export type InquirySourceKey =
  | 'heritage_items'
  | 'routes'
  | 'relations'
  | 'field_evidence'
  | 'instrument_responses'

/** Filter values: slug lists, or a year for year_from / year_to. */
export type SpecFilterValue = string[] | number

/** The declarative spec (engine.validate_spec). All but `source` optional. */
export interface InquirySpec {
  source: InquirySourceKey | string
  cities?: string[]
  filters?: Record<string, SpecFilterValue>
  group_by?: string[]
  measure?: Measure | string
  chart?: ChartKind | string
  options?: { limit?: number; value_item?: string }
  /** Study sources only (UUIDs). */
  study?: string
  instrument?: string
}

export interface CatalogueDim {
  key: string
  label: string
}

export interface CatalogueSource {
  label: string
  dims: CatalogueDim[]
  measures: string[]
  charts: string[]
  filters: string[]
  study: boolean
}

export interface FilterOption {
  value: string
  label: string
}

export interface InquiryCatalogue {
  charts: string[]
  sources: Record<string, CatalogueSource>
  values: Partial<Record<'heritage_type' | 'heritage_category' | 'parish' | 'historical_period' | 'tag', FilterOption[]>> &
    Record<string, FilterOption[] | undefined>
}

// --- data results ----------------------------------------------------------

export interface RowsData {
  kind: 'rows'
  dims: CatalogueDim[]
  measure: string
  /** [label1, (label2), value] — or [value] for an undimensioned table. */
  rows: Array<Array<string | number | null>>
  truncated: boolean
  notes?: string[]
}

export interface VizPoint {
  id: string
  title: string
  lat: number
  lng: number
  category?: string | null
  /** City slug of the item (compare-city data); else the visualization's city. */
  city?: string | null
}

export interface PointsData {
  kind: 'points'
  points: VizPoint[]
  truncated?: boolean
  notes?: string[]
}

export interface RegionProperties {
  name: string
  /** null when `hidden`: a suppressed (small) study cell — never a 0. */
  value: number | null
  population: number | null
  /** Suppressed for privacy (study data, n < min cell). */
  hidden?: boolean
}

export interface RegionsData {
  kind: 'regions'
  measure: string
  regions: FeatureCollection<Geometry, RegionProperties>
  rows: Array<Array<string | number | null>>
  notes?: string[]
  truncated?: boolean
}

export interface NetworkNode {
  id: string
  title: string
  category: string | null
  degree: number
  /** City slug of the item (compare-city data); else the visualization's city. */
  city?: string | null
}

export interface NetworkEdge {
  source: string
  target: string
  type: string
}

export interface NetworkData {
  kind: 'network'
  nodes: NetworkNode[]
  edges: NetworkEdge[]
  truncated?: boolean
  notes?: string[]
}

export type VizData = RowsData | PointsData | RegionsData | NetworkData

export interface PreviewResponse {
  spec: InquirySpec
  data: VizData
}

// --- records ---------------------------------------------------------------

export type InquiryVisibility = 'private' | 'group' | 'public'
export type QuestionStatus = 'open' | 'answered' | 'archived'

/** Public author line: the name only (the user id is not exposed — use `is_mine`). */
export interface InquiryAuthor {
  name: string
}

export interface ResearchQuestion {
  id: string
  /** City slug. */
  city: string
  compare_cities: string[]
  title: string
  description: string
  group: string | null
  status: QuestionStatus
  visibility: InquiryVisibility
  author: InquiryAuthor
  is_mine: boolean
  visualization_count: number
  story_count: number
  created_at?: string
  updated_at?: string
}

export interface ResearchQuestionWrite {
  title: string
  description?: string
  compare_cities?: string[]
  group?: string | null
  status?: QuestionStatus
  visibility?: InquiryVisibility
}

export interface Visualization {
  id: string
  city: string
  question: string | null
  title: string
  description: string
  spec: InquirySpec
  visibility: InquiryVisibility
  is_study_data: boolean
  publication_approved: boolean
  /** The viewer leads the study and may approve publication. */
  can_approve: boolean
  ai_assisted: boolean
  author: InquiryAuthor
  is_mine: boolean
  created_at?: string
  updated_at?: string
}

export interface VisualizationWrite {
  title: string
  description?: string
  spec: InquirySpec
  visibility?: InquiryVisibility
  question?: string | null
  /** The research assistant's signed token: the server sets ai_assisted from it. */
  ai_token?: string
}

export interface VisualizationDataResponse {
  visualization: Visualization
  data: VizData
}

export interface TextBlock {
  type: 'text'
  html: string
}

export interface VizBlock {
  type: 'viz'
  visualization: string
  caption: string
}

export type StoryBlock = TextBlock | VizBlock

export type StoryStatus = 'draft' | 'published'

export interface DataStory {
  id: string
  city: string
  question: string | null
  title: string
  summary: string
  blocks: StoryBlock[]
  status: StoryStatus
  license: string
  published_at: string | null
  lesson: string | null
  author: InquiryAuthor
  is_mine: boolean
  /** The story's visualizations the viewer may see, keyed by id. */
  visualizations: Record<string, Visualization>
  created_at?: string
  updated_at?: string
}

export interface DataStoryWrite {
  title: string
  summary?: string
  blocks: StoryBlock[]
  license?: string
  question?: string | null
}

export interface Paginated<T> {
  count: number
  next?: string | null
  previous?: string | null
  results: T[]
}

// --- AI ----------------------------------------------------------------------

export interface ResearchAssistResponse {
  title: string
  spec: InquirySpec | null
  rationale: string
  data: VizData | null
  /** Present with a proposal: pass it when saving to record AI provenance. */
  ai_token?: string
}

export interface InterpretResponse {
  reading: string
  caveats: string[]
}
