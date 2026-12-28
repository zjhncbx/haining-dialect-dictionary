/** 字段名照抄 db/schema.sql（接口契约 §1.6）；聚合/展示值见注释。 */
export interface ApiErrorBody {
  error: { code: string; message: string; fields?: Record<string, string> }
}

export interface Dictionary {
  id: number
  slug: string
  name_t: string
  name_s: string
  intro_t: string
  intro_s: string
  license_code: string
  allow_submission: boolean
  point_count: number
}

export interface RegionNode {
  id: number
  region_name_t: string
  region_name_s: string
  region_kind: '片区' | '县市' | '方言点'
  depth: number
  can_hold_pron: boolean
  longitude: number | null
  latitude: number | null
  children: RegionNode[]
}

export interface PhonologyItem {
  code: string
  name_t: string
  name_s: string
  ipa: string | null
  tone_value: string | null
  roman: string
  sort_order: number
  is_overridden: boolean
}

export interface CharacterSummary {
  character_id: number
  char_key: string
  char_key_s: string
  variant_characters?: string[]
  meanings?: Array<{ t: string; s: string }>
  matched_meanings?: Array<{ t: string; s: string }>
  replace_character_t?: string | null
  replace_character_s?: string | null
  prons?: string[]
  character_type: '单字' | '多字'
  homoform_order: number
  homoform_count: number
  char_origin_type: '本字' | '借用字'
  borrow_method: string | null
  section_name: string | null
  pron_count: number
  first_pron: string | null
  first_meaning_t: string | null
  first_meaning_s: string | null
  matched_by: 'exact' | 'prefix'
}

export interface Paged<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

export interface Citation {
  code: string
  title: string
  page_from: number | null
  page_to: number | null
  quote_type: '直引' | '参见' | '争鸣'
  license_level: 'L1' | 'L2' | 'L3'
  excerpt?: string | null
  source_url?: string | null
}

export interface Source {
  label: string
  gap: string | null
  citations: Citation[]
  corpus: Array<{
    recorded_at: string | null
    audio_url: string
    region_name_s: string | null
    time_start_ms: number | null
    time_end_ms: number | null
    is_primary: boolean
  }>
}

export interface PronAudio {
  id: number
  duration_ms: number
  mime_type: string
  recorded_at: string | null
  is_primary: boolean
  sort_order: number
}

export interface Reading {
  id: number
  pron_serial: number
  roman_complete: string
  roman_no_tone: string
  ipa: string | null
  region: { id: number; region_name_t: string; region_name_s: string }
  note_t: string
  note_s: string
  note_t_status: string
  note_s_status: string
  source_type: '文献' | '田野' | '本站首发' | '待考'
  source_note: string | null
  source: Source
  audios: PronAudio[]
}

export interface Sentence {
  id: number
  sentence_serial: number
  sentence_type: '现代' | '文言'
  sentence_main_t: string
  sentence_main_s: string
  sentence_main_t_status: string
  sentence_main_s_status: string
  explanation_t: string
  explanation_s: string
}

export interface Meaning {
  id: number
  meaning_serial: number
  meaning_class: string | null
  meaning_main_t: string
  meaning_main_s: string
  meaning_main_t_status: string
  meaning_main_s_status: string
  source_type: string
  source_note: string | null
  citations?: Citation[]
  sentences: Sentence[]
  variant_characters?: Array<{ variant_character_t: string; variant_character_s: string; note: string | null }>
}

export interface Variant {
  id: number
  variant_reading_serial: number
  variant_reading_type: '无' | '文读' | '白读' | '旁读' | '惯读'
  note_t: string
  note_s: string
  note_t_status: string
  note_s_status: string
  readings: Reading[]
  meanings: Meaning[]
}

export interface CharacterDetail {
  id: number
  dictionary_id: number
  character_type: '单字' | '多字'
  section_name: string | null
  section_order: number | null
  homoform_order: number
  homoform_count: number
  char_key: string
  char_key_s: string
  char_origin_type: '本字' | '借用字'
  borrow_method: string | null
  borrow_note: string | null
  replace_character_t: string | null
  replace_character_s: string | null
  status: string
  doubt_note: string | null
  mc: {
    mc_status: string
    rhyme_book_t: string | null
    rhyme_book_s: string | null
    mc_text: string
    from_char_t: string | null
    searched_scope: string | null
  } | null
  base_character: {
    id: number
    char_t: string
    char_s: string
    unicode_codepoint: string | null
    list_section: string | null
    list_order: number | null
    putonghua_pron: string | null
    putonghua_meaning: string | null
    variant_t: string[]
    variant_s: string[]
    ancient_t: string[]
    ancient_s: string[]
  } | null
  categories: Array<{ id: number; name_t: string; name_s: string }>
  citations?: Citation[]
  variants: Variant[]
  readings?: Reading[]
  meanings?: Meaning[]
  created_at: string | null
  updated_at: string | null
}
