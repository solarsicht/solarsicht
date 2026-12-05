<script setup>
import AppIcon from '@/components/AppIcon.vue'

defineEmits(['close'])
</script>

<template>
  <section class="mt-3 rounded-xl border border-accent-200 bg-accent-50/50 p-3 dark:border-accent-800/60 dark:bg-accent-900/10 sm:p-4">
    <div class="flex items-start justify-between gap-3">
      <div>
        <h4 class="text-sm font-semibold text-ink">Hindernisse einfach erklärt</h4>
        <p class="mt-0.5 text-[11.5px] leading-relaxed text-muted">
          „Von“, „bis“ und „Höhe“ beschreiben, welchen Teil des Himmels ein Objekt verdeckt.
        </p>
      </div>
      <button type="button" class="icon-btn h-7 w-7" aria-label="Erklärung schließen" @click="$emit('close')">
        <AppIcon name="x" :size="15" />
      </button>
    </div>

    <div class="mt-3 grid gap-4 lg:grid-cols-[1.05fr_1fr]">
      <svg viewBox="0 0 720 320" class="w-full rounded-lg border border-line bg-card/70" role="img" aria-label="Erklärgrafik: Haus mit PV-Fläche, Baum, Kompass, Schattenkeil und Höhenwinkel">
        <!-- Draufsicht -->
        <text x="22" y="22" class="fill-muted text-[11px] font-bold uppercase tracking-wide">Draufsicht</text>
        <circle cx="170" cy="160" r="120" class="fill-card/60 stroke-line" />
        <circle cx="170" cy="160" r="94" class="fill-none stroke-line/70" stroke-dasharray="3 6" />
        <g class="fill-muted text-[10px] font-bold">
          <text x="170" y="34" text-anchor="middle">N</text>
          <text x="296" y="164" text-anchor="middle">O</text>
          <text x="170" y="294" text-anchor="middle">S</text>
          <text x="44" y="164" text-anchor="middle">W</text>
        </g>
        <g class="fill-faint text-[8.5px]">
          <text x="170" y="48" text-anchor="middle">0°</text>
          <text x="282" y="164" text-anchor="middle">90°</text>
          <text x="170" y="281" text-anchor="middle">180°</text>
          <text x="58" y="164" text-anchor="middle">270°</text>
        </g>

        <!-- Schattenkeil von 20° bis 70° -->
        <path d="M 170 160 L 210.4 44.1 A 120 120 0 0 1 280.9 114.6 Z" fill="#64748b" fill-opacity="0.2" stroke="#94a3b8" stroke-opacity="0.6" stroke-width="1.2" />

        <!-- Haus mit PV -->
        <rect x="150" y="142" width="40" height="42" rx="4" class="fill-card stroke-ink/30" stroke-width="1.5" />
        <line x1="150" y1="164" x2="190" y2="164" class="stroke-ink/20" stroke-width="1.2" />
        <rect x="155" y="167" width="30" height="13" rx="1.5" class="fill-accent-500" />
        <path d="M 162 167 V 180 M 170 167 V 180 M 178 167 V 180" stroke="#ffffff" stroke-opacity="0.6" stroke-width="0.9" />
        <text x="170" y="158" text-anchor="middle" class="fill-ink text-[8px] font-bold">Haus</text>

        <!-- Baum bei ca. 45° -->
        <ellipse cx="233" cy="100" rx="18" ry="4" fill="#0f172a" opacity="0.08" />
        <rect x="230" y="78" width="5" height="22" rx="2" fill="#8b5a2b" />
        <path d="M233 46 L219 76 H227 L214 96 H252 L239 76 H247 Z" fill="#15803d" />
        <path d="M233 46 L227 60 H239 Z" fill="#4ade80" opacity="0.85" />
        <text x="233" y="116" text-anchor="middle" class="fill-muted text-[8.5px] font-semibold">Baum</text>

        <!-- Nr. 1 und 2 an den Keilrändern -->
        <g>
          <line x1="210" y1="44" x2="190" y2="27" class="stroke-accent-600" stroke-width="1.2" />
          <circle cx="184" cy="22" r="10" class="fill-accent-600" />
          <text x="184" y="26" text-anchor="middle" fill="#ffffff" font-size="11" font-weight="700">1</text>
          <text x="150" y="19" text-anchor="end" class="fill-accent-700 text-[9px] font-bold dark:fill-accent-300">von</text>
        </g>
        <g>
          <line x1="281" y1="115" x2="301" y2="98" class="stroke-accent-600" stroke-width="1.2" />
          <circle cx="307" cy="93" r="10" class="fill-accent-600" />
          <text x="307" y="97" text-anchor="middle" fill="#ffffff" font-size="11" font-weight="700">2</text>
          <text x="319" y="90" class="fill-accent-700 text-[9px] font-bold dark:fill-accent-300">bis</text>
        </g>
        <text x="244" y="149" text-anchor="middle" class="fill-muted text-[8.5px] font-semibold">Schattenkeil</text>

        <!-- Seitenansicht -->
        <text x="386" y="22" class="fill-muted text-[11px] font-bold uppercase tracking-wide">Seitenansicht</text>
        <line x1="370" y1="270" x2="704" y2="270" class="stroke-line" stroke-width="1.5" />
        <rect x="404" y="218" width="54" height="52" rx="3" class="fill-card stroke-ink/30" stroke-width="1.4" />
        <path d="M 396 218 L 431 190 L 466 218 Z" fill="#b45309" />
        <rect x="423" y="242" width="14" height="28" rx="1" fill="#92400e" opacity="0.75" />
        <rect x="405" y="196" width="52" height="8" rx="1.5" class="fill-accent-500" />
        <path d="M 413 196 V 204 M 422 196 V 204 M 431 196 V 204 M 440 196 V 204 M 449 196 V 204" stroke="#ffffff" stroke-opacity="0.6" stroke-width="0.8" />

        <rect x="617" y="206" width="6" height="64" rx="2.5" fill="#8b5a2b" />
        <path d="M620 90 L598 154 H608 L588 198 H652 L632 154 H642 Z" fill="#15803d" />
        <path d="M620 90 L632 128 H608 Z" fill="#4ade80" opacity="0.8" />
        <text x="620" y="292" text-anchor="middle" class="fill-muted text-[8.5px] font-semibold">Hindernis</text>
        <text x="431" y="288" text-anchor="middle" class="fill-muted text-[8.5px] font-semibold">PV-Fläche</text>
        <text x="525" y="262" text-anchor="middle" class="fill-faint text-[8px] font-semibold">Abstand</text>

        <!-- Linie, Bogen und Winkel -->
        <line x1="460" y1="200" x2="620" y2="118" class="stroke-accent-600" stroke-width="2" stroke-dasharray="7 5" />
        <line x1="460" y1="200" x2="620" y2="200" class="stroke-faint" stroke-width="1" stroke-dasharray="3 4" />
        <path d="M 520 200 A 60 60 0 0 0 512.4 172" fill="none" class="stroke-accent-700 dark:stroke-accent-300" stroke-width="2" />
        <text x="548" y="169" text-anchor="middle" class="fill-accent-700 text-[20px] font-bold dark:fill-accent-300">28°</text>
        <text x="548" y="183" text-anchor="middle" class="fill-faint text-[8px] font-semibold uppercase tracking-wide">Höhe</text>
        <g>
          <line x1="500" y1="188" x2="526" y2="172" class="stroke-accent-600" stroke-width="1.2" />
          <circle cx="518" cy="196" r="10" class="fill-accent-600" />
          <text x="518" y="200" text-anchor="middle" fill="#ffffff" font-size="11" font-weight="700">3</text>
        </g>
        <text x="476" y="215" text-anchor="middle" class="fill-faint text-[8px] font-semibold">Modulhöhe</text>
      </svg>

      <div class="space-y-2.5 text-[11.5px] leading-relaxed text-muted">
        <p class="flex gap-2.5">
          <span class="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-accent-600 text-[10px] font-bold text-white">1</span>
          <span><b class="text-ink">„Azimut von“</b> ist der linke Rand des Hindernisses. Du peilst vom Modul aus nach links.</span>
        </p>
        <p class="flex gap-2.5">
          <span class="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-accent-600 text-[10px] font-bold text-white">2</span>
          <span><b class="text-ink">„Azimut bis“</b> ist der rechte Rand. Gezählt wird im Uhrzeigersinn: 0° = Norden, 90° = Osten, 180° = Süden, 270° = Westen.</span>
        </p>
        <p class="flex gap-2.5">
          <span class="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-accent-600 text-[10px] font-bold text-white">3</span>
          <span><b class="text-ink">„Höhe“</b> ist der Winkel vom Modul zur Spitze des Hindernisses. Steht die Sonne tiefer als dieser Winkel, ist deine Fläche im Schatten.</span>
        </p>

        <div class="space-y-2 rounded-lg border border-line bg-card p-3 text-[11px]">
          <p>
            <b class="text-ink">Geländehorizont</b> = Berge und Hügel in der Ferne. Den lädt PVGIS
            automatisch als 72-Werte-Profil.
          </p>
          <p>
            <b class="text-ink">Hindernisse</b> = Dinge in der Nähe, die du selbst kennst: Bäume,
            Häuser, Schornsteine, Gauben.
          </p>
          <p>
            <b class="text-ink">Je MPPT</b> = nur eintragen, wenn das Hindernis nur eine bestimmte
            Fläche trifft. Beispiel: Das Nachbarhaus verschattet nur die Ostfassade, nicht das Süddach.
          </p>
        </div>
        <p class="rounded-lg bg-raised/60 px-2.5 py-2 text-[10.5px] text-faint">
          Tipp: Für die App reicht eine grobe Schätzung. Wichtiger als der letzte Grad ist, dass
          „von“, „bis“ und die Höhe ungefähr zusammenpassen.
        </p>
      </div>
    </div>
  </section>
</template>
