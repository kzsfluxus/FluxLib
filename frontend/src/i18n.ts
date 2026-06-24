import { createI18n } from 'vue-i18n'
import en from '../i18n/locales/en.json'
import hu from '../i18n/locales/hu.json'
import fr from '../i18n/locales/fr.json'
import de from '../i18n/locales/de.json'

// A felület nyelvei. Alapértelmezett és fallback: angol (en).
export const SUPPORTED_LOCALES = ['en', 'hu', 'fr', 'de'] as const
export type Locale = (typeof SUPPORTED_LOCALES)[number]

const STORAGE_KEY = 'fluxlib.locale'

function isLocale(value: string | null): value is Locale {
  return value != null && (SUPPORTED_LOCALES as readonly string[]).includes(value)
}

function initialLocale(): Locale {
  const saved = localStorage.getItem(STORAGE_KEY)
  if (isLocale(saved)) return saved
  const fromBrowser = navigator.language?.slice(0, 2) ?? ''
  if (isLocale(fromBrowser)) return fromBrowser
  return 'en'
}

export const i18n = createI18n({
  legacy: false,
  globalInjection: true,
  locale: initialLocale(),
  fallbackLocale: 'en',
  messages: { en, hu, fr, de },
})

export function currentLocale(): Locale {
  return i18n.global.locale.value as Locale
}

export function setLocale(locale: Locale): void {
  i18n.global.locale.value = locale
  localStorage.setItem(STORAGE_KEY, locale)
  document.documentElement.setAttribute('lang', locale)
}
