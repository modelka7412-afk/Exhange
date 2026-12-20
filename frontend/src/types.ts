export const wallets = { c: "CryptoBot", x: "xRocket", l: "Laveshka" }
export type Wallet = keyof typeof wallets
export const codes = Object.keys(wallets) as Wallet[]
export type Route = `${Wallet}2${Wallet}`
export const from = (r: Route) => r[0] as Wallet
export const to = (r: Route) => r[2] as Wallet
export type Direction = {
  id: Route
  min: string
  max: string
  low: string
  high: string
  check: string
}
export type Account = {
  user: { id: string; name: string; username: string | null; count: number; volume: string }
  support: string
  directions: Direction[]
}
export type Reserves = {
  balances: Record<Wallet, string | null>
  maximums: Partial<Record<Route, string>>
  asOf: string
}
export type Order = {
  id: string
  direction: Route
  amount: string
  payout: string
  fee: string
  rate: string | null
  check_fee: string | null
  service_fee: string | null
  has_invoice: boolean
  status:
    | "awaiting_payment"
    | "invoice_creating"
    | "invoice_failed"
    | "waiting_payment"
    | "paid"
    | "payout_processing"
    | "payout_pending"
    | "completed"
    | "cancelled"
  pay_url?: string | null
  receipt_url?: string | null
  created_at: string
  updated_at: string
  expires_at: string | null
}
export type History = { items: Order[]; more: boolean }
export type Action = "check" | "invoice" | "cancel"
export interface Api {
  me(): Promise<Account>
  reserves(): Promise<Reserves>
  history(before?: string): Promise<History>
  order(id: string): Promise<Order>
  create(direction: Route, amount: string): Promise<Order>
  act(id: string, action: Action): Promise<Order>
}
export type Tab = "exchange" | "reserves" | "history" | "profile"
export type Overlay = "fees" | "help" | "support" | "source" | "target" | "order"
export const errorText = (err: unknown) =>
  err instanceof Error ? err.message : "Не удалось загрузить данные."
