<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { api, ApiError } from '../api'
import { ui, zh } from '../store'
import type { CharacterDetail, Citation, RegionNode, Variant } from '../types'

const props = defineProps<{ id: string }>()
const entry = ref<CharacterDetail | null>(null)
const regions = ref<RegionNode[]>([])
const error = ref('')
const activeIdx = ref(0)
const isBorrow = computed(() => entry.value?.char_origin_type === '借用字')
const isMulti = computed(() => entry.value?.character_type === '多字')
// 字数按 Unicode 码点计（扩展 B 字为代理对，不能用 .length）
const charLen = computed(() => [...(entry.value?.char_key || '')].length)
const showSimp = computed(() => {
  const e = entry.value
  return !!(e?.char_key_s && e.char_key_s !== e.char_key)
})
// 单字维持版式稿的 210px 字头栏；多字按字数放宽，长词改通栏横排
const heroClass = computed(() => {
  if (!isMulti.value) return ''
  return charLen.value >= 4 ? 'hero-long' : 'hero-multi'
})

// 字头区条目信息：无内容的字段整行不渲染（v1.75）。
// 字形变体按「繁体（简体）」展示，简体与繁体相同时只显示繁体。
type MetaRow = { label: string; kind: 'text' | 'chips'; value?: string; cls?: string; chips?: Array<{ t: string; s: string }> }
const metaRows = computed<MetaRow[]>(() => {
  const e = entry.value
  if (!e) return []
  const rows: MetaRow[] = []
  const b = e.base_character
  const pairs = (ts: string[] | undefined, ss: string[] | undefined): Array<{ t: string; s: string }> =>
    (ts || []).map((t, i) => ({ t, s: ss?.[i] || t }))
  if (isBorrow.value) {
    if (e.borrow_method) rows.push({ label: '借用方式', kind: 'text', value: e.borrow_method })
    if (e.borrow_note) rows.push({ label: '借用说明', kind: 'text', value: e.borrow_note })
  }
  // 字形类在前：异体字、古字、其他写法、替代字
  if (!isBorrow.value && !isMulti.value) {
    const variants = pairs(b?.variant_t, b?.variant_s)
    const ancients = pairs(b?.ancient_t, b?.ancient_s)
    if (variants.length) rows.push({ label: '异体字', kind: 'chips', chips: variants })
    if (ancients.length) rows.push({ label: '古字', kind: 'chips', chips: ancients })
  }
  // 各义项的其他写法完全一致时，视为条目级写法，只在字头区显示一行
  const ms = e.variants.length ? (e.variants[activeIdx.value]?.meanings || []) : (e.meanings || [])
  if (ms.length) {
    const first = ms[0].variant_characters || []
    const sig = first.map((x) => x.variant_character_t).join('、')
    if (sig && ms.every((m) => (m.variant_characters || []).map((x) => x.variant_character_t).join('、') === sig)) {
      rows.push({
        label: '其他写法', kind: 'chips',
        chips: first.map((x) => ({ t: x.variant_character_t, s: x.variant_character_s || x.variant_character_t })),
      })
    }
  }
  if (e.replace_character_t) {
    rows.push({
      label: '替代字', kind: 'chips',
      chips: [{ t: e.replace_character_t, s: e.replace_character_s || e.replace_character_t }],
    })
  }
  // 读音/编码类在后：中古音韵、普通话读音、Unicode
  if (!isBorrow.value && !isMulti.value) {
    const book = e.mc?.rhyme_book_t || ''
    const bookName = book ? (book.startsWith('《') ? book : `《${book}》`) : ''
    const mc = e.mc ? `${bookName}${e.mc.mc_text || ''}` : ''
    if (mc) rows.push({ label: '中古音韵', kind: 'text', value: mc, cls: 'gz' })
    if (b?.putonghua_pron) rows.push({ label: '普通话读音', kind: 'text', value: b.putonghua_pron, cls: 'py' })
  }
  if (!isMulti.value && b?.unicode_codepoint) {
    rows.push({ label: 'Unicode', kind: 'text', value: b.unicode_codepoint, cls: 'py' })
  }
  return rows
})

onMounted(async () => {
  try {
    const [detail, tree] = await Promise.all([api.character(props.id), api.regions()])
    entry.value = detail
    regions.value = tree.results
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载条目失败'
  }
})

watch(() => props.id, async (id) => {
  activeIdx.value = 0
  error.value = ''
  try {
    entry.value = await api.character(id)
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载条目失败'
  }
})

