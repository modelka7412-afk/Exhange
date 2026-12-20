import { tg } from "./telegram"
import type { Api } from "./types"
import { demoApi } from "./demo"

export class LoginError extends Error {}

async function request<T>(path: string, data?: unknown): Promise<T> {
  if (!tg?.initData)
    throw new LoginError("Для входа нужна кнопка «Открыть Mini App» в личном чате с ботом.")
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), 90000)
  try {
    const res = await fetch("/api/" + path, {
      method: data ? "POST" : "GET",
      cache: "no-store",
      redirect: "error",
      headers: { Authorization: "tma " + tg.initData, "Content-Type": "application/json" },
      signal: controller.signal,
      body: data ? JSON.stringify(data) : undefined,
    })
    const result = await res.json().catch(() => null)
    if (res.status === 401) {
      window.dispatchEvent(new Event("session-expired"))
      throw new LoginError("Сеанс истёк. Откройте Mini App заново из чата с ботом.")
    }
    if (!res.ok || !result)
      throw new Error(result?.error || "Не удалось получить ответ сервера. Проверьте историю обменов.")
    return result
  } catch (e) {
    if (e instanceof TypeError || controller.signal.aborted)
      throw new Error(
        "Связь прервалась. Проверьте статус заявки в истории, прежде чем повторять обмен.",
      )
    throw e
  } finally {
    clearTimeout(timeout)
  }
}

export const api: Api = __DEMO__
  ? demoApi()
  : {
      me: () => request("me"),
      reserves: () => request("reserves"),
      history: (before) => request("orders" + (before ? "?before=" + encodeURIComponent(before) : "")),
      order: (id) => request("orders/" + id),
      create: (direction, amount) => request("orders", { direction, amount }),
      act: (id, action) => request("orders/" + id + "/" + action, {}),
    }
