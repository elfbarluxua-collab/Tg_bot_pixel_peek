import asyncio
import json
import os
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

TOKEN = os.getenv("BOT_TOKEN", "ВАШ_ТОКЕН_БОТА")
TASKS_FILE = "tasks.json"

router = Router()


class TaskStates(StatesGroup):
    waiting_for_task_text = State()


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


def build_tasks_menu(tasks: list[dict]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    for idx, task in enumerate(tasks):
        status = "✅" if task.get("done") else "⬜"
        text = task.get("title", "Без назви")
        rows.append([
            InlineKeyboardButton(
                text=f"{status} {text}",
                callback_data=f"toggle:{idx}",
            )
        ])

    rows.append([
        InlineKeyboardButton(text="➕ Додати задачу", callback_data="add"),
        InlineKeyboardButton(text="🗑 Прибрати виконані", callback_data="clear_done"),
    ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def format_menu_text(tasks: list[dict]) -> str:
    if not tasks:
        return "📋 <b>Меню задач</b>\n\nЗадач поки немає. Натисніть <b>«➕ Додати задачу»</b>, щоб створити першу."
    done_count = sum(1 for t in tasks if t.get("done"))
    return f"📋 <b>Меню задач</b> (виконано: {done_count}/{len(tasks)})\n\nНатисніть на задачу, щоб змінити її статус:"


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    tasks = load_tasks(message.from_user.id)
    await message.answer(
        format_menu_text(tasks),
        reply_markup=build_tasks_menu(tasks),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("toggle:"))
async def cb_toggle_task(callback: CallbackQuery) -> None:
    idx = int(callback.data.split(":", maxsplit=1)[1])
    tasks = load_tasks(callback.from_user.id)

    if 0 <= idx < len(tasks):
        tasks[idx]["done"] = not tasks[idx].get("done", False)
        save_tasks(callback.from_user.id, tasks)

    await callback.message.edit_text(
        format_menu_text(tasks),
        reply_markup=build_tasks_menu(tasks),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "add")
async def cb_add_task(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(TaskStates.waiting_for_task_text)
    await callback.message.answer("Введіть текст нової задачі:")
    await callback.answer()


@router.message(TaskStates.waiting_for_task_text)
async def process_new_task(message: Message, state: FSMContext) -> None:
    title = (message.text or "").strip()
    if not title:
        await message.answer("Текст задачі не може бути порожнім. Спробуйте ще раз:")
        return

    tasks = load_tasks(message.from_user.id)
    tasks.append({"title": title, "done": False})
    save_tasks(message.from_user.id, tasks)
    await state.clear()

    await message.answer(
        format_menu_text(tasks),
        reply_markup=build_tasks_menu(tasks),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "clear_done")
async def cb_clear_done(callback: CallbackQuery) -> None:
    tasks = [t for t in load_tasks(callback.from_user.id) if not t.get("done")]
    save_tasks(callback.from_user.id, tasks)
    await callback.message.edit_text(
        format_menu_text(tasks),
        reply_markup=build_tasks_menu(tasks),
        parse_mode="HTML",
    )
    await callback.answer("Виконані задачі видалено")


async def main() -> None:
    bot = Bot(token=TOKEN)
    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(bot)


if name == "main":
    asyncio.run(main())