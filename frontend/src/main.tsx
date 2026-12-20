import { useCallback, useEffect, useRef, useState } from "react"
import { createRoot } from "react-dom/client"
import {
  ArrowUpRight,
  ChevronRight,
  Headset,
  History,
  Info,
  MessageCircleQuestion,
  RefreshCw,
  Snowflake,
  UserRound,
} from "lucide-react"
import { api, LoginError } from "./api"
import { Exchange, Tariffs } from "./Exchange"
import { fmt } from "./money"
import { OrderSheet, Orders } from "./Orders"
import { haptic, openExternal, startTelegram, tg } from "./telegram"
import {
  codes,
  errorText,
  wallets,
  type Account,
  type Order,
  type Overlay,
  type Reserves,
  type Route,
  type Tab,
} from "./types"
import { Brand, Coin, CopyValue, Notice, ReserveIcon, Sheet, Spinner } from "./ui"
import "./style.css"

const tabs = [
  { key: "exchange", title: "Обмен", Icon: Brand },
  { key: "reserves", title: "Резервы", Icon: ReserveIcon },
  { key: "history", title: "История", Icon: History },
  { key: "profile", title: "Профиль", Icon: UserRound },
] as const

function Background() {
  return (
    <div className="backdrop" aria-hidden>
      {Array.from({ length: 17 }, (_, i) => (
        <Snowflake
          key={i}
          size={7 + ((i * 7) % 11)}
          strokeWidth={1.7}
          style={{
            left: ((i * 37 + 73) % 100) + "%",
            animationDelay: -(i * 7 + 6) + "s",
            animationDuration: 19 + (i % 8) + "s",
          }}
        />
      ))}
    </div>
  )
}

function Help() {
  return (
    <ol className="steps">
      <li>
        <b>Выберите кошельки</b>
        <p>Укажите, откуда отправляете USDT и где хотите получить чек.</p>
      </li>
      <li>
        <b>Проверьте сумму</b>
        <p>Введите сумму обмена. Комиссию и итоговую выплату увидите до создания счёта.</p>
      </li>
      <li>
        <b>Оплатите счёт один раз</b>
        <p>Нажмите «Создать счёт», затем «Оплатить счёт». Подтвердите платёж в выбранном сервисе.</p>
      </li>
      <li>
        <b>Получите чек</b>
        <p>
          Вернитесь в Mini App и нажмите «Проверить оплату». Активируйте чек в истории обменов или в
          чате с ботом.
        </p>
      </li>
    </ol>
  )
}
function Profile({ account, show }: { account: Account; show: (o: Overlay) => void }) {
  const u = account.user
  return (
    <section className="panel padded">
      <h2>Профиль</h2>
      <div className="identity">
        <div className="avatar">{u.name.slice(0, 1).toUpperCase()}</div>
        <div>
          <h3>{u.name}</h3>
          {u.username && <small>@{u.username}</small>}
        </div>
      </div>
      <div className="stats">
        <div className="detail">
          <span>Telegram ID</span>
          <CopyValue value={u.id} />
        </div>
        <div className="detail">
          <span>Успешных обменов</span>
          <b>{u.count}</b>
        </div>
        <div className="detail">
          <span>Оборот</span>
          <b>{fmt(u.volume)} USDT</b>
        </div>
      </div>
      <div className="list">
        <button className="list-row" onClick={() => show("fees")}>
          <Info />
          Тарифы
          <ChevronRight className="end" />
        </button>
        <button className="list-row" onClick={() => show("help")}>
          <MessageCircleQuestion />
          Как это работает
          <ChevronRight className="end" />
        </button>
        <button className="list-row" onClick={() => show("support")}>
          <Headset />
          Поддержка
          <ChevronRight className="end" />
        </button>
      </div>
    </section>
  )
}
function ReservePage({
  data,
  loading,
  reload,
  error,
}: {
  data?: Reserves
  loading: boolean
  reload: () => void
  error: string
}) {
  return (
    <section className="panel padded">
      <div className="section-head">
        <h2>Резервы</h2>
        <button disabled={loading} className="text-link" onClick={reload}>
          <RefreshCw className={loading ? "spin" : ""} size={17} />
          Обновить
        </button>
      </div>
      <p className="muted">Доступно для выплаты в каждом кошельке.</p>
      {error && <Notice retry={reload}>{error}</Notice>}
      <div className="list">
        {codes.map((code) => {
          const balance = data?.balances[code]
          return (
            <div className="list-row balance" key={code}>
              <Coin code={code} />
              {wallets[code]}
              <strong className="end">
                {balance != null ? fmt(balance) + " USDT" : loading ? "…" : "Нет данных"}
              </strong>
            </div>
          )
        })}
      </div>
      {data && (
        <p className="caption">
          Обновлено в {new Date(data.asOf).toLocaleTimeString("ru-RU")}
          {__DEMO__ ? " · Демо" : ""}
        </p>
      )}
      {data && codes.some((c) => data.balances[c] === null) && (
        <p className="note">Часть сервисов не ответила. Обновите данные чуть позже.</p>
      )}
    </section>
  )
}

function App() {
  const [account, setAccount] = useState<Account>()
  const [authError, setAuthError] = useState(false)
  const [failure, setFailure] = useState("")
  const [tab, setTab] = useState<Tab>("exchange")
  const [overlay, show] = useState<Overlay>()
  const [route, setRoute] = useState<Route>()
  const [input, setInput] = useState("100")
  const [order, setOrder] = useState<Order>()
  const [revision, bump] = useState(0)
  const [balances, setBalances] = useState<Reserves>()
  const [fetching, setFetching] = useState(false)
  const [balanceError, setBalanceError] = useState("")
  const pending = useRef<Promise<Reserves | undefined> | null>(null)

  const refresh = useCallback(async () => {
    try {
      setAccount(await api.me())
      setFailure("")
    } catch (e) {
      if (e instanceof LoginError) setAuthError(true)
      setFailure(errorText(e))
    }
  }, [])
  const loadReserves = useCallback(() => {
    if (pending.current) return pending.current
    setFetching(true)
    setBalanceError("")
    pending.current = api
      .reserves()
      .then((data) => {
        setBalances(data)
        return data
      })
      .catch((e) => {
        setBalanceError(errorText(e))
        return undefined
      })
      .finally(() => {
        pending.current = null
        setFetching(false)
      })
    return pending.current
  }, [])
  const close = useCallback(() => show(undefined), [])
  const navigate = useCallback(
    (to: Tab) => {
      haptic()
      close()
      setTab(to)
      if (to === "reserves") void loadReserves()
      if (to === "profile" || to === "exchange") void refresh()
      window.scrollTo(0, 0)
    },
    [close, loadReserves, refresh],
  )
  const viewOrder = (row: Order) => {
    setOrder(row)
    show("order")
  }
  useEffect(() => {
    const expired = () => setAuthError(true)
    window.addEventListener("session-expired", expired)
    void refresh()
    return () => window.removeEventListener("session-expired", expired)
  }, [refresh])
  useEffect(() => {
    if (!tg?.isVersionAtLeast("6.1")) return
    const button = tg.BackButton
    const back = () => (overlay ? close() : navigate("exchange"))
    if (overlay || tab !== "exchange") button.show()
    else button.hide()
    button.onClick(back)
    return () => button.offClick(back)
  }, [overlay, tab, close, navigate])
  useEffect(() => {
    const focus = () => {
      if (document.visibilityState === "visible" && !overlay && tab === "exchange") void refresh()
    }
    document.addEventListener("visibilitychange", focus)
    return () => document.removeEventListener("visibilitychange", focus)
  }, [refresh, overlay, tab])

  const header = (
    <header>
      <h1>
        <Brand />
        USDT Exchange
      </h1>
      {__DEMO__ && <span className="demo">Демо</span>}
      {account && !authError && (
        <button className="support circle" aria-label="Поддержка" onClick={() => show("support")}>
          <Headset size={23} />
        </button>
      )}
    </header>
  )
  if (authError || !account)
    return (
      <>
        {header}
        <div className="panel padded login">
          <div className="login-art" />
          {authError ? (
            <>
              <h2>Вход через Telegram</h2>
              <p>Откройте личный чат с ботом, отправьте /start и нажмите «Открыть Mini App».</p>
              {tg?.initData && (
                <button className="primary" onClick={() => tg?.close()}>
                  Вернуться в чат
                </button>
              )}
            </>
          ) : failure ? (
            <Notice retry={refresh}>{failure}</Notice>
          ) : (
            <p className="center">
              <Spinner />
              Загружаем данные…
            </p>
          )}
        </div>
      </>
    )

  return (
    <>
      {header}
      <main key={tab}>
        {failure && <Notice retry={refresh}>{failure}</Notice>}
        {tab === "exchange" && (
          <Exchange
            dirs={account.directions}
            selected={route}
            setRoute={setRoute}
            refresh={refresh}
            input={input}
            setInput={setInput}
            reserves={balances}
            loadReserves={loadReserves}
            close={close}
            show={show}
            overlay={overlay}
            showReserves={() => navigate("reserves")}
            viewOrder={viewOrder}
          />
        )}
        {tab === "reserves" && (
          <ReservePage data={balances} error={balanceError} loading={fetching} reload={loadReserves} />
        )}
        {tab === "profile" && <Profile account={account} show={show} />}
        {tab === "history" && (
          <Orders key={revision} view={viewOrder} exchange={() => navigate("exchange")} />
        )}
      </main>
      <nav aria-label="Разделы">
        <div>
          {tabs.map(({ key, title, Icon }) => (
            <button
              key={key}
              aria-current={tab === key ? "page" : undefined}
              onClick={() => navigate(key)}
            >
              <Icon size={25} />
              {title}
            </button>
          ))}
        </div>
      </nav>
      {overlay === "help" && (
        <Sheet title="Как это работает" close={close}>
          <Help />
          <button className="primary" onClick={close}>
            Понятно
          </button>
        </Sheet>
      )}
      {overlay === "fees" && (
        <Sheet title="Тарифы" close={close}>
          <Tariffs dirs={account.directions} selected={route} />
        </Sheet>
      )}
      {overlay === "support" && (
        <Sheet title="Поддержка" close={close}>
          <p className="muted">
            Если вопрос связан с платежом, скопируйте номер заявки из истории и укажите его в сообщении.
            Не отправляйте чек или пароли.
          </p>
          {__DEMO__ ? (
            <p className="note">В рабочей версии здесь откроется чат поддержки в Telegram.</p>
          ) : (
            <button
              className="primary"
              onClick={() => openExternal("https://t.me/" + encodeURIComponent(account.support))}
            >
              Написать @{account.support}
              <ArrowUpRight size={20} />
            </button>
          )}
        </Sheet>
      )}
      {overlay === "order" && order && (
        <OrderSheet
          initial={order}
          close={close}
          support={() => show("support")}
          changed={() => {
            bump((n) => n + 1)
            void refresh()
          }}
        />
      )}
    </>
  )
}

startTelegram()
createRoot(document.getElementById("root")!).render(
  <>
    <Background />
    <div className="shell">
      <App />
    </div>
  </>,
)
