import json
import os
import telebot
from telebot import types

TOKEN = os.getenv("BOT_TOKEN", "ВАШ_ТОКЕН_БОТА")
TASKS_FILE = "tasks.json"

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")

# Зберігаємо стан очікування тексту нової задачі по user_id
waiting_for_task: set[int] = set()


def load_tasks(user_id: int) -> list[dict]:
    if not os.path.exists(TASKS_FILE):
        return []
    with open(TASKS_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get(str(user_id), [])


def save_tasks(user_id: int, tasks: list[dict]) -> None:
    data = {}
    if os.path.exists(TASKS_FILE):
        with open(TASKS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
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

    return markup


def format_menu_text(tasks: list[dict]) -> str:
    if not tasks:
        return (
            "📋 <b>Меню задач</b>\n\n"
            "Задач поки немає. Натисніть <b>«➕ Додати задачу»</b>, щоб створити першу."
        )
    done_count = sum(1 for t in tasks if t.get("done"))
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


@bot.message_handler(commands=["start"])
def cmd_start(message: types.Message) -> None:
    waiting_for_task.discard(message.from_user.id)
    send_tasks_menu(message.chat.id, message.from_user.id)


@bot.callback_query_handler(func=lambda call: call.data.startswith("toggle:"))
def cb_toggle_task(call: types.CallbackQuery) -> None:
    user_id = call.from_user.id
    idx = int(call.data.split(":", maxsplit=1)[1])
    tasks = load_tasks(user_id)

    if 0 <= idx < len(tasks):
        tasks[idx]["done"] = not tasks[idx].get("done", False)
        save_tasks(user_id, tasks)

    bot.edit_message_text(
        format_menu_text(tasks),
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        reply_markup=build_tasks_menu(tasks),
    )
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda call: call.data == "add")
def cb_add_task(call: types.CallbackQuery) -> None:
    waiting_for_task.add(call.from_user.id)
    bot.send_message(call.message.chat.id, "Введіть текст нової задачі:")
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda call: call.data == "clear_done")
def cb_clear_done(call: types.CallbackQuery) -> None:
    user_id = call.from_user.id
    tasks = [t for t in load_tasks(user_id) if not t.get("done")]
    save_tasks(user_id, tasks)

    bot.edit_message_text(
        format_menu_text(tasks),
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        reply_markup=build_tasks_menu(tasks),
    )
    bot.answer_callback_query(call.id, "Виконані задачі видалено")


@bot.message_handler(func=lambda message: message.from_user.id in waiting_for_task)
def process_new_task(message: types.Message) -> None:
    user_id = message.from_user.id
    title = (message.text or "").strip()

    if not title:
        bot.send_message(message.chat.id, "Текст задачі не може бути порожнім. Спробуйте ще раз:")
        return
    tasks = load_tasks(user_id)
    tasks.append({"title": title, "done": False})
    save_tasks(user_id, tasks)
    waiting_for_task.discard(user_id)

    send_tasks_menu(message.chat.id, user_id)


if name == "main":
    print("Бот запущений...")
    bot.infinity_polling(skip_pending=True)