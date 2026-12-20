import { useEffect, useState } from "react"
import {
  ArrowUpRight,
  Check,
  CheckCircle2,
  ChevronRight,
  Clock3,
  History as HistoryIcon,
  RefreshCw,
  TriangleAlert,
} from "lucide-react"
import { api } from "./api"
import { payDemo } from "./demo"
import { WalletPair } from "./Exchange"
import { dateTime, fmt, trim } from "./money"
import { haptic, openExternal } from "./telegram"
import { errorText, from, to, wallets, type Action, type History, type Order } from "./types"
import { CopyValue, Notice, Sheet, Spinner } from "./ui"

const statuses: Record<Order["status"], string> = {
  awaiting_payment: "Проверьте обмен",
  invoice_creating: "Создаём счёт",
  invoice_failed: "Ошибка счёта",
  waiting_payment: "Ожидает оплаты",
  paid: "Оплата принята",
  payout_processing: "Готовим чек",
  payout_pending: "Выплата на проверке",
  completed: "Обмен завершён",
  cancelled: "Заявка отменена",
}
function expired(o: Order) {
  return !!o.expires_at && new Date(o.expires_at).getTime() <= Date.now()
}
function label(o: Order) {
  if (o.status === "waiting_payment" && expired(o)) return "Срок счёта истёк"
  return statuses[o.status] || "Заявка"
}

export function Orders({ view, exchange }: { view: (order: Order) => void; exchange: () => void }) {
  const [history, setHistory] = useState<History>()
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState("")
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    let alive = true
    setError("")
    setBusy(true)
    api
      .history()
      .then((page) => {
        if (alive) setHistory(page)
      })
      .catch((e) => {
        if (alive) setError(errorText(e))
      })
      .finally(() => {
        if (alive) setBusy(false)
      })
    return () => {
      alive = false
    }
  }, [retry])
  async function load(id?: string) {
    if (busy || !history) return
    setBusy(true)
    setError("")
    try {
      if (id) view(await api.order(id))
      else {
        const page = await api.history(history.items[history.items.length - 1].id)
        setHistory({ ...page, items: [...history.items, ...page.items] })
      }
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="panel padded">
      <div className="section-head">
        <h2>История обменов</h2>
        <button
          aria-label="Обновить историю"
          className="circle"
          disabled={busy}
          onClick={() => setRetry(retry + 1)}
        >
          {busy ? <Spinner /> : <RefreshCw size={18} />}
        </button>
      </div>
      {error && <Notice retry={() => setRetry(retry + 1)}>{error}</Notice>}
      {history && !history.items.length && (
        <div className="empty">
          <HistoryIcon size={44} />
          <h3>Пока нет обменов</h3>
          <p>Здесь появятся ваши заявки, счета и чеки.</p>
          <button className="primary" onClick={exchange}>
            Начать обмен
          </button>
        </div>
      )}
      {history?.items.map((o) => (
        <button key={o.id} disabled={busy} className="history-row" onClick={() => load(o.id)}>
          <div className="between">
            <WalletPair route={o.direction} />
            <ChevronRight size={18} />
          </div>
          <div className="between">
            <b>{fmt(o.amount)} USDT</b>
            <small>{dateTime(o.created_at)}</small>
          </div>
          <span className={"status " + o.status}>
            {o.status === "awaiting_payment" ? "Без счёта" : label(o)}
          </span>
        </button>
      ))}
      {history?.more && (
        <button className="secondary" disabled={busy} onClick={() => load()}>
          Ещё обмены
        </button>
      )}
    </section>
  )
}

