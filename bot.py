import ast
import html
import json
import operator
import os
import random
import sys
import time
import telebot
from telebot import types
from telebot.apihelper import ApiTelegramException
from dotenv import load_dotenv
from google import genai
from google.genai import types as genai_types

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not TOKEN:
    print("❌ ПОМИЛКА: Не знайдено BOT_TOKEN у файлі .env!")
    sys.exit(1)
if not GEMINI_API_KEY:
    print("❌ ПОМИЛКА: Не знайдено GEMINI_API_KEY у файлі .env!")
    sys.exit(1)

TASKS_FILE = "tasks.json"
bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
ai_client = genai.Client(api_key=GEMINI_API_KEY)
user_states: dict[int, str] = {}

SAFE_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def safe_calculate(expr: str) -> float | int:
    expr = expr.replace(",", ".").replace("^", "**").strip()
    if len(expr) > 200:
        raise ValueError("Вираз занадто довгий.")

    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in SAFE_OPERATORS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 1000:
                raise ValueError("Занадто великий степінь.")
            return SAFE_OPERATORS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in SAFE_OPERATORS:
            return SAFE_OPERATORS[type(node.op)](_eval(node.operand))
        raise ValueError("Непідтримувана операція у виразі.")

    tree = ast.parse(expr, mode="eval")
    result = _eval(tree)
    if isinstance(result, float) and result.is_integer():
        return int(result)
    return round(result, 10) if isinstance(result, float) else result


def solve_math_with_ai(problem_text: str) -> str:
    system_instruction = (
        "Ти — досвідчений репетитор з математики. Розв'яжи задачу або рівняння українською мовою. "
        "Обов'язково розпиши розв'язання по кроках (Крок 1, Крок 2...), пояснюючи кожну дію. "
        "У кінці чітко виділи фінальну відповідь. "
        "Не використовуй Markdown (** або ##) і LaTeX ($ або \\frac). "
        "Використовуй юнікод-символи (×, ÷, √, ², ³, π, ≤, ≥, ≠) "
        "та ТІЛЬКИ HTML-теги Telegram: <b>жирний</b>, <i>курсив</i> або <code>код</code>. "
        "Уникай символів < та > у формулах, щоб не зламати HTML."
    )

    models_to_try = [
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash",
        "gemini-2.5-flash-lite",
    ]

    last_error = None
    for model_name in models_to_try:
        for _ in range(2):
            try:
                response = ai_client.models.generate_content(
                    model=model_name,
                    contents=problem_text,
                    config=genai_types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        temperature=0.2,
                    ),
                )
                if response.text:
                    return response.text
            except Exception as e:
                last_error = e
                err_str = str(e)
                if "503" in err_str or "UNAVAILABLE" in err_str or "429" in err_str:
                    time.sleep(2)
                    continue
                if "404" in err_str or "NOT_FOUND" in err_str:
                    break
                raise

    raise RuntimeError(f"Сервери AI тимчасово перевантажені. Спробуйте через хвилину. ({last_error})")


