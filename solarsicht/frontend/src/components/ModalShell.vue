<script setup>
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import AppIcon from './AppIcon.vue'

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, required: true },
  subtitle: { type: String, default: '' },
  size: { type: String, default: 'lg' },
  saving: { type: Boolean, default: false },
  closeOnBackdrop: { type: Boolean, default: true },
  closable: { type: Boolean, default: true },
})

const emit = defineEmits(['close'])
const closeButton = ref(null)
const titleId = `modal-title-${Math.random().toString(36).slice(2, 8)}`

const sizes = {
  sm: 'max-w-md',
  md: 'max-w-xl',
  lg: 'max-w-3xl',
  xl: 'max-w-5xl',
  '2xl': 'max-w-6xl',
  full: 'max-w-[96rem]',
}

function requestClose() {
  if (props.saving || !props.closable) return
  emit('close')
}

function onBackdrop() {
  if (props.closeOnBackdrop) requestClose()
}

function onKey(event) {
  if (!props.open) return
  if (event.key === 'Escape') {
    event.preventDefault()
    requestClose()
  }
}

let previousOverflow = ''
watch(
  () => props.open,
  async (isOpen) => {
    if (isOpen) {
      previousOverflow = document.body.style.overflow
      document.body.style.overflow = 'hidden'
      document.addEventListener('keydown', onKey)
      await nextTick()
      closeButton.value?.focus?.()
    } else {
      document.body.style.overflow = previousOverflow
      document.removeEventListener('keydown', onKey)
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKey)
  document.body.style.overflow = previousOverflow
})
</script>

<template>
  <Teleport to="body">
    <Transition name="modal">
      <div
        v-if="open"
        class="fixed inset-0 z-[100] flex items-end justify-center overflow-y-auto bg-[#07120b]/45 p-0 backdrop-blur-[3px] sm:items-center sm:p-4"
        role="presentation"
        @mousedown.self="onBackdrop"
      >
        <div
          class="modal-panel animate-fade-up sm:max-h-[90vh]"
          :class="sizes[size] || sizes.lg"
          role="dialog"
          aria-modal="true"
          :aria-labelledby="titleId"
        >
          <div class="modal-head">
            <div class="min-w-0">
              <h2 :id="titleId" class="text-lg font-semibold tracking-tight text-ink">{{ title }}</h2>
              <p v-if="subtitle" class="mt-1 text-[12.5px] leading-relaxed text-muted">{{ subtitle }}</p>
            </div>
            <button
              v-if="closable"
              ref="closeButton"
              class="icon-btn h-8 w-8"
              aria-label="Dialog schließen"
              :disabled="saving"
              @click="requestClose"
            >
              <AppIcon name="x" :size="18" />
            </button>
          </div>

          <div class="modal-body">
            <slot />
          </div>

          <div v-if="$slots.footer" class="modal-foot">
            <slot name="footer" />
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.modal-enter-active,
.modal-leave-active {
  transition: opacity 0.2s ease;
}
.modal-enter-active .modal-panel,
.modal-leave-active .modal-panel {
  transition: opacity 0.22s ease, transform 0.22s ease;
}
.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}
.modal-enter-from .modal-panel,
.modal-leave-to .modal-panel {
  opacity: 0;
  transform: translateY(10px) scale(0.99);
}
</style>