const activeVariant = computed<Variant | null>(() => {
  const e = entry.value
  if (!e) return null
  if (e.variants.length) return e.variants[activeIdx.value] || null
  // 多字条目没有异读层：readings / meanings 直接挂顶层（契约 §3.6）
  if (!e.readings) return null
  return {
    id: 0, variant_reading_serial: 0, variant_reading_type: '无',
    note_t: '', note_s: '', note_t_status: '', note_s_status: '',
    readings: e.readings, meanings: e.meanings || [],
  }
})

const sharedVariantSig = computed(() => {
  const ms = activeVariant.value?.meanings || []
  if (!ms.length) return ''
  const sig = (ms[0].variant_characters || []).map((x) => x.variant_character_t).join('、')
  return sig && ms.every((m) => (m.variant_characters || []).map((x) => x.variant_character_t).join('、') === sig) ? sig : ''
})

const totalReadings = computed(() => {
  const e = entry.value
  if (!e) return 0
  return e.variants.length ? e.variants.reduce((n, v) => n + v.readings.length, 0) : (e.readings?.length || 0)
})

// 书名号里的文献信息按授权级别分级显示；脚注按出现顺序编号
const footnotes = computed<Citation[]>(() => {
  const out: Citation[] = []
  const seen = new Set<string>()
  const push = (c: Citation) => {
    const k = `${c.code}|${c.page_from}|${c.page_to}`
    if (!seen.has(k)) { seen.add(k); out.push(c) }
  }
  if (entry.value) for (const c of entry.value.citations || []) push(c)
  const v = activeVariant.value
  if (!v) return out
  for (const r of v.readings) for (const c of r.source.citations) push(c)
  for (const m of v.meanings) for (const c of m.citations || []) push(c)
  return out
})

function citeNo(c: Citation): number {
  return footnotes.value.findIndex(x => x.code === c.code && x.page_from === c.page_from && x.page_to === c.page_to) + 1
}

function citeLabel(c: Citation): string {
  const page = c.page_from == null ? '' : (c.page_to == null || c.page_to === c.page_from
    ? ` p.${c.page_from}` : ` p.${c.page_from}–${c.page_to}`)
  return `《${c.title}》${page}`
}

function regionPath(): string {
  const names: string[] = []
  const find = (nodes: RegionNode[], target: string): boolean => {
    for (const n of nodes) {
      names.push(zh(n.region_name_t, n.region_name_s))
      if (n.region_name_s === target) return true
      if (find(n.children, target)) return true
      names.pop()
    }
    return false
  }
  find(regions.value, '海宁')
  return names.join(' › ') || '海宁'
}

const circled = ['①', '②', '③', '④', '⑤', '⑥', '⑦', '⑧', '⑨', '⑩']

function anyAuto(...statuses: string[]): boolean {
  return statuses.includes('自动')
}
</script>

