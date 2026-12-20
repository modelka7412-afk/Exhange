from aiogram.fsm.state import State, StatesGroup


class Forms(StatesGroup):
    amount = State()
    fee_under = State()
    fee_over = State()
    min_limit = State()
    max_limit = State()
    treasury_currency = State()
    treasury_amount = State()
    broadcast = State()