type Props = { initial: Order; close: () => void; changed: () => void; support: () => void }
export function OrderSheet({ initial, close, changed, support }: Props) {
  const [row, setRow] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [simulated, setSimulated] = useState(false)
  const [, tick] = useState(0)
  const waiting = row.status === "waiting_payment"
  const draft = row.status === "awaiting_payment"
  const done = row.status === "completed"
  const cancelled = row.status === "cancelled"
  const failed = row.status === "invoice_failed" || row.status === "payout_pending"
  const processing =
    row.status === "invoice_creating" || row.status === "payout_processing" || row.status === "paid"
  const dst = wallets[to(row.direction)]
  useEffect(() => {
    if (!waiting || !row.expires_at || expired(row)) return
    const ms = new Date(row.expires_at).getTime() - Date.now()
    const timer = window.setTimeout(() => tick((t) => t + 1), Math.min(ms + 100, 2147483647))
    return () => clearTimeout(timer)
  }, [row, waiting])
  async function act(action: Action | "reload") {
    if (busy) return
    setBusy(true)
    setError("")
    setNotice("")
    setConfirm(false)
    try {
      const updated = action === "reload" ? await api.order(row.id) : await api.act(row.id, action)
      setRow(updated)
      changed()
      if (
        action === "check" &&
        (updated.status === "waiting_payment" || updated.status === "cancelled")
      ) {
        setNotice("Оплата пока не найдена. Если вы уже оплатили счёт, повторите проверку чуть позже.")
      }
      haptic(updated.status === "completed" ? "success" : undefined)
    } catch (e) {
      setError(errorText(e))
      haptic("error")
      try {
        setRow(await api.order(row.id))
      } catch {
        /* Show original action error. */
      }
    } finally {
      setBusy(false)
    }
  }
  function pay() {
    if (__DEMO__) {
      payDemo(row.id)
      setSimulated(true)
      setNotice("Тестовая оплата прошла. Нажмите «Проверить оплату».")
    } else if (row.pay_url && !expired(row)) openExternal(row.pay_url)
  }
  const checkButton = (
    <button className="secondary" disabled={busy} onClick={() => act("check")}>
      <RefreshCw size={18} />
      Проверить оплату
    </button>
  )
  return (
    <Sheet title={confirm ? "Отменить заявку?" : label(row)} close={close}>
      {confirm ? (
        <>
          <p>
            {row.has_invoice
              ? "Внешний счёт может остаться активным. Если вы уже заплатили, вернитесь и проверьте оплату."
              : "Заявка останется в истории. Для обмена понадобится новая заявка."}
          </p>
          <button className="primary" onClick={() => setConfirm(false)}>
            Вернуться к заявке
          </button>
          <button className="plain danger" onClick={() => act("cancel")}>
            Да, отменить
          </button>
        </>
      ) : (
        <>
          {done && (
            <div className="success-icon">
              <CheckCircle2 size={48} />
            </div>
          )}
          <div className="receipt">
            <WalletPair route={row.direction} />
            <div className="detail">
              <span>Отдаёте</span>
              <strong>{fmt(row.amount)} USDT</strong>
            </div>
            {row.service_fee != null && (
              <div className="detail">
                <span>Сервис {row.rate != null && "(" + fmt(trim(row.rate)) + "%)"}</span>
                <strong>{fmt(row.service_fee)} USDT</strong>
              </div>
            )}
            {row.check_fee != null && row.check_fee !== "0" && (
              <div className="detail">
                <span>Чек CryptoBot (3%)</span>
                <strong>{fmt(row.check_fee)} USDT</strong>
              </div>
            )}
            <div className="detail">
              <span>Всего комиссий</span>
              <strong>{fmt(row.fee)} USDT</strong>
            </div>
            <div className="detail total">
              <span>Получаете</span>
              <strong>{fmt(row.payout)} USDT</strong>
            </div>
          </div>
          <div className="detail order-id">
            <span>Заявка</span>
            <CopyValue value={row.id} />
          </div>
          {__DEMO__ && <p className="demo-note">Деморежим · Реальные деньги не используются</p>}
          {busy && (
            <p className="center">
              <Spinner />
              Обновляем заявку…
            </p>
          )}
          {error && <Notice>{error}</Notice>}
          {notice && (
            <p className="note" role="status">
              {notice}
            </p>
          )}
          {draft && (
            <>
              <p className="muted">
                Счёт на {fmt(row.amount)} USDT откроется в {wallets[from(row.direction)]}. После оплаты
                вернитесь для проверки.
              </p>
              <button className="primary" disabled={busy} onClick={() => act("invoice")}>
                Создать счёт
              </button>
            </>
          )}
          {waiting && (
            <>
              {expired(row) ? (
                <p className="note">
                  Не оплачивайте просроченный счёт. Если деньги уже отправлены, проверьте оплату.
                </p>
              ) : (
                <>
                  <p className="muted">
                    Оплатите счёт один раз и вернитесь сюда. Заявку можно найти в истории.
                  </p>
                  {row.expires_at && (
                    <p className="expires">
                      <Clock3 size={15} />
                      Оплатить до {dateTime(row.expires_at)}
                    </p>
                  )}
                  {__DEMO__ || row.pay_url ? (
                    <button className="primary" onClick={pay} disabled={busy || simulated}>
                      {simulated ? (
                        <>
                          <Check size={20} />
                          Оплачено в демо
                        </>
                      ) : (
                        <>
                          Оплатить счёт
                          <ArrowUpRight size={20} />
                        </>
                      )}
                    </button>
                  ) : (
                    <p className="note">
                      Откройте ссылку на оплату в сообщении бота. Если ссылки нет, обратитесь в
                      поддержку.
                    </p>
                  )}
                </>
              )}
              {checkButton}
            </>
          )}
          {done && (
            <>
              {__DEMO__ ? (
                <p className="note">
                  Тестовый чек на {fmt(row.payout)} USDT в {dst} готов. В деморежиме активировать его
                  нельзя.
                </p>
              ) : row.receipt_url ? (
                <button className="primary" onClick={() => openExternal(row.receipt_url!)}>
                  Активировать чек
                  <ArrowUpRight size={20} />
                </button>
              ) : (
                <p className="note">
                  Проверьте сообщение с чеком в чате бота. Если его нет, обратитесь в поддержку.
                </p>
              )}
            </>
          )}
          {failed && (
            <p className="note">
              <TriangleAlert size={18} />{" "}
              {row.status === "payout_pending"
                ? "Оплата подтверждена. Выплату проверит администратор. Не оплачивайте повторно."
                : "Ссылка на оплату не получена. Если вы уже платили, сообщите номер заявки поддержке."}
            </p>
          )}
          {processing && (
            <>
              <p className="muted">
                Операция выполняется. Проверьте статус позже. Не отправляйте деньги повторно.
              </p>
              <button
                className="secondary"
                disabled={busy}
                onClick={() => act(row.status === "paid" ? "check" : "reload")}
              >
                Обновить статус
              </button>
            </>
          )}
          {cancelled && row.has_invoice && (
            <>
              <p className="muted">
                Не оплачивайте этот счёт. Если уже отправили деньги, можно проверить оплату.
              </p>
              {checkButton}
            </>
          )}
          {(draft || waiting) && (
            <button className="plain" disabled={busy} onClick={() => setConfirm(true)}>
              Отменить заявку
            </button>
          )}
          {(!draft || error) && (
            <button className="plain blue" disabled={busy} onClick={support}>
              Поддержка
            </button>
          )}
        </>
      )}
    </Sheet>
  )
}
