import logging
import functools
import requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, ContextTypes
from secret import TOKEN

# --- НАСТРОЙКИ ---
SERVER_URL = 'http://127.0.0.1:5000'

# --- НАСТРОЙКА ЛОГИРОВАНИЯ ---
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)


# --- ДЕКОРАТОР ДЛЯ ПРОВЕРКИ РОЛИ ---
def restrict_to(role_needed):
    """
    Декоратор, который проверяет роль пользователя перед выполнением команды.
    Запрашивает роль у Flask-сервера.
    """

    def decorator(func):
        @functools.wraps(func)
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
            user_id = update.effective_user.id

            # Запрашиваем роль у нашего сервера
            try:
                response = requests.get(f"{SERVER_URL}/get_user_role", params={"user_id": user_id})
                if response.status_code == 200:
                    role = response.json().get('role')
                else:
                    role = 'client'  # По умолчанию
            except Exception as e:
                logger.error(f"Ошибка проверки роли: {e}")
                role = 'client'

            # Проверяем роль
            if role == role_needed:
                return await func(update, context)
            else:
                await update.message.reply_text(
                    f"⛔ У вас недостаточно прав! Эта команда доступна только для роли '{role_needed}'."
                )

        return wrapper

    return decorator


# --- КОМАНДЫ ДЛЯ ПОСЕТИТЕЛЕЙ (КЛИЕНТОВ) ---

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обрабатывает команду /start."""
    user = update.effective_user
    await update.message.reply_text(
        f"Привет, {user.first_name}! Добро пожаловать в наше кафе-мороженое!",
    )

    # Регистрируем пользователя как клиента по умолчанию
    try:
        requests.post(f"{SERVER_URL}/register_user", json={
            "user_id": user.id,
            "username": user.username,
            "role": "client"
        })
    except Exception as e:
        logger.error(f"Ошибка регистрации: {e}")

    await show_menu(update, context)


async def show_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает меню с товарами."""
    try:
        response = requests.get(f"{SERVER_URL}/menu")
        items = response.json()

        keyboard = []
        for item in items:
            button = InlineKeyboardButton(
                text=f"{item['name']} - {item['price']}₽",
                callback_data=f"add_to_cart_{item['id']}"
            )
            keyboard.append([button])

        keyboard.append([InlineKeyboardButton("🛒 Перейти в корзину", callback_data="go_to_cart")])
        reply_markup = InlineKeyboardMarkup(keyboard)

        if update.callback_query:
            query = update.callback_query
            await query.answer()
            await query.edit_message_text(text="Выберите мороженое:", reply_markup=reply_markup)
        else:
            await update.message.reply_text("Выберите мороженое:", reply_markup=reply_markup)

    except Exception as e:
        logger.error(f"Ошибка меню: {e}")
        await update.message.reply_text("Меню временно недоступно.")


async def add_to_cart(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Добавляет товар в корзину."""
    query = update.callback_query
    await query.answer()

    item_id = query.data.split('_')[-1]
    context.user_data.setdefault('cart', {})
    cart = context.user_data['cart']

    cart[item_id] = cart.get(item_id, 0) + 1
    await query.edit_message_text(f"Добавлено в корзину! (Всего: {cart[item_id]})")

    await query.message.delete_reply_markup()
    await query.message.reply_text("⏳", disable_notification=True)
    await query.message.delete()
    await show_menu(update, context)


async def checkout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает содержимое корзины."""
    cart = context.user_data.get('cart')
    if not cart:
        await update.message.reply_text("Ваша корзина пуста.")
        return

    try:
        response = requests.get(f"{SERVER_URL}/menu")
        menu_items = {str(i['id']): i for i in response.json()}

        text = "🍦 **Ваш заказ:**\n\n"
        total = 0
        for item_id, qty in cart.items():
            item = menu_items.get(item_id)
            if item:
                sum_item = item['price'] * qty
                total += sum_item
                text += f"{item['name']} x{qty} = {sum_item}₽\n"

        text += f"\n**Итого:** {total}₽"

        keyboard = [
            [InlineKeyboardButton("✅ Подтвердить заказ", callback_data="confirm_order")],
            [InlineKeyboardButton("🗑 Очистить корзину", callback_data="clear_cart")],
            [InlineKeyboardButton("🔙 Назад в меню", callback_data="back_to_menu")]
        ]

        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

    except Exception as e:
        logger.error(e)
        await update.message.reply_text("Произошла ошибка при оформлении заказа.")





# --- ОФОРМЛЕНИЕ ЗАКАЗА ---
async def confirm_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отправляет заказ на сервер."""
    query = update.callback_query
    await query.answer()

    cart = context.user_data.get('cart')
    if not cart:
        await query.edit_message_text("Корзина пуста!")
        return

    payload = {
        "user_id": update.effective_user.id,
        "items": [{"menu_item_id": int(k), "quantity": v} for k, v in cart.items()]
    }

    try:
        r = requests.post(f"{SERVER_URL}/create_order", json=payload)
        if r.status_code == 201:
            context.user_data['cart'] = {}
            await query.edit_message_text("✅ Заказ оформлен!", reply_markup=None)
        else:
            await query.edit_message_text("❌ Ошибка сервера при оформлении.")
    except Exception as e:
        logger.error(e)
        await query.edit_message_text("❌ Сервер недоступен.")


async def clear_cart(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Очищает корзину."""
    query = update.callback_query
    await query.answer()
    context.user_data['cart'] = {}
    await query.edit_message_text("🗑 Корзина очищена!", reply_markup=None)


async def back_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Возвращает пользователя в меню."""
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("🔙 Возвращаемся в меню...", reply_markup=None)
    await show_menu(update, context)


# --- КОМАНДЫ ДЛЯ ОФИЦИАНТОВ (ЗАЩИЩЕНЫ ДЕКОРАТОРОМ) ---

@restrict_to('staff')
async def list_orders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает список заказов (только для официантов)."""
    try:
        response = requests.get(f"{SERVER_URL}/orders")
        orders = response.json()

        if not orders:
            await update.message.reply_text("📭 Активных заказов нет.")
            return

        text = "📋 **Активные заказы:**\n\n"
        for order in orders:
            text += f"Заказ #{order['id']} | Статус: {order['status']} | Сумма: {order['total_sum']}₽\n"
            for item in order['items']:
                text += f"  - {item['name']} x{item['quantity']} ({item['sum']}₽)\n"
            text += "\n"

        await update.message.reply_text(text)

    except Exception as e:
        logger.error(f"Ошибка получения заказов: {e}")
        await update.message.reply_text("❌ Не удалось получить список заказов.")


# --- ГЛАВНАЯ ФУНКЦИЯ ДЛЯ ЗАПУСКА БОТА ---
def main():
    """Запускает бота и настраивает обработчики."""
    app = ApplicationBuilder().token(TOKEN).build()

    # --- РЕГИСТРАЦИЯ ХЕНДЛЕРОВ (обработчиков событий) ---

    # Общие команды
    app.add_handler(CommandHandler("start", start))

    # Обработчики для кнопок (CallbackQuery) - логика клиента
    app.add_handler(CallbackQueryHandler(add_to_cart, pattern='^add_to_cart_'))
    app.add_handler(CallbackQueryHandler(checkout, pattern='^go_to_cart$'))
    app.add_handler(CallbackQueryHandler(confirm_order, pattern='^confirm_order$'))
    app.add_handler(CallbackQueryHandler(clear_cart, pattern='^clear_cart$'))
    app.add_handler(CallbackQueryHandler(back_to_menu, pattern='^back_to_menu$'))

    # Команды для официантов (с проверкой роли)
    app.add_handler(CommandHandler("orders", list_orders))

    # Запуск бота в режиме опроса (Polling)
    print("Бот запускается...")
    app.run_polling()


if __name__ == '__main__':
    main()