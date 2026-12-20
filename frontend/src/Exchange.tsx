import { useState } from "react"
import { ArrowUpDown, ArrowRight, Check, Info } from "lucide-react"
import { api } from "./api"
import { fmt, quote, trim } from "./money"
import { haptic } from "./telegram"
import {
  codes,
  errorText,
  from,
  to,
  wallets,
  type Direction,
  type Order,
  type Overlay,
  type Reserves,
  type Route,
  type Wallet,
} from "./types"
import { Banners, Coin, Notice, Sheet, Spinner, WalletButton } from "./ui"

type Props = {
  dirs: Direction[]
  reserves?: Reserves
  loadReserves: () => Promise<Reserves | undefined>
  showReserves: () => void
  show: (overlay: Overlay) => void
  overlay?: Overlay
  close: () => void
  viewOrder: (o: Order) => void
  refresh: () => void
  selected?: Route
  setRoute: (r: Route) => void
  input: string
  setInput: (v: string) => void
}
function amountSize(value: string) {
  return value.length < 5 ? "" : value.length < 8 ? "medium" : value.length < 12 ? "small" : "tiny"
}

export function Exchange(props: Props) {
  const { dirs, reserves, show, overlay, close, viewOrder, selected, setRoute, input, setInput } = props
  const [busy, setBusy] = useState<"create" | "max">()
  const [error, setError] = useState("")
  const [rotation, setRotation] = useState(0)
  const dir = dirs.find((d) => d.id === selected) || dirs[0]
  const banner = <Banners help={() => show("help")} reserves={props.showReserves} />
  if (!dir)
    return (
      <>
        {banner}
        <div className="panel padded">
          <h2>Новый обмен</h2>
          <p>Все направления временно отключены.</p>
          <button className="primary" onClick={props.refresh}>
            Обновить
          </button>
        </div>
      </>
    )
  const src = from(dir.id),
    dst = to(dir.id)
  const max = reserves?.maximums[dir.id] || dir.max
  const preview = quote(dir, input, max)
  const payout = preview.payout ? fmt(preview.payout) : "—"
  const reverse = dirs.find((d) => d.id === dst + "2" + src)
  const source = overlay === "source"
  const options = codes
    .map((code) => ({
      code,
      dir: source
        ? dirs.find((d) => from(d.id) === code && to(d.id) === dst) ||
          dirs.find((d) => from(d.id) === code)
        : dirs.find((d) => from(d.id) === src && to(d.id) === code),
    }))
    .filter((o) => o.dir)
  function change(route: Route) {
    haptic()
    setError("")
    setRoute(route)
    close()
  }
  function edit(input: string) {
    setInput(input)
    setError("")
  }
  async function applyMax() {
    setBusy("max")
    setError("")
    const fresh = await props.loadReserves()
    const limit = fresh?.maximums[dir.id]
    setBusy(undefined)
    if (!limit && !__DEMO__) {
      setError("Не удалось проверить максимум. Попробуйте ещё раз.")
      return
    }
    edit((limit || dir.max).replace(".", ","))
  }
  async function create() {
    if (!preview.amount || busy) return
    setBusy("create")
    setError("")
    try {
      const row = await api.create(dir.id, preview.amount)
      haptic()
      viewOrder(row)
    } catch (e) {
      haptic("error")
      setError(errorText(e))
      props.refresh()
      void props.loadReserves()
    } finally {
      setBusy(undefined)
    }
  }
  return (
    <>
      {banner}
      <form
        className="panel exchange"
        onSubmit={(e) => {
          e.preventDefault()
          void create()
        }}
      >
        <div className="section-head">
          <h2>Новый обмен</h2>
          <button type="button" className="text-link" onClick={() => show("fees")}>
            <Info size={19} />
            Тарифы
          </button>
        </div>
        <fieldset disabled={!!busy}>
          <div className="block giving">
            <div className="label-row">
              <label htmlFor="amount">Отдаёте</label>
              <span>Мин. {fmt(dir.min)} USDT</span>
            </div>
            <div className="amount-row">
              <label className={"amount " + amountSize(input)} htmlFor="amount">
                <input
                  id="amount"
                  type="text"
                  autoComplete="off"
                  inputMode="decimal"
                  enterKeyHint="done"
                  value={input}
                  maxLength={16}
                  placeholder="0"
                  aria-invalid={!!preview.error}
                  onFocus={(e) => {
                    const field = e.currentTarget
                    field.select()
                    window.setTimeout(() => {
                      if (
                        document.activeElement === field &&
                        (window.visualViewport?.height || innerHeight) < 510
                      )
                        field.scrollIntoView({ block: "center" })
                    }, 300)
                  }}
                  onChange={(e) => edit(e.target.value.replace(/\s/g, ""))}
                  style={{ width: Math.max(1.1, input.length * 0.65 + 0.12) + "em" }}
                />
                <span>USDT</span>
              </label>
              <WalletButton code={src} source click={() => show("source")} />
            </div>
            <div className="quick">
              {["10", "50", "100"].map((n) => (
                <button
                  key={n}
                  type="button"
                  aria-pressed={preview.amount === n}
                  onClick={() => {
                    haptic()
                    edit(n)
                  }}
                >
                  {n}
                </button>
              ))}
              <button type="button" onClick={applyMax} title={"До " + fmt(max) + " USDT"}>
                {busy === "max" ? <Spinner /> : "Макс."}
              </button>
            </div>
          </div>
          <div className="switch-line">
            <button
              className="switch"
              type="button"
              disabled={!reverse}
              aria-label="Поменять кошельки местами"
              onClick={() => {
                if (reverse) {
                  setRotation(rotation + 180)
                  change(reverse.id)
                }
              }}
            >
              <ArrowUpDown
                size={24}
                strokeWidth={2.4}
                style={{ transform: "rotate(" + rotation + "deg)" }}
              />
            </button>
          </div>
          <div className="block receiving">
            <div className="label-row">
              <span>Получаете</span>
            </div>
            <div className="amount-row">
              <div className={"amount " + amountSize(payout)}>
                <output htmlFor="amount" aria-live="polite">
                  {payout}
                </output>
                <span>USDT</span>
              </div>
              <WalletButton code={dst} click={() => show("target")} />
            </div>
          </div>
          <div className="fee-summary">
            <div className="detail">
              <span>Комиссия{preview.rate && " (" + fmt(preview.rate) + "%)"}</span>
              <strong>{preview.service_fee ? fmt(preview.service_fee) + " USDT" : "—"}</strong>
            </div>
            {dir.check !== "0" && (
              <div className="detail">
                <span>Чек CryptoBot ({fmt(dir.check)}%)</span>
                <strong>{preview.check_fee ? fmt(preview.check_fee) + " USDT" : "—"}</strong>
              </div>
            )}
          </div>
          {(error || (preview.error && input)) && <Notice>{error || preview.error}</Notice>}
          <button type="submit" className="primary" disabled={!preview.amount || !!busy}>
            {busy === "create" ? (
              <>
                <Spinner />
                Проверяем резерв
              </>
            ) : (
              <>
                Обменять USDT <ArrowRight size={23} strokeWidth={2.3} />
              </>
            )}
          </button>
        </fieldset>
      </form>
      {(overlay === "source" || overlay === "target") && (
        <Sheet title={source ? "Откуда отправляете?" : "Куда получаете?"} close={close}>
          <div className="list">
            {options.map(({ code, dir: choice }) => (
              <button key={code} className="list-row" onClick={() => change(choice!.id)}>
                <Coin code={code} />
                {wallets[code]}
                {code === (source ? src : dst) && <Check className="end blue" />}
              </button>
            ))}
          </div>
        </Sheet>
      )}
    </>
  )
}

