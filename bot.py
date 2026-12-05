import asyncio, random, time, logging
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
import aiosqlite

BOT_TOKEN = "9125358006:AAHtksMjtBiCUsQ0txoavZ_lHbewAfwHnx4"
DB = "kitkoin.db"
logging.basicConfig(level=logging.INFO)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

ADMIN_LOGIN = "JAKU"
ADMIN_PASS = "JAKU_2010"

user_states = {}

async def init_db():
    async with aiosqlite.connect(DB) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users(
                uid INTEGER PRIMARY KEY,
                name TEXT,
                coins INTEGER DEFAULT 1000,
                last_bonus INTEGER DEFAULT 0,
                is_admin INTEGER DEFAULT 0
            )
        """)
        try:
            await db.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER DEFAULT 0")
        except:
            pass
        await db.execute("""
            CREATE TABLE IF NOT EXISTS accounts(
                login TEXT PRIMARY KEY,
                password TEXT,
                uid INTEGER
            )
        """)
        await db.commit()
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT * FROM accounts WHERE login=?", (ADMIN_LOGIN,))
        if not await cur.fetchone():
            await db.execute("INSERT INTO accounts(login, password, uid) VALUES(?,?,?)", (ADMIN_LOGIN, ADMIN_PASS, 0))
            await db.commit()

async def get_user(uid, name="игрок"):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT coins, is_admin FROM users WHERE uid=?", (uid,))
        row = await cur.fetchone()
        if not row:
            await db.execute("INSERT INTO users(uid,name,coins) VALUES(?,?,1000)", (uid, name))
            await db.commit()
            return 1000, 0
        return row[0], row[1]

async def add_coins(uid, amount):
    async with aiosqlite.connect(DB) as db:
        await db.execute("UPDATE users SET coins=coins+? WHERE uid=?", (amount, uid))
        await db.commit()

def main_menu(uid):
    kb = [
        [InlineKeyboardButton(text="🎰 Рулетка", callback_data="roulette"),
         InlineKeyboardButton(text="📦 Кейсы", callback_data="cases")],
        [InlineKeyboardButton(text="💣 Минное поле", callback_data="mines"),
         InlineKeyboardButton(text="📈 Краш", callback_data="crash")],
        [InlineKeyboardButton(text="🚀 Ракетка", callback_data="rocket")],
        [InlineKeyboardButton(text="💰 Баланс", callback_data="balance"),
         InlineKeyboardButton(text="🎁 Бонус", callback_data="bonus")],
        [InlineKeyboardButton(text="🏆 Топ игроков", callback_data="top")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def admin_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💰 Выдать себе 100к", callback_data="admin_give_self")],
        [InlineKeyboardButton(text="🗑 Обнулить ВСЕМ счета", callback_data="admin_wipe_all")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")],
    ])

@dp.message(Command("start"))
async def cmd_start(msg: Message):
    coins, is_admin = await get_user(msg.from_user.id, msg.from_user.first_name)
    await msg.answer(
        f"🎰 <b>KITKOIN CASINO</b>\n\n"
        f"Привет, <b>{msg.from_user.first_name}</b>!\n"
        f"Твой баланс: <b>{coins}</b> KITKOIN\n\n"
        f"Выбери игру:",
        reply_markup=main_menu(msg.from_user.id),
        parse_mode="HTML"
    )

@dp.message(Command("admin"))
async def cmd_admin(msg: Message):
    args = msg.text.split(maxsplit=2)
    if len(args) < 3:
        await msg.answer("Использование: /admin ЛОГИН ПАРОЛЬ")
        return
    login, password = args[1], args[2]
    
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT uid FROM accounts WHERE login=? AND password=?", (login, password))
        row = await cur.fetchone()
        if row:
            await db.execute("UPDATE users SET is_admin=1 WHERE uid=?", (msg.from_user.id,))
            await db.execute("UPDATE accounts SET uid=? WHERE login=?", (msg.from_user.id, login))
            await db.commit()
            await msg.answer("✅ Админ-панель разблокирована!", reply_markup=admin_menu())
        else:
            await msg.answer("❌ Неверный логин или пароль.")

@dp.message(F.text.regexp(r'^\d+$'))
async def process_bet_amount(msg: Message):
    uid = msg.from_user.id
    if uid not in user_states:
        return
    
    amount = int(msg.text)
    if amount < 10:
        await msg.answer("❌ Минимальная ставка — 10 KITKOIN.")
        return
        
    state = user_states[uid]
    game = state["game"]
    
    coins, _ = await get_user(uid)
    if coins < amount:
        await msg.answer(f"❌ Недостаточно средств. Твой баланс: {coins}.")
        return

    await add_coins(uid, -amount)
    
    if game == "crash":
        await start_crash(msg, uid, amount)
    elif game == "rocket":
        await start_rocket(msg, uid, amount)
    elif game == "mines":
        await start_mines(msg, uid, amount)
    
    if uid in user_states:
        del user_states[uid]

# ====== МИННОЕ ПОЛЕ (20 СЛОТОВ) ======
@dp.callback_query(F.data == "mines")
async def cb_mines(cb: CallbackQuery):
    coins, _ = await get_user(cb.from_user.id)
    user_states[cb.from_user.id] = {"game": "mines"}
    await cb.message.edit_text(
        f"💣 <b>МИННОЕ ПОЛЕ</b>\n\n"
        f"Введи сумму ставки (только цифры):\n"
        f"Баланс: <b>{coins}</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Отмена", callback_data="back")]])
    )
    await cb.answer()

async def start_mines(msg: Message, uid: int, bet: int):
    # 20 слотов, 5 бомб
    bombs = random.sample(range(20), 5)
    user_states[uid] = {"game": "mines_play", "bet": bet, "bombs": bombs, "opened": [], "mult": 1.0}
    await update_mines_ui(msg.chat.id, None, uid)

async def update_mines_ui(chat_id, message_id, uid):
    state = user_states[uid]
    kb = []
    row = []
    for i in range(20):
        if i in state["opened"]:
            row.append(InlineKeyboardButton(text="💎", callback_data="none"))
        else:
            row.append(InlineKeyboardButton(text="⬜", callback_data=f"mine_open_{i}"))
            
        if (i + 1) % 5 == 0:
            kb.append(row)
            row = []
            
    kb.append([InlineKeyboardButton(text=f"💰 Забрать ×{state['mult']:.2f}", callback_data="mine_take")])
    
    text = (
        f"💣 <b>МИННОЕ ПОЛЕ</b>\n\n"
        f"Ставка: <b>{state['bet']}</b>\n"
        f"Безопасно открыто: {len(state['opened'])}/15\n"
        f"Текущий множитель: <b>×{state['mult']:.2f}</b>"
    )
    
    if message_id is None:
        await bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))
    else:
        await bot.edit_message_text(text, chat_id=chat_id, message_id=message_id, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))

@dp.callback_query(F.data.startswith("mine_open_"))
async def cb_mine_open(cb: CallbackQuery):
    uid = cb.from_user.id
    if uid not in user_states or user_states[uid].get("game") != "mines_play":
        await cb.answer("Игра не активна", show_alert=True)
        return
    
    state = user_states[uid]
    idx = int(cb.data.split("_")[-1])
    
    if idx in state["opened"]:
        await cb.answer("Уже открыто", show_alert=True)
        return
        
    if idx in state["bombs"]:
        del user_states[uid]
        await cb.message.edit_text(
            f"💥 <b>БУМ!</b>\n\nТы попал на бомбу и потерял <b>{state['bet']}</b> KITKOIN.",
            parse_mode="HTML",
            reply_markup=main_menu(uid)
        )
        await cb.answer()
        return
        
    state["opened"].append(idx)
    safe_count = len(state["opened"])
    # Шанс на выигрыш уменьшается с каждым ходом. Множитель растет.
    state["mult"] = round(1.0 + (safe_count * 0.15), 2)
    
    await update_mines_ui(cb.message.chat.id, cb.message.message_id, uid)
    await cb.answer()

@dp.callback_query(F.data == "mine_take")
async def cb_mine_take(cb: CallbackQuery):
    uid = cb.from_user.id
    if uid not in user_states or user_states[uid].get("game") != "mines_play":
        await cb.answer("Игра не активна", show_alert=True)
        return
    
    state = user_states[uid]
    win = int(state["bet"] * state["mult"])
    await add_coins(uid, win)
    del user_states[uid]
    
    await cb.message.edit_text(
        f"✅ Ты забрал <b>{win}</b> KITKOIN (×{state['mult']:.2f}).",
        reply_markup=main_menu(uid)
    )
    await cb.answer()


# ====== КРАШ ======
@dp.callback_query(F.data == "crash")
async def cb_crash(cb: CallbackQuery):
    coins, _ = await get_user(cb.from_user.id)
    user_states[cb.from_user.id] = {"game": "crash"}
    await cb.message.edit_text(
        f"📈 <b>КРАШ</b>\n\nВведи сумму ставки (только цифры):\nБаланс: <b>{coins}</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Отмена", callback_data="back")]])
    )
    await cb.answer()

async def start_crash(msg: Message, uid: int, bet: int):
    crash_at = round(random.uniform(1.2, 10.0), 2)
    user_states[uid] = {"game": "crash_play", "bet": bet, "crash_at": crash_at, "mult": 1.0, "active": True}
    
    msg_obj = await msg.answer(
        f"📈 <b>КРАШ</b>\n\nСтавка: <b>{bet}</b>\nМножитель: <b>×1.00</b>\n\nУспей забрать!",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="💰 Забрать ×1.00", callback_data="crash_take")]])
    )
    asyncio.create_task(crash_loop(uid, msg_obj.chat.id, msg_obj.message_id, bet))

async def crash_loop(uid, chat_id, msg_id, bet):
    await asyncio.sleep(2)
    while True:
        if uid not in user_states or user_states[uid].get("game") != "crash_play":
            return
        state = user_states[uid]
        if not state["active"]:
            return
            
        state["mult"] = round(state["mult"] + random.uniform(0.1, 0.4), 2)
        
        if state["mult"] >= state["crash_at"]:
            state["active"] = False
            await bot.edit_message_text(
                chat_id=chat_id, message_id=msg_id,
                text=f"💥 <b>КРАШ на ×{state['crash_at']:.2f}!</b>\n\nТы потерял <b>{bet}</b> KITKOIN.",
                parse_mode="HTML", reply_markup=main_menu(uid)
            )
            del user_states[uid]
            return
            
        try:
            await bot.edit_message_text(
                chat_id=chat_id, message_id=msg_id,
                text=f"📈 <b>КРАШ</b>\n\nСтавка: <b>{bet}</b>\nМножитель: <b>×{state['mult']:.2f}</b>",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"💰 Забрать ×{state['mult']:.2f}", callback_data="crash_take")]])
            )
        except:
            pass
        await asyncio.sleep(1)

@dp.callback_query(F.data == "crash_take")
async def cb_crash_take(cb: CallbackQuery):
    uid = cb.from_user.id
    if uid not in user_states or user_states[uid].get("game") != "crash_play" or not user_states[uid]["active"]:
        await cb.answer("Игра не активна или уже крашнулась", show_alert=True)
        return
    
    state = user_states[uid]
    state["active"] = False
    win = int(state["bet"] * state["mult"])
    await add_coins(uid, win)
    del user_states[uid]
    
    await cb.message.edit_text(
        f"✅ Ты забрал <b>{win}</b> KITKOIN (×{state['mult']:.2f}).",
        reply_markup=main_menu(uid)
    )
    await cb.answer()

# ====== РАКЕТКА ======
@dp.callback_query(F.data == "rocket")
async def cb_rocket(cb: CallbackQuery):
    coins, _ = await get_user(cb.from_user.id)
    user_states[cb.from_user.id] = {"game": "rocket"}
    await cb.message.edit_text(
        f"🚀 <b>РАКЕТКА</b>\n\nВведи сумму ставки (только цифры):\nБаланс: <b>{coins}</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Отмена", callback_data="back")]])
    )
    await cb.answer()

async def start_rocket(msg: Message, uid: int, bet: int):
    explode_at = round(random.uniform(1.2, 6.0), 2)
    user_states[uid] = {"game": "rocket_play", "bet": bet, "explode_at": explode_at, "mult": 1.0, "active": True}
    
    msg_obj = await msg.answer(
        f"🚀 <b>РАКЕТКА</b>\n\nСтавка: <b>{bet}</b>\nВысота: <b>×1.00</b>\n\nУспей катапультироваться!",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🪂 Катапульта ×1.00", callback_data="rocket_take")]])
    )
    asyncio.create_task(rocket_loop(uid, msg_obj.chat.id, msg_obj.message_id, bet))

async def rocket_loop(uid, chat_id, msg_id, bet):
    await asyncio.sleep(1.5)
    while True:
        if uid not in user_states or user_states[uid].get("game") != "rocket_play":
            return
        state = user_states[uid]
        if not state["active"]:
            return
            
        state["mult"] = round(state["mult"] + random.uniform(0.1, 0.3), 2)
        
        if state["mult"] >= state["explode_at"]:
            state["active"] = False
            await bot.edit_message_text(
                chat_id=chat_id, message_id=msg_id,
                text=f"💥 <b>Ракета взорвалась на ×{state['explode_at']:.2f}!</b>\n\nТы потерял <b>{bet}</b> KITKOIN.",
                parse_mode="HTML", reply_markup=main_menu(uid)
            )
            del user_states[uid]
            return
            
        try:
            await bot.edit_message_text(
                chat_id=chat_id, message_id=msg_id,
                text=f"🚀 <b>РАКЕТКА</b>\n\nСтавка: <b>{bet}</b>\nВысота: <b>×{state['mult']:.2f}</b>",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"🪂 Катапульта ×{state['mult']:.2f}", callback_data="rocket_take")]])
            )
        except:
            pass
        await asyncio.sleep(0.8)

@dp.callback_query(F.data == "rocket_take")
async def cb_rocket_take(cb: CallbackQuery):
    uid = cb.from_user.id
    if uid not in user_states or user_states[uid].get("game") != "rocket_play" or not user_states[uid]["active"]:
        await cb.answer("Игра не активна или уже взорвалась", show_alert=True)
        return
    
    state = user_states[uid]
    state["active"] = False
    win = int(state["bet"] * state["mult"])
    await add_coins(uid, win)
    del user_states[uid]
    
    await cb.message.edit_text(
        f"✅ Ты катапультировался с <b>{win}</b> KITKOIN (×{state['mult']:.2f}).",
        reply_markup=main_menu(uid)
    )
    await cb.answer()


# ====== БАЛАНС / БОНУС / ТОП ======
@dp.callback_query(F.data == "balance")
async def cb_balance(cb: CallbackQuery):
    coins, _ = await get_user(cb.from_user.id)
    await cb.message.edit_text(
        f"💰 Баланс: <b>{coins}</b> KITKOIN",
        parse_mode="HTML", reply_markup=main_menu(cb.from_user.id)
    )
    await cb.answer()

@dp.callback_query(F.data == "bonus")
async def cb_bonus(cb: CallbackQuery):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT last_bonus FROM users WHERE uid=?", (cb.from_user.id,))
        row = await cur.fetchone()
        last = row[0] if row else 0
        now = int(time.time())
        if now - last < 86400:
            left = 86400 - (now - last)
            h, m = left//3600, (left%3600)//60
            await cb.answer(f"⏳ Бонус через {h}ч {m}м", show_alert=True)
            return
        bonus = random.randint(200, 800)
        await db.execute("UPDATE users SET coins=coins+?, last_bonus=? WHERE uid=?", (bonus, now, cb.from_user.id))
        await db.commit()
    coins, _ = await get_user(cb.from_user.id)
    await cb.message.edit_text(
        f"🎁 Бонус: <b>+{bonus}</b> KITKOIN\n💰 Баланс: <b>{coins}</b>",
        parse_mode="HTML", reply_markup=main_menu(cb.from_user.id)
    )
    await cb.answer()

@dp.callback_query(F.data == "top")
async def cb_top(cb: CallbackQuery):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT name, coins FROM users ORDER BY coins DESC LIMIT 10")
        rows = await cur.fetchall()
    
    text = "🏆 <b>ТОП 10 ИГРОКОВ</b>\n\n"
    if not rows:
        text += "Пока пусто."
    else:
        for i, row in enumerate(rows, 1):
            name = row[0] if row[0] else "Игрок"
            text += f"{i}. {name} — <b>{row[1]}</b> KITKOIN\n"
    
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=main_menu(cb.from_user.id))
    await cb.answer()

# ====== АДМИН CALLBACKS ======
@dp.callback_query(F.data == "admin_give_self")
async def cb_admin_give(cb: CallbackQuery):
    _, is_admin = await get_user(cb.from_user.id)
    if not is_admin:
        await cb.answer("⛔️ Нет доступа", show_alert=True)
        return
    await add_coins(cb.from_user.id, 100000)
    coins, _ = await get_user(cb.from_user.id)
    await cb.message.edit_text(f"💰 Выдано 100,000!\nНовый баланс: <b>{coins}</b>", parse_mode="HTML", reply_markup=admin_menu())
    await cb.answer()

@dp.callback_query(F.data == "admin_wipe_all")
async def cb_admin_wipe(cb: CallbackQuery):
    _, is_admin = await get_user(cb.from_user.id)
    if not is_admin:
        await cb.answer("⛔️ Нет доступа", show_alert=True)
        return
    async with aiosqlite.connect(DB) as db:
        await db.execute("UPDATE users SET coins=0")
        await db.commit()
    await cb.message.edit_text("🗑 Все счета обнулены.", reply_markup=admin_menu())
    await cb.answer()

# ====== РУЛЕТКА / КЕЙСЫ ======
ROULETTE = [
    (0, "🟢", 14), (1, "🔴", 7), (2, "⚫", 2), (3, "🔴", 7),
    (4, "⚫", 2), (5, "🔴", 7), (6, "⚫", 2), (7, "🔴", 7),
    (8, "⚫", 2), (9, "🔴", 7), (10, "⚫", 2), (11, "🔴", 7),
]

@dp.callback_query(F.data == "roulette")
async def cb_roulette(cb: CallbackQuery):
    coins, _ = await get_user(cb.from_user.id)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔴 Красное ×2", callback_data="roul_red"),
         InlineKeyboardButton(text="⚫ Чёрное ×2", callback_data="roul_black")],
        [InlineKeyboardButton(text="🟢 Зеро ×14", callback_data="roul_green")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")],
    ])
    await cb.message.edit_text(
        f"🎰 <b>РУЛЕТКА</b>\n\nСтавка: <b>100</b> KITKOIN\nБаланс: <b>{coins}</b>\n\nВыбери цвет:",
        parse_mode="HTML", reply_markup=kb
    )
    await cb.answer()

async def spin_roulette(cb: CallbackQuery, choice: str):
    bet = 100
    coins, _ = await get_user(cb.from_user.id)
    if coins < bet:
        await cb.answer("❌ Недостаточно KITKOIN", show_alert=True)
        return
    await add_coins(cb.from_user.id, -bet)
    for _ in range(3):
        win_num, color, _ = random.choice(ROULETTE)
        await cb.message.edit_text(f"🎰 Крутим... <b>{color} {win_num}</b>", parse_mode="HTML")
        await asyncio.sleep(0.4)
    win_num, color, _ = random.choice(ROULETTE)
    payout = 0
    if choice == "red" and color == "🔴": payout = bet*2
    elif choice == "black" and color == "⚫": payout = bet*2
    elif choice == "green" and color == "🟢": payout = bet*14
    if payout:
        await add_coins(cb.from_user.id, payout)
        text = f"🎉 Выпало <b>{color} {win_num}</b>\n💰 Выигрыш: <b>+{payout}</b>"
    else:
        text = f"😔 Выпало <b>{color} {win_num}</b>\n💸 Проигрыш: <b>-{bet}</b>"
    coins, _ = await get_user(cb.from_user.id)
    await cb.message.edit_text(text + f"\n\n💰 Баланс: <b>{coins}</b>", parse_mode="HTML", reply_markup=main_menu(cb.from_user.id))
    await cb.answer()

@dp.callback_query(F.data == "roul_red")
async def r_red(cb): await spin_roulette(cb, "red")

@dp.callback_query(F.data == "roul_black")
async def r_black(cb): await spin_roulette(cb, "black")

@dp.callback_query(F.data == "roul_green")
async def r_green(cb): await spin_roulette(cb, "green")

CASES = {
    "bronze": {"name": "🥉 Бронзовый", "price": 500, "prizes": [(100, 40), (300, 30), (700, 20), (1500, 8), (5000, 2)]},
    "silver": {"name": "🥈 Серебряный", "price": 2000, "prizes": [(500, 35), (1500, 30), (3000, 20), (8000, 12), (20000, 3)]},
    "gold":   {"name": "🥇 Золотой", "price": 10000, "prizes": [(2000, 30), (5000, 25), (12000, 25), (30000, 15), (100000, 5)]},
}

def pick_prize(prizes):
    total = sum(w for _, w in prizes)
    r = random.uniform(0, total)
    acc = 0
    for val, w in prizes:
        acc += w
        if r <= acc: return val
    return prizes[-1][0]

@dp.callback_query(F.data == "cases")
async def cb_cases(cb: CallbackQuery):
    coins, _ = await get_user(cb.from_user.id)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🥉 Бронза · {CASES['bronze']['price']}", callback_data="case_bronze")],
        [InlineKeyboardButton(text=f"🥈 Серебро · {CASES['silver']['price']}", callback_data="case_silver")],
        [InlineKeyboardButton(text=f"🥇 Золото · {CASES['gold']['price']}", callback_data="case_gold")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")],
    ])
    await cb.message.edit_text(f"📦 <b>КЕЙСЫ</b>\n\nБаланс: <b>{coins}</b>\n\nВыбери кейс:", parse_mode="HTML", reply_markup=kb)
    await cb.answer()

async def open_case(cb: CallbackQuery, key: str):
    case = CASES[key]
    coins, _ = await get_user(cb.from_user.id)
    if coins < case["price"]:
        await cb.answer("❌ Недостаточно KITKOIN", show_alert=True)
        return
    await add_coins(cb.from_user.id, -case["price"])
    for _ in range(3):
        preview = random.choice(case["prizes"])[0]
        await cb.message.edit_text(f"{case['name']} кейс\n🎲 Крутим... <b>{preview}</b>", parse_mode="HTML")
        await asyncio.sleep(0.35)
    prize = pick_prize(case["prizes"])
    await add_coins(cb.from_user.id, prize)
    coins, _ = await get_user(cb.from_user.id)
    await cb.message.edit_text(f"{case['name']} кейс\n\n🎉 Выпало: <b>{prize}</b>\n💰 Баланс: <b>{coins}</b>", parse_mode="HTML", reply_markup=main_menu(cb.from_user.id))
    await cb.answer()

@dp.callback_query(F.data == "case_bronze")
async def c_b(cb): await open_case(cb, "bronze")

@dp.callback_query(F.data == "case_silver")
async def c_s(cb): await open_case(cb, "silver")

@dp.callback_query(F.data == "case_gold")
async def c_g(cb): await open_case(cb, "gold")

@dp.callback_query(F.data == "back")
async def cb_back(cb: CallbackQuery):
    coins, _ = await get_user(cb.from_user.id)
    if cb.from_user.id in user_states:
        del user_states[cb.from_user.id]
    await cb.message.edit_text(f"🎰 <b>KITKOIN CASINO</b>\n\nБаланс: <b>{coins}</b>\n\nВыбери игру:", parse_mode="HTML", reply_markup=main_menu(cb.from_user.id))
    await cb.answer()

async def main():
    await init_db()
    print("[*] Бот запущен (V3)")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
    # ====== ХАК ДЛЯ RENDER ======
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

def run_dummy_server():
    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(('0.0.0.0', port), BaseHTTPRequestHandler)
    server.serve_forever()

if __name__ == "__main__":
    import threading
    threading.Thread(target=run_dummy_server, daemon=True).start()
    asyncio.run(main())
    
