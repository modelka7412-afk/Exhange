import { from, type Direction } from "./types"

const unit = 1_000_000n
const normalized = (s: string) => s.replace(",", ".").trim()
function micros(value: string) {
  const [whole, part = ""] = normalized(value).split(".")
  return BigInt(whole || "0") * unit + BigInt(part.padEnd(6, "0").slice(0, 6))
}
function percent(amount: bigint, value: string) {
  const [whole, part = ""] = value.split(".")
  return (amount * BigInt(whole + part)) / (100n * 10n ** BigInt(part.length))
}
function decimal(n: bigint) {
  return (
    (n / unit).toString() +
    ("." + String(n % unit).padStart(6, "0")).replace(/0+$/, "").replace(/\.$/, "")
  )
}
export function fmt(value: string) {
  const [whole, part] = value.split(".")
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, " ") + (part ? "," + part : "")
}
export const trim = (rate: string) =>
  rate.includes(".") ? rate.replace(/0+$/, "").replace(/\.$/, "") : rate

// Preview only: final terms and payout are calculated in Decimal on the server.
export function quote(dir: Direction, input: string, max: string) {
  const text = normalized(input)
  if (micros(max) < micros(dir.min))
    return { error: "В этом направлении пока недостаточно средств для выплаты." }
  if (!/^(?:\d{1,9}(?:\.\d*)?|\.\d+)$/.test(text)) return { error: "Введите сумму в USDT." }
  const places = (text.split(".")[1] || "").replace(/0+$/, "").length
  if (from(dir.id) === "l" && places > 2)
    return { error: "Для Laveshka можно указать до двух знаков после запятой." }
  if (places > 6) return { error: "Укажите до шести знаков после запятой." }
  const amount = micros(text)
  if (amount < micros(dir.min) || amount > micros(max))
    return { error: `Введите от ${fmt(dir.min)} до ${fmt(max)} USDT.` }
  const rate = trim(amount > 50n * unit ? dir.high : dir.low)
  const service = percent(amount, rate),
    check = percent(amount, dir.check)
  if (service + check >= amount) return { error: "Для этой суммы нет доступного тарифа." }
  return {
    amount: decimal(amount),
    fee: decimal(service + check),
    payout: decimal(amount - service - check),
    check_fee: decimal(check),
    service_fee: decimal(service),
    rate,
  }
}
export const dateTime = (date: string) =>
  new Date(date).toLocaleString("ru-RU", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  })