export function Tariffs({ dirs, selected }: { dirs: Direction[]; selected?: Route }) {
  const current = dirs.find((d) => d.id === selected) || dirs[0]
  return (
    <>
      <p className="muted">Комиссия сервиса зависит от суммы и направления обмена.</p>
      <div className="tariffs">
        <div className="tariff caption">
          <span>Направление</span>
          <span>До 50 вкл.</span>
          <span>Свыше 50</span>
        </div>
        {dirs.map((d) => (
          <div className={"tariff " + (d === current ? "chosen" : "")} key={d.id}>
            <span>
              {wallets[from(d.id)]} → {wallets[to(d.id)]}
            </span>
            <b>{fmt(trim(d.low))}%</b>
            <b>{fmt(trim(d.high))}%</b>
          </div>
        ))}
      </div>
      {current && (
        <p className="muted">
          Лимит для {wallets[from(current.id)]} → {wallets[to(current.id)]} от {fmt(current.min)} до{" "}
          {fmt(current.max)} USDT. Максимум зависит от резерва.
        </p>
      )}
      {dirs.some((d) => to(d.id) === "c") && (
        <p className="note">При получении в CryptoBot дополнительно удерживается 3% за чек.</p>
      )}
    </>
  )
}
export function WalletPair({ route }: { route: Route }) {
  const a: Wallet = from(route),
    b: Wallet = to(route)
  return (
    <div className="pair">
      <Coin code={a} />
      {wallets[a]}
      <ArrowRight size={16} />
      <Coin code={b} />
      {wallets[b]}
    </div>
  )
}
