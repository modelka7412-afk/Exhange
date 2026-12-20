# Настройки бота и Mini App. Заполните значения и перезапустите main.py.
# Строки указывайте в кавычках, числовые ID — в квадратных скобках.
# Не публикуйте заполненный файл и не отправляйте его в Telegram.

# Telegram
BOT_TOKEN = "9069898780:AAFTbgylreEfKqZUJRz9MWBfPcGr6QrLvgU"
ADMIN_IDS = [8670267062]
SUPPORT_USERNAME = "@pilot_nascar"      # Например, "@pilot_nascar"

# Mini App
MINI_APP_URL = "https://exhange-production.up.railway.app"          # Например, "https://exchange.example.org/" без пути
                           # Если оставить пустым, будет работать только бот.

# CryptoBot
CRYPTOBOT_TOKEN = "656292:AASfiqXDDjBUDy1H2yuXkWLB8rerbTXXwHx"
CRYPTOBOT_API_URL = "https://pay.crypt.bot/api"

# xRocket
XROCKET_TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJhcHBJZCI6IjMwNTQ1NiIsImp0aSI6ImFwcDozMDU0NTY6ZGVmYzI3ODYtZjhkYS00MTFhLThjYmYtMmZkNTM2Y2I1N2RiIiwiaWF0IjoxNzk3Nzg3NDIwfQ.rOSScXTD-xj1o25V7zjGzXX2_QbNJiZZBrPBpdYN904"
XROCKET_API_URL = "https://pay.api.xrocket.exchange/api/v1"       # Базовый URL вашего API xRocket

# Laveshka
LAVE_API_KEY = "LAVE-1311-1qwHwhWhywvrVLo599bdUVoNSD0U2PUd"
LAVE_API_URL = "https://api.laveshka.io/merchant/v1"

# Начальные комиссии в процентах и лимиты в USDT для новой базы.
# Для существующей базы меняйте значения через админ-панель бота.
FEE_UNDER_OR_EQUAL_50 = 3
FEE_OVER_50 = 2
MIN_EXCHANGE_AMOUNT = 1
MAX_EXCHANGE_AMOUNT = 1000
INVOICE_EXPIRE_SECONDS = 3600

# Файлы и сервер
DATABASE_PATH = "bot.db"
PHOTO_PATH = ""            # Необязательное фото для главного меню бота
WEBAPP_HOST = "127.0.0.1"
WEBAPP_PORT = 8000
WEBAPP_AUTH_TTL = 3600
LINK_ENCRYPTION_KEY = ""   # Постоянный ключ Fernet для ссылок. Подробнее в README.md
