import { codes, type Api, type Direction, type Order } from "./types"
import { quote } from "./money"

// Bundled exclusively in the standalone demo. This module has no network calls.
const paid = new Set<string>()
export function payDemo(id: string) {
  paid.add(id)
}
export function demoApi(): Api {
  const directions: Direction[] = codes.flatMap((a) =>
    codes
      .filter((b) => b !== a)
      .map((b) => ({
        id: `${a}2${b}` as const,
        min: "1",
        max: "1000",
        low: "3",
        high: "2",
        check: b === "c" ? "3" : "0",
      })),
  )
  const orders: Order[] = []
  const now = () => new Date().toISOString()
  const get = (id: string) => orders.find((row) => row.id === id)!
  return {
    async me() {
      const completed = orders.filter((row) => row.status === "completed")
      return {
        directions,
        support: "",
        user: {
          id: "123456789",
          name: "Демо-профиль",
          username: null,
          count: completed.length,
          volume: String(+completed.reduce((n, row) => n + Number(row.amount), 0).toFixed(6)),
        },
      }
    },
    async reserves() {
      return { balances: { c: "8321.75", x: "2645.8", l: "1250" }, maximums: {}, asOf: now() }
    },
    async history() {
      return { items: [...orders], more: false }
    },
    async order(id) {
      return { ...get(id) }
    },
    async create(route, amount) {
      const dir = directions.find((d) => d.id === route)!
      const q = quote(dir, amount, dir.max)
      if (!q.amount) throw new Error(q.error)
      const row: Order = {
        ...q,
        id: "demo-" + String(orders.length + 1).padStart(5, "0"),
        direction: route,
        created_at: now(),
        updated_at: now(),
        expires_at: null,
        has_invoice: false,
        status: "awaiting_payment",
      }
      orders.unshift(row)
      return { ...row }
    },
    async act(id, action) {
      const row = get(id)
      if (action === "invoice" && row.status === "awaiting_payment") {
        row.status = "waiting_payment"
        row.expires_at = new Date(Date.now() + 3600000).toISOString()
        row.has_invoice = true
      }
      if (action === "check" && paid.has(id)) row.status = "completed"
      if (action === "cancel" && ["awaiting_payment", "waiting_payment"].includes(row.status))
        row.status = "cancelled"
      row.updated_at = now()
      return { ...row }
    },
  }
}