def load_tasks(user_id: int) -> list[dict]:
    if not os.path.exists(TASKS_FILE):
        return []
    try:
        with open(TASKS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get(str(user_id), [])
    except json.JSONDecodeError:
        return []


def save_tasks(user_id: int, tasks: list[dict]) -> None:
    data = {}
    if os.path.exists(TASKS_FILE):
        try:
            with open(TASKS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError:
            data = {}
    data[str(user_id)] = tasks
    with open(TASKS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def build_tasks_menu(tasks: list[dict]) -> types.InlineKeyboardMarkup:
    markup = types.InlineKeyboardMarkup()
    for idx, task in enumerate(tasks):
        status = "✅" if task.get("done") else "⬜"
        text = task.get("title", "Без назви")
        markup.add(
            types.InlineKeyboardButton(
                text=f"{status} {text}",
                callback_data=f"toggle:{idx}",
            )
        )
    markup.row(
        types.InlineKeyboardButton(text="➕ Додати задачу", callback_data="add"),
        types.InlineKeyboardButton(text="🗑 Прибрати виконані", callback_data="clear_done"),
    )
    markup.row(
        types.InlineKeyboardButton(text="🧮 Калькулятор", callback_data="calc"),
        types.InlineKeyboardButton(text="🧠 Розв'язати задачу (AI)", callback_data="solve"),
    )
    markup.row(
        types.InlineKeyboardButton(text="🎮 Міні-ігри", callback_data="games_menu"),
    )
    return markup


def build_games_menu() -> types.InlineKeyboardMarkup:
    markup = types.InlineKeyboardMarkup()
    markup.row(
        types.InlineKeyboardButton(text="🪙 Підкинути монетку", callback_data="game_coin"),
        types.InlineKeyboardButton(text="🎰 Покрутити казино", callback_data="game_casino"),
    )
    markup.row(
        types.InlineKeyboardButton(text="🎲 Кинути кубик", callback_data="game_dice"),
        types.InlineKeyboardButton(text="🎯 Дартс", callback_data="game_darts"),
    )
    markup.row(
        types.InlineKeyboardButton(text="⬅️ Назад до меню", callback_data="back_main"),
    )
    return markup


def format_menu_text(tasks: list[dict]) -> str:
    if not tasks:
        return (
            "📋 <b>Меню задач</b>\n\n"
            "Задач поки немає. Натисніть <b>«➕ Додати задачу»</b>, щоб створити першу."
        )
    done_count = 0
    for t in tasks:
        if t.get("done"):
            done_count += 1
    return (
        f"📋 <b>Меню задач</b> (виконано: {done_count}/{len(tasks)})\n\n"
        "Натисніть на задачу, щоб змінити її статус:"
    )


def send_tasks_menu(chat_id: int, user_id: int) -> None:
    tasks = load_tasks(user_id)
    bot.send_message(
        chat_id,
        format_menu_text(tasks),
        reply_markup=build_tasks_menu(tasks),
    )


def play_coin_flip(chat_id: int) -> None:
    msg = bot.send_message(chat_id, "🪙 Підкидаю монетку...")
    time.sleep(0.7)
    try:
        bot.edit_message_text(
            text="🔄 Монетка крутиться в повітрі...",
            chat_id=chat_id,
            message_id=msg.message_id,
        )
    except ApiTelegramException:
        pass
    time.sleep(0.8)

    result = random.choice(["🦅 <b>ОРЕЛ!</b>", "🪙 <b>РЕШКА!</b>"])
    try:
        bot.edit_message_text(
            text=f"Результат кидка: {result}",
            chat_id=chat_id,
            message_id=msg.message_id,
            reply_markup=build_games_menu(),
        )
    except ApiTelegramException:
        bot.send_message(chat_id, f"Результат кидка: {result}", reply_markup=build_games_menu())


def play_casino(chat_id: int) -> None:
    dice_msg = bot.send_dice(chat_id, emoji="🎰")
    value = dice_msg.dice.value
    time.sleep(2.2)

    if value == 64:
        res_text = "🔥 <b>МЕГА-ДЖЕКПОТ 777!</b> Ви зірвали головний куш!"
    elif value in (1, 22, 43):
        res_text = "🎉 <b>ВИГРАШ!</b> Випали три однакові символи!"
    else:
        res_text = "😔 <b>Цього разу не пощастило.</b> Спробуйте ще!"

    bot.send_message(chat_id, res_text, reply_markup=build_games_menu())


def play_dice(chat_id: int) -> None:
    dice_msg = bot.send_dice(chat_id, emoji="🎲")
    value = dice_msg.dice.value
    time.sleep(3.2)
    bot.send_message(chat_id, f"🎲 На кубику випало число: <b>{value}</b>", reply_markup=build_games_menu())


def play_darts(chat_id: int) -> None:
    dice_msg = bot.send_dice(chat_id, emoji="🎯")
    value = dice_msg.dice.value
    time.sleep(2.8)
    if value == 6:
        text = "🎯 <b>В ЯБЛУЧКО!</b> Ідеальне влучання в центр!"
    elif value == 1:
        text = "💨 <b>Мимо!</b> Дротик пролетів повз мішень."
    else:
        text = f"🎯 Дротик влучив у мішень (очок: <b>{value}/6</b>)!"
    bot.send_message(chat_id, text, reply_markup=build_games_menu())


def handle_solve_request(chat_id: int, user_id: int, problem_text: str) -> None:
    wait_msg = bot.send_message(chat_id, "⏳ Аналізую умову та розв'язую по кроках...")
    try:
        solution = solve_math_with_ai(problem_text)
        bot.delete_message(chat_id, wait_msg.message_id)

        for i in range(0, len(solution), 4000):
            chunk = solution[i : i + 4000]
            try:
                bot.send_message(chat_id, chunk)
            except ApiTelegramException:
                bot.send_message(chat_id, html.escape(chunk))

        send_tasks_menu(chat_id, user_id)
    except Exception as e:
        bot.edit_message_text(
            text=f"❌ Помилка під час звернення до AI: <code>{html.escape(str(e))}</code>",
            chat_id=chat_id,
            message_id=wait_msg.message_id,
        )


@bot.message_handler(commands=["start"])
def cmd_start(message: types.Message) -> None:
    user_states.pop(message.from_user.id, None)
    send_tasks_menu(message.chat.id, message.from_user.id)


@bot.message_handler(commands=["coin"])
def cmd_coin(message: types.Message) -> None:
    play_coin_flip(message.chat.id)


@bot.message_handler(commands=["casino"])
def cmd_casino(message: types.Message) -> None:
    play_casino(message.chat.id)


@bot.message_handler(commands=["calc"])
def cmd_calc(message: types.Message) -> None:
    user_id = message.from_user.id
    parts = (message.text or "").split(maxsplit=1)

    if len(parts) > 1 and parts[1].strip():
        expr = parts[1].strip()
        try:
            res = safe_calculate(expr)
            bot.send_message(message.chat.id, f"🧮 <code>{html.escape(expr)}</code> = <b>{res}</b>")
        except ZeroDivisionError:
            bot.send_message(message.chat.id, "❌ Помилка: ділення на нуль.")
        except Exception:
            bot.send_message(
                message.chat.id,
                "❌ Не вдалося обчислити. Приклад: <code>/calc (12 + 8) * 3</code>",
            )
        return

    user_states[user_id] = "calc"
    bot.send_message(
        message.chat.id,
        "🧮 Введіть математичний приклад (наприклад: <code>(120 + 35) / 5</code>):",
    )


@bot.message_handler(commands=["solve"])
def cmd_solve(message: types.Message) -> None:
    user_id = message.from_user.id
    parts = (message.text or "").split(maxsplit=1)

    if len(parts) > 1 and parts[1].strip():
        user_states.pop(user_id, None)
        handle_solve_request(message.chat.id, user_id, parts[1].strip())
        return

    user_states[user_id] = "solve"
    bot.send_message(
        message.chat.id,
        "🧠 Надішліть умову текстової задачі або рівняння:",
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("toggle:"))
def cb_toggle_task(call: types.CallbackQuery) -> None:
    user_id = call.from_user.id
    idx = int(call.data.split(":", maxsplit=1)[1])
    tasks = load_tasks(user_id)

    if 0 <= idx < len(tasks):
        tasks[idx]["done"] = not tasks[idx].get("done", False)
        save_tasks(user_id, tasks)

    try:
        bot.edit_message_text(
            text=format_menu_text(tasks),
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            reply_markup=build_tasks_menu(tasks),
        )
    except ApiTelegramException:
        pass
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda call: call.data == "add")
def cb_add_task(call: types.CallbackQuery) -> None:
    user_states[call.from_user.id] = "add_task"
    bot.send_message(call.message.chat.id, "Введіть текст нової задачі:")
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda call: call.data == "calc")
def cb_calc(call: types.CallbackQuery) -> None:
    user_states[call.from_user.id] = "calc"
    bot.send_message(
        call.message.chat.id,
        "🧮 Введіть математичний приклад (наприклад: <code>25 * 4 - 10</code>):",
    )
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda call: call.data == "solve")
def cb_solve(call: types.CallbackQuery) -> None:
    user_states[call.from_user.id] = "solve"
    bot.send_message(
        call.message.chat.id,
        "🧠 Надішліть умову текстової задачі або рівняння:",
    )
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda call: call.data == "clear_done")
def cb_clear_done(call: types.CallbackQuery) -> None:
    user_id = call.from_user.id
    tasks = [t for t in load_tasks(user_id) if not t.get("done")]
    save_tasks(user_id, tasks)

    try:
        bot.edit_message_text(
            text=format_menu_text(tasks),
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            reply_markup=build_tasks_menu(tasks),
        )
    except ApiTelegramException:
        pass
    bot.answer_callback_query(call.id, "Виконані задачі видалено")


