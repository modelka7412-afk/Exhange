WALLETS = {
    'c': {'key': 'cryptobot', 'name': 'CryptoBot', 'emoji': '🤖', 'tg_id': '5406612507034948020', 'tg_fb': '☺️'},
    'x': {'key': 'xrocket', 'name': 'xRocket', 'emoji': '🚀', 'tg_id': '5415897719522744378', 'tg_fb': '🚀'},
    'l': {'key': 'lave', 'name': 'Laveshka', 'emoji': '💜', 'tg_id': '5895380966435726703', 'tg_fb': '💜'},
}
CODES = tuple(WALLETS)
KEYS = tuple(w['key'] for w in WALLETS.values())
CODE_BY_KEY = {w['key']: code for code, w in WALLETS.items()}
DIRECTIONS = tuple(f'{a}2{b}' for a in CODES for b in CODES if a != b)


def valid_direction(direction):
    return direction in DIRECTIONS


def split(direction):
    return direction[0], direction[2]


def name(code):
    return WALLETS[code]['name']


def key(code):
    return WALLETS[code]['key']


def icon(code):
    return WALLETS[code]['emoji']


def tg_id(code):
    return WALLETS[code]['tg_id']


def tag(code):
    w = WALLETS[code]
    if w['tg_id']:
        return f'<tg-emoji emoji-id="{w["tg_id"]}">{w["tg_fb"]}</tg-emoji>'
    return w['tg_fb']


def dir_text(direction):
    a, b = split(direction)
    return f'{name(a)} → {name(b)}'


def dir_button(direction):
    a, b = split(direction)
    return f'{icon(a)} {name(a)} → {icon(b)} {name(b)}'


def dir_short(direction):
    a, b = split(direction)
    return f'{tag(a)} → {tag(b)}'


def named(code):
    return f'{tag(code)} {name(code)}'


def dir_tag(direction):
    a, b = split(direction)
    return f'{named(a)} → {named(b)}'
