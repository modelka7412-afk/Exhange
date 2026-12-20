import { useEffect, useRef, useState, type ReactNode } from "react"
import { ArrowUpRight, Check, ChevronDown, Copy, Heart, LoaderCircle, X } from "lucide-react"
import { wallets, type Wallet } from "./types"
import { haptic } from "./telegram"

export function Brand({ size = 29 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="currentColor" aria-hidden>
      <path d="M14 2.3c0-1.1-1.2-1.65-2.05-.96L1.8 9.6c-1 .83-1.03 2.36-.05 3.22l5.12 4.5c.85.76 2.18.16 2.18-.99V12.8h18.72c1.67 0 3.03-1.35 3.03-3.02V8.6c0-1.67-1.36-3.02-3.03-3.02H14Z" />
      <path d="M18 29.7c0 1.1 1.2 1.65 2.05.96L30.2 22.4c1-.83 1.03-2.36.05-3.22l-5.12-4.5c-.85-.76-2.18-.16-2.18.99v3.53H4.23A3.03 3.03 0 0 0 1.2 22.22v1.18c0 1.67 1.36 3.02 3.03 3.02H18Z" />
    </svg>
  )
}
export function ReserveIcon({ size = 25 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 26 26"
      fill="none"
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <ellipse cx="16.5" cy="5.5" rx="7.5" ry="3.6" />
      <path d="M9 5.5v4M24 5.5v10c0 1.9-3.2 3.6-7.5 3.6M24 10.5c0 1.9-3.2 3.6-7.5 3.6" />
      <ellipse cx="9" cy="13" rx="7.5" ry="3.6" />
      <path d="M1.5 13v7.3c0 2 3.3 3.6 7.5 3.6s7.5-1.6 7.5-3.6V13M1.5 16.7c0 2 3.3 3.6 7.5 3.6s7.5-1.6 7.5-3.6" />
    </svg>
  )
}

