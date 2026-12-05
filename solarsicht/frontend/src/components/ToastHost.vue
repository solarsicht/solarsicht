<script setup>
import AppIcon from './AppIcon.vue'
import { remove, toasts } from '@/lib/toast'

const styles = {
  success: {
    wrap: 'border-accent-200 bg-white text-ink dark:border-accent-800/60 dark:bg-[#122019]',
    icon: 'bg-accent-100 text-accent-700 dark:bg-accent-900/50 dark:text-accent-300',
    name: 'check',
  },
  error: {
    wrap: 'border-red-200 bg-white text-ink dark:border-red-900/60 dark:bg-[#211315]',
    icon: 'bg-red-100 text-red-600 dark:bg-red-950/60 dark:text-red-400',
    name: 'alert',
  },
  info: {
    wrap: 'border-line bg-white text-ink dark:bg-[#122019]',
    icon: 'bg-raised text-muted',
    name: 'info',
  },
}
</script>

<template>
  <Teleport to="body">
    <div class="pointer-events-none fixed inset-x-0 bottom-4 z-[120] flex flex-col items-center gap-2 px-4 sm:bottom-6 sm:right-6 sm:left-auto sm:items-end">
      <TransitionGroup name="toast">
        <div
          v-for="item in toasts"
          :key="item.id"
          class="pointer-events-auto flex w-full max-w-sm items-start gap-3 rounded-2xl border p-3.5 pr-3 shadow-lift backdrop-blur-xl animate-toast-in"
          :class="styles[item.type]?.wrap || styles.info.wrap"
          role="status"
        >
          <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-full" :class="styles[item.type]?.icon || styles.info.icon">
            <AppIcon :name="styles[item.type]?.name || 'info'" :size="17" />
          </span>
          <p class="min-w-0 flex-1 pt-1 text-sm font-medium leading-snug">{{ item.message }}</p>
          <button
            class="icon-btn h-7 w-7 text-faint hover:text-ink"
            aria-label="Meldung schließen"
            @click="remove(item.id)"
          >
            <AppIcon name="x" :size="15" />
          </button>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>

<style scoped>
.toast-enter-active,
.toast-leave-active {
  transition: opacity 0.22s ease, transform 0.22s ease;
}
.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translateY(8px) scale(0.98);
}
</style>