@bot.callback_query_handler(func=lambda call: call.data == "games_menu")
def cb_games_menu(call: types.CallbackQuery) -> None:
    try:
        bot.edit_message_text(
            text="🎮 <b>Міні-ігри</b>\n\nОберіть гру, щоб трохи відпочити від задач:",
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            reply_markup=build_games_menu(),
        )
    except ApiTelegramException:
        bot.send_message(
            call.message.chat.id,
            "🎮 <b>Міні-ігри</b>\n\nОберіть гру:",
            reply_markup=build_games_menu(),
        )
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda call: call.data == "back_main")
def cb_back_main(call: types.CallbackQuery) -> None:
    tasks = load_tasks(call.from_user.id)
    try:
        bot.edit_message_text(
            text=format_menu_text(tasks),
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            reply_markup=build_tasks_menu(tasks),
        )
    except ApiTelegramException:
        send_tasks_menu(call.message.chat.id, call.from_user.id)
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda call: call.data == "game_coin")
def cb_game_coin(call: types.CallbackQuery) -> None:
    bot.answer_callback_query(call.id)
    play_coin_flip(call.message.chat.id)


@bot.callback_query_handler(func=lambda call: call.data == "game_casino")
def cb_game_casino(call: types.CallbackQuery) -> None:
    bot.answer_callback_query(call.id)
    play_casino(call.message.chat.id)