<template>
  <div v-if="error" class="home-wrap"><div class="card err">{{ error }}</div></div>
  <div v-else-if="!entry" class="home-wrap"><div class="card hint">加载中…</div></div>

  <template v-else>
    <nav class="crumb">
      <RouterLink to="/">首页</RouterLink><span class="sep">/</span>
      <span>{{ entry.section_name || '辞典' }}</span><span class="sep">/</span>
      <span class="cur">{{ entry.char_key }}</span>
      <span class="pill ok">{{ entry.status }}</span>
      <span style="margin-left: auto; font-size: 11.5px; color: #cbd5e1">上次更新 {{ entry.updated_at?.slice(0, 10) }}</span>
    </nav>

    <div class="layout entry-layout">
      <div class="col-main">
        <!-- 字头区不参与繁简切换：char_key 为繁体规范形；繁简同形时不再重复简体框 -->
        <section class="card hero" :class="heroClass">
          <div class="hero-l">
            <h1 class="bigchar serif">{{ entry.char_key }}<sup v-if="entry.homoform_count > 1" class="hf-big">{{ entry.homoform_order }}</sup></h1>
            <div v-if="showSimp" class="bigchar-sub">
              <span class="lbl">简体</span>
              <span class="ch">{{ entry.char_key_s }}</span>
            </div>
          </div>
          <div class="hero-r">
            <div class="hero-title">
              <em>{{ entry.character_type }}</em>
              <span v-if="isBorrow" class="pill borrow">借用字</span>
            </div>
            <dl class="meta">
              <template v-for="row in metaRows" :key="row.label">
                <dt>{{ row.label }}</dt>
                <dd :class="row.cls">
                  <template v-if="row.kind === 'chips'">
                    <span v-for="(v, i) in row.chips || []" :key="i" class="chip serif">{{ v.t }}<span v-if="v.s && v.s !== v.t" class="simp">（{{ v.s }}）</span></span>
                  </template>
                  <span v-else>{{ row.value }}</span>
                </dd>
              </template>
            </dl>
          </div>
        </section>

        <section class="card block">
          <div class="block-h">
            <h2>读音与释义</h2>
            <span class="cnt">{{ entry.variants.length ? entry.variants.length + ' 个异读 · ' : '' }}{{ totalReadings }} 条读音</span>
          </div>

          <div class="region-bar">
            <span class="lbl">当前地域</span>
            <div class="region-path">{{ regionPath() }}</div>
          </div>

          <div v-if="entry.variants.length" class="tabs">
            <button v-for="(v, i) in entry.variants" :key="v.id"
                    :class="{ tab: true, on: i === activeIdx }" @click="activeIdx = i">
              <i class="dot"></i>{{ v.variant_reading_type === '无' ? '本读' : v.variant_reading_type }}
              <span class="sn">异读 {{ v.variant_reading_serial }}</span>
            </button>
          </div>

          <!-- 读音表：没有读音的方言点不占行 -->
          <div class="sub">
            <div class="sub-h"><span class="ttl">读音表</span><span class="sct">行 = 方言点 · 拼音含声调</span></div>
            <div class="sub-b">
              <table class="pron">
                <thead>
                  <tr><th>方言点</th><th>拼音</th><th>国际音标</th><th>音频</th><th>说明</th></tr>
                </thead>
                <tbody>
                  <tr v-for="r in activeVariant?.readings || []" :key="r.id">
                    <td>{{ zh(r.region.region_name_t, r.region.region_name_s) }}</td>
                    <td class="full">{{ r.roman_complete }}</td>
                    <td class="ipa">{{ r.ipa || '—' }}</td>
                    <!-- 音频列位固定：没有录音时按钮保留但置灰（决策 v1.41） -->
                    <td class="audio-cell">
                      <button
                        type="button"
                        class="audio"
                        :disabled="!r.audios.length"
                        :title="r.audios.length ? '录音播放接口 0.4 开放' : '暂无录音'"
                      >▶ 播放</button>
                    </td>
                    <td class="note">
                      <template v-if="zh(r.note_t, r.note_s)">
                        {{ zh(r.note_t, r.note_s) }}<span v-if="anyAuto(r.note_t_status, r.note_s_status)" class="auto-flag">自动</span>
                      </template>
                      <span v-else class="none-txt">暂无</span>
                      <template v-for="c in r.source.citations" :key="c.code + String(c.page_from)">
                        <sup class="cite" :title="citeLabel(c)">[{{ citeNo(c) }}]</sup>
                      </template>
                      <span v-if="!r.source.citations.length && r.source.label" class="src-txt">{{ r.source.label }}</span>
                    </td>
                  </tr>
                  <tr v-if="!(activeVariant?.readings || []).length"><td colspan="5" class="hint">本异读暂无读音记录</td></tr>
                </tbody>
              </table>
            </div>
          </div>

          <!-- 释义：繁简切换只作用于释义与例句 -->
          <div class="sub">
            <div class="sub-h"><span class="ttl">释义</span><span class="sct">{{ activeVariant?.meanings.length || 0 }} 个义项</span></div>
            <div class="sub-b">
              <div v-for="(m, i) in activeVariant?.meanings || []" :key="m.id" class="sense">
                <div class="sense-h">
                  <span class="num">{{ circled[i] || m.meaning_serial }}</span>
                  <span v-if="m.meaning_class" class="pos">{{ m.meaning_class }}</span>
                </div>
                <p class="def gz">
                  {{ zh(m.meaning_main_t, m.meaning_main_s) }}
                  <span v-if="anyAuto(m.meaning_main_t_status, m.meaning_main_s_status)" class="auto-flag">自动</span>
                  <template v-for="c in m.citations || []" :key="c.code + String(c.page_from)">
                    <sup class="cite" :title="citeLabel(c)">[{{ citeNo(c) }}]</sup>
                  </template>
                </p>
                <div v-for="s in m.sentences" :key="s.id" class="sent">
                  <span class="sent-t">{{ zh(s.sentence_main_t, s.sentence_main_s) }}</span>
                  <span v-if="anyAuto(s.sentence_main_t_status, s.sentence_main_s_status)" class="auto-flag">自动</span>
                  <span v-if="s.explanation_t || s.explanation_s" class="sent-e">
                    （{{ zh(s.explanation_t, s.explanation_s) }}）
                  </span>
                </div>
                <div v-if="m.variant_characters?.length && !sharedVariantSig" class="variant-chars">
                  <span class="lbl">其他写法</span>
                  <span v-for="(v, vi) in m.variant_characters" :key="vi" class="chip serif">{{ v.variant_character_t }}<span v-if="v.variant_character_s && v.variant_character_s !== v.variant_character_t" class="simp">（{{ v.variant_character_s }}）</span></span>
                </div>
              </div>
              <p v-if="!(activeVariant?.meanings || []).length" class="hint">暂无释义</p>
              <!-- 异读整体说明：异读维度的注释，放在释义最后（不是读音表的说明列）；无内容不渲染 -->
              <div v-if="entry.variants.length && activeVariant && zh(activeVariant.note_t, activeVariant.note_s)" class="vnote">
                <span class="vt">说明</span>
                <span>{{ zh(activeVariant.note_t, activeVariant.note_s) }}</span>
                <span v-if="anyAuto(activeVariant.note_t_status, activeVariant.note_s_status)" class="auto-flag">自动</span>
              </div>
            </div>
          </div>

          <!-- 参考文献脚注 -->
          <div v-if="footnotes.length" class="sub">
            <div class="sub-h"><span class="ttl">参考文献</span></div>
            <div class="sub-b refs">
              <div v-for="(c, i) in footnotes" :key="c.code + String(c.page_from)" class="ref">
                <span class="ref-no">[{{ i + 1 }}]</span>
                <span>{{ citeLabel(c) }}（{{ c.quote_type }}，{{ c.license_level }}）</span>
                <span v-if="c.excerpt" class="ref-excerpt">「{{ c.excerpt }}」</span>
                <a v-if="c.source_url" :href="c.source_url" target="_blank" rel="noopener">来源</a>
              </div>
            </div>
          </div>
        </section>
      </div>
    </div>
  </template>
