import { reactive, watch } from 'vue'

export type VariantMode = 't' | 's'

export const ui = reactive<{ mode: VariantMode; query: string }>({
  mode: 't',
  query: '',
})

watch(
  () => ui.mode,
  (mode) => {
    document.body.classList.toggle('mode-t', mode === 't')
    document.body.classList.toggle('mode-s', mode === 's')
  },
  { immediate: true },
)

export function zh(t: string, s: string): string {
  return ui.mode === 't' ? t || s : s || t
}
