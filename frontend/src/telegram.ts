type MiniApp = {
  initData: string
  ready(): void
  expand(): void
  close(): void
  setHeaderColor(color: string): void
  setBackgroundColor(color: string): void
  isVersionAtLeast(v: string): boolean
  openTelegramLink(url: string): void
  openLink(url: string): void
  BackButton: {
    show(): void
    hide(): void
    onClick(fn: () => void): void
    offClick(fn: () => void): void
  }
  HapticFeedback: { selectionChanged(): void; notificationOccurred(kind: "success" | "error"): void }
}
declare global {
  interface Window {
    Telegram?: { WebApp: MiniApp }
  }
  const __DEMO__: boolean
}
export const tg = __DEMO__ ? undefined : window.Telegram?.WebApp
export function startTelegram() {
  if (!tg) return
  tg.ready()
  tg.expand()
  if (tg.isVersionAtLeast("6.9")) {
    tg.setHeaderColor("#e4f2ff")
    tg.setBackgroundColor("#e4f2ff")
  }
}
export function haptic(kind?: "success" | "error") {
  if (!tg?.isVersionAtLeast("6.1")) return
  if (kind) tg.HapticFeedback.notificationOccurred(kind)
  else tg.HapticFeedback.selectionChanged()
}
export function openExternal(link: string) {
  const url = new URL(link)
  if (url.protocol !== "https:") return
  if (tg?.isVersionAtLeast("6.1")) {
    if (url.hostname === "t.me") tg.openTelegramLink(url.href)
    else tg.openLink(url.href)
  } else window.open(url.href, "_blank", "noopener,noreferrer")
}