</template>

<style scoped>
/* 同形字序号放字头第一行，不再占条目信息的一行 */
.hf-big { font-size: .26em; font-weight: 700; color: var(--blue); margin-left: 3px; vertical-align: super; line-height: 0; letter-spacing: 0; }
/* 多字条目：字头不再挤在 210px 方框里；2–3 字放宽左栏，≥4 字改通栏横排 */
.hero-multi { grid-template-columns: minmax(240px, auto) 1fr; }
.hero-multi .bigchar { font-size: clamp(36px, 5vw, 54px); white-space: nowrap; }
.hero-multi .hf-big { font-size: .34em; }
.hero-long { grid-template-columns: 1fr; }
.hero-long .hero-l { border-right: none; border-bottom: 1px solid var(--line2); align-items: flex-start; padding: 22px 28px 16px; }
.hero-long .bigchar { font-size: clamp(28px, 3.6vw, 40px); line-height: 1.4; word-break: break-word; white-space: normal; }
  .hero-long .hf-big { font-size: .42em; }
  .hero-long .bigchar-sub { margin-top: 10px; }
/* 与单字一致：窄屏下多字字头也独占一整行，条目信息移到下方 */
@media (max-width: 1000px) {
  .hero.hero-multi { grid-template-columns: 1fr; }
  .hero-multi .bigchar { white-space: normal; word-break: break-word; }
}

.entry-layout { grid-template-columns: minmax(0, 1fr); }
.home-wrap { max-width: 1180px; margin: 0 auto; padding: 32px 28px; }
.err { padding: 18px 24px; color: #b91c1c; }
.hint { font-size: 12.5px; color: var(--muted); margin: 4px 0; }
.auto-flag { display: inline-block; margin-left: 6px; padding: 0 5px; font-size: 10px; color: #92400e; background: #fef3c7; border: 1px solid #fde68a; border-radius: 3px; vertical-align: 1px; }
.cite { color: var(--blue); font-size: 10.5px; margin-left: 3px; }
.audio:disabled { color: #cbd5e1; background: #f2f5f9; cursor: not-allowed; }
.audio-cell { white-space: nowrap; }
.src-txt { color: var(--muted); font-size: 11.5px; }
.sent { font-size: 12.5px; color: var(--ink3); margin: 8px 0 0 22px; line-height: 1.8; }
.sent-e { color: var(--muted); }
.variant-chars { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin: 8px 0 0 22px; }
.variant-chars .lbl { font-size: 10.5px; font-weight: 700; color: var(--muted); letter-spacing: .08em; }
.refs { padding: 10px 0 2px; }
.ref { font-size: 12px; color: var(--ink3); line-height: 1.8; display: flex; gap: 8px; align-items: baseline; }
.ref-no { color: var(--blue); font-weight: 700; flex: none; }
.ref-excerpt { color: var(--muted); }
</style>