export function Coin({ code }: { code: Wallet }) {
  return (
    <span className={"coin coin-" + code} aria-hidden>
      {code === "c" ? (
        <svg width="68%" height="68%" viewBox="0 0 24 24" fill="white">
          <path d="M2.1 10.5 21 3c1.1-.43 1.65.3 1.34 1.75l-3.06 15.34c-.21 1.06-.92 1.38-1.84.76l-6.4-4.72c-.7-.48-.7-.83-.03-1.45l7.22-6.81c.54-.53.12-.71-.44-.35L8.3 13.46c-.67.43-1.05.44-1.85.2l-4.38-1.38c-1.3-.4-1.3-1.24.03-1.78Z" />
        </svg>
      ) : code === "x" ? (
        <svg width="68%" height="68%" viewBox="0 0 24 24" fill="white">
          <path d="M21.8 2.2c-4.6-.3-9.2 1.6-12.1 5.8l-4.3.5-3 3 5.1 1.7 3.3 3.3 1.7 5.1 3-3 .5-4.3c4.2-2.9 6.1-7.5 5.8-12.1ZM7.3 15.4c-2.4.3-3.8 2.3-4.6 5.9 3.6-.8 5.6-2.2 5.9-4.6Z" />
          <circle cx="15.7" cy="8.3" r="2.1" fill="#16264b" />
        </svg>
      ) : (
        <Heart size="60%" fill="white" strokeWidth={1} />
      )}
    </span>
  )
}
export function WalletButton({
  code,
  click,
  source,
}: {
  code: Wallet
  click: () => void
  source?: boolean
}) {
  return (
    <button
      type="button"
      aria-label={(source ? "Откуда: " : "Куда: ") + wallets[code]}
      className="wallet-button"
      onClick={click}
    >
      <Coin code={code} />
      {wallets[code]}
      <ChevronDown size={16} strokeWidth={2.75} />
    </button>
  )
}
export function Spinner() {
  return <LoaderCircle className="spin" size={22} aria-label="Загрузка" />
}
export function Sheet({
  title,
  close,
  children,
}: {
  title: string
  close: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    const overflow = document.body.style.overflow
    document.body.style.overflow = "hidden"
    return () => {
      dialog.close()
      document.body.style.overflow = overflow
    }
  }, [])
  return (
    <dialog
      ref={ref}
      aria-labelledby="sheet-title"
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
      onClick={(e) => {
        if (e.target === ref.current) close()
      }}
    >
      <div className="sheet">
        <div className="sheet-header">
          <h2 id="sheet-title">{title}</h2>
          <button className="circle" autoFocus aria-label="Закрыть" onClick={close}>
            <X size={21} />
          </button>
        </div>
        <div className="sheet-body">{children}</div>
      </div>
    </dialog>
  )
}
export function CopyValue({ value }: { value: string }) {
  const [copied, setCopied] = useState(false)
  const ref = useRef<HTMLSpanElement>(null)
  async function copy() {
    try {
      await navigator.clipboard.writeText(value)
    } catch {
      const range = document.createRange()
      range.selectNodeContents(ref.current!)
      const selection = window.getSelection()
      selection?.removeAllRanges()
      selection?.addRange(range)
      if (!document.execCommand("copy")) return
    }
    haptic()
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1700)
  }
  return (
    <button className="copy-value" aria-label={"Скопировать " + value} onClick={copy}>
      <span ref={ref}>{value}</span>
      {copied ? <Check size={16} /> : <Copy size={15} />}
    </button>
  )
}
export function Notice({ children, retry }: { children: ReactNode; retry?: () => void }) {
  return (
    <div className="notice" role="alert">
      {children}
      {retry && (
        <button type="button" className="text-link" onClick={retry}>
          Повторить
        </button>
      )}
    </div>
  )
}
export function Banners({ help, reserves }: { help: () => void; reserves: () => void }) {
  const [page, setPage] = useState(0)
  const rail = useRef<HTMLDivElement>(null)
  const drag = useRef<{ x: number; y: number } | null>(null)
  const moved = useRef(false)
  const go = (i: number) => {
    if (page !== i) haptic()
    setPage(i)
  }
  const slides = [
    {
      name: "fox",
      title: "Обмен USDT",
      body: (
        <>
          Между кошельками
          <br />в Telegram
        </>
      ),
      link: "Как это работает",
      action: help,
    },
    {
      name: "vault",
      title: "Резервы",
      body: (
        <>
          Сколько USDT
          <br />
          доступно сейчас
        </>
      ),
      link: "Посмотреть",
      action: reserves,
    },
  ]
  return (
    <section
      className="banners"
      aria-roledescription="Карусель"
      aria-label="Об обменнике"
      onKeyDown={(event) => {
        if (["ArrowLeft", "ArrowRight"].includes(event.key)) {
          event.preventDefault()
          go(1 - page)
        }
      }}
      onPointerDown={(e) => {
        if (!e.isPrimary || e.button !== 0) return
        moved.current = false
        drag.current = { x: e.clientX, y: e.clientY }
      }}
      onPointerMove={(e) => {
        if (!drag.current || !e.isPrimary) return
        let dx = e.clientX - drag.current.x
        if (Math.abs(dx) < 6 || Math.abs(dx) < Math.abs(e.clientY - drag.current.y)) return
        moved.current = true
        e.currentTarget.setPointerCapture(e.pointerId)
        if ((page === 0 && dx > 0) || (page === 1 && dx < 0)) dx *= 0.15
        rail.current!.style.transition = "none"
        rail.current!.style.setProperty("--drag", dx + "px")
      }}
      onPointerUp={(e) => {
        if (!drag.current || !e.isPrimary) return
        const dx = e.clientX - drag.current.x
        if (moved.current && Math.abs(dx) > 34) go(dx < 0 ? 1 : 0)
        rail.current!.style.removeProperty("transition")
        rail.current!.style.removeProperty("--drag")
        drag.current = null
      }}
      onPointerCancel={() => {
        drag.current = null
        rail.current!.removeAttribute("style")
      }}
      onClickCapture={(e) => {
        if (moved.current && e.detail) {
          e.stopPropagation()
          moved.current = false
        }
      }}
    >
      <div ref={rail} className={"banner-rail page-" + page}>
        {slides.map((s, i) => (
          <article key={s.name} className={"banner " + s.name} aria-hidden={page !== i}>
            <h2>{s.title}</h2>
            <p>{s.body}</p>
            <button tabIndex={page === i ? 0 : -1} onClick={s.action}>
              {s.link}
              <ArrowUpRight size={16} strokeWidth={2.4} />
            </button>
          </article>
        ))}
      </div>
      <div className="dots">
        {slides.map((s, i) => (
          <button
            key={s.name}
            aria-label={"Баннер " + (i + 1)}
            aria-pressed={page === i}
            onClick={() => go(i)}
          >
            <span />
          </button>
        ))}
      </div>
    </section>
  )
}