@bot.callback_query_handler(func=lambda call: call.data == "game_dice")
def cb_game_dice(call: types.CallbackQuery) -> None:
    bot.answer_callback_query(call.id)
    play_dice(call.message.chat.id)


@bot.callback_query_handler(func=lambda call: call.data == "game_darts")
def cb_game_darts(call: types.CallbackQuery) -> None:
    bot.answer_callback_query(call.id)
    play_darts(call.message.chat.id)


@bot.message_handler(func=lambda message: message.from_user.id in user_states)
def process_user_input(message: types.Message) -> None:
    user_id = message.from_user.id
    state = user_states.get(user_id)
    text = (message.text or "").strip()

    if not text:
        bot.send_message(message.chat.id, "Повідомлення не може бути порожнім. Спробуйте ще раз:")
        return

    if state == "add_task":
        tasks = load_tasks(user_id)
        tasks.append({"title": text, "done": False})
        save_tasks(user_id, tasks)
        user_states.pop(user_id, None)
        send_tasks_menu(message.chat.id, user_id)

    elif state == "calc":
        try:
            res = safe_calculate(text)
            user_states.pop(user_id, None)
            bot.send_message(message.chat.id, f"🧮 <code>{html.escape(text)}</code> = <b>{res}</b>")
            send_tasks_menu(message.chat.id, user_id)
        except ZeroDivisionError:
            bot.send_message(message.chat.id, "❌ Ділення на нуль неможливе. Введіть інший вираз:")
        except Exception:
            bot.send_message(
                message.chat.id,
                "❌ Некоректний вираз. Використовуйте числа та знаки <code>+ - * / ^ ( )</code>:",
            )

    elif state == "solve":
        user_states.pop(user_id, None)
        handle_solve_request(message.chat.id, user_id, text)


if __name__ == "__main__":
    print("🔄 Підключаюсь до Telegram...")
    try:
        me = bot.get_me()
        print(f"✅ Бот @{me.username} успішно запущений та слухає повідомлення!")
        bot.remove_webhook()
        time.sleep(1)
        bot.infinity_polling(skip_pending=True)
    except Exception as e:
        print(f"❌ ПОМИЛКА ПРИ ЗАПУСКУ: {e}")
        time.sleep(5)