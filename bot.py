import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, ContextTypes
import requests
import json
from secret import TOKEN


# --- НАСТРОЙКИ, токен возьмем из отдельного файла---

# Адрес вашего Flask-сервера.  http://127.0.0.1:5000
SERVER_URL = 'http://localhost:5000'

# --- НАСТРОЙКА ЛОГИРОВАНИЯ ---
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)


# --- КОМАНДА /START ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обрабатывает команду /start. Приветствует пользователя и регистрирует его."""
    user = update.effective_user
    await update.message.reply_text(
        f"Привет, {user.first_name}! Добро пожаловать в наше кафе-мороженое!",
    )

    # Регистрируем пользователя на сервере (чтобы он появился в базе данных)
    try:
        requests.post(f"{SERVER_URL}/register_user", json={
            "user_id": user.id,
            "username": user.username,
            "role": "client"
        })
    except Exception as e:
        logger.error(f"Ошибка регистрации пользователя: {e}")

    # Показываем меню
    await show_menu(update, context)


# --- ПОКАЗ МЕНЮ ---
async def show_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Запрашивает меню у сервера и создает Inline-клавиатуру."""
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

        # Добавляем кнопку для перехода в корзину
        keyboard.append([InlineKeyboardButton("🛒 Перейти в корзину", callback_data="go_to_cart")])

        reply_markup = InlineKeyboardMarkup(keyboard)

        if update.callback_query:
            query = update.callback_query
            await query.answer()
            await query.edit_message_text(text="Выберите мороженое:", reply_markup=reply_markup)
        else:
            await update.message.reply_text("Выберите мороженое:", reply_markup=reply_markup)

    except Exception as e:
        logger.error(f"Ошибка получения меню: {e}")
        await update.message.reply_text("К сожалению, меню сейчас недоступно.")


# --- ЛОГИКА КОРЗИНЫ ---
async def add_to_cart(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Добавляет товар в корзину пользователя."""
    query = update.callback_query
    await query.answer()

    item_id = query.data.split('_')[-1]

    if 'cart' not in context.user_data:
        context.user_data['cart'] = {}

    cart = context.user_data['cart']

    if item_id in cart:
        cart[item_id] += 1
        await query.edit_message_text(text=f"Товар добавлен в корзину! (Кол-во: {cart[item_id]})")
    else:
        cart[item_id] = 1
        await query.edit_message_text(text="Товар добавлен в корзину!")

    # Небольшая задержка и возврат в меню
    await query.message.delete_reply_markup()
    await query.message.reply_text("⏳", disable_notification=True)
    await query.message.delete()
    await show_menu(update, context)


# --- ОФОРМЛЕНИЕ ЗАКАЗА ---
async def checkout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает содержимое корзины."""
    if 'cart' not in context.user_data or not context.user_data['cart']:
        await update.message.reply_text("Ваша корзина пуста.")
        return

    cart = context.user_data['cart']

    try:
        response = requests.get(f"{SERVER_URL}/menu")
        menu_items = {str(item['id']): item for item in response.json()}

        order_text = "🍦 **Ваш заказ:**\n\n"
        total_sum = 0
        for item_id, quantity in cart.items():
            item = menu_items.get(item_id)
            if item:
                item_sum = item['price'] * quantity
                total_sum += item_sum
                order_text += f"{item['name']} x{quantity} = {item_sum}₽\n"

        order_text += f"\n**Итого:** {total_sum}₽"

        keyboard = [
            [InlineKeyboardButton("✅ Подтвердить заказ", callback_data="confirm_order")],
            [InlineKeyboardButton("🗑 Очистить корзину", callback_data="clear_cart")],
            [InlineKeyboardButton("🔙 Назад в меню", callback_data="back_to_menu")]
        ]

        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(order_text, reply_markup=reply_markup, parse_mode="Markdown")

    except Exception as e:
        logger.error(f"Ошибка при оформлении заказа: {e}")
        await update.message.reply_text("Произошла ошибка при оформлении заказа.")


# --- ПОДТВЕРЖДЕНИЕ ЗАКАЗА ---
async def confirm_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отправляет заказ на сервер."""
    query = update.callback_query
    await query.answer()

    user_id = update.effective_user.id
    cart = context.user_data.get('cart', {})

    if not cart:
        await query.edit_message_text("Корзина пуста!")
        return

    items_payload = [
        {"menu_item_id": int(item_id), "quantity": quantity}
        for item_id, quantity in cart.items()
    ]

    payload = {
        "user_id": user_id,
        "items": items_payload
    }

    try:
        response = requests.post(f"{SERVER_URL}/create_order", json=payload)

        if response.status_code == 201:
            order_id = response.json().get('order_id')
            context.user_data['cart'] = {}
            await query.edit_message_text(
                f"✅ Заказ №{order_id} успешно оформлен!",
                reply_markup=None
            )
        else:
            await query.edit_message_text("❌ Ошибка при оформлении заказа на сервере.")

    except Exception as e:
        logger.error(f"Ошибка отправки заказа: {e}")
        await query.edit_message_text("❌ Сервер недоступен. Попробуйте позже.")


# --- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ---
async def clear_cart(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    context.user_data['cart'] = {}
    await query.edit_message_text("🗑 Корзина очищена!", reply_markup=None)


async def back_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(text="Возвращаемся в меню...", reply_markup=None)
    await show_menu(update, context)


# --- ГЛАВНАЯ ФУНКЦИЯ ДЛЯ ЗАПУСКА БОТА ---
def main():
    app = ApplicationBuilder().token(TOKEN).build()

    # --- РЕГИСТРАЦИЯ ХЕНДЛЕРОВ (обработчиков событий) ---
    app.add_handler(CommandHandler("start", start))

    # Обработчики для кнопок (CallbackQuery)
    app.add_handler(CallbackQueryHandler(add_to_cart, pattern='^add_to_cart_'))  # Кнопки товаров
    app.add_handler(CallbackQueryHandler(checkout, pattern='^go_to_cart$'))  # Кнопка "Корзина"
    app.add_handler(CallbackQueryHandler(confirm_order, pattern='^confirm_order$'))  # Подтвердить заказ

    app.add_handler(CallbackQueryHandler(clear_cart, pattern='^clear_cart$'))  # Очистить корзину
    app.add_handler(CallbackQueryHandler(back_to_menu, pattern='^back_to_menu$'))  # Назад в меню

    # Запуск бота в режиме опроса (Polling)
    app.run_polling()


if __name__ == '__main__':
    main()