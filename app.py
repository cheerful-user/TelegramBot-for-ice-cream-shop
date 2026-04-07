from flask import Flask, jsonify, request, render_template
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from config import Config
import requests

# 1. Создаем объект db БЕЗ привязки к приложению
db = SQLAlchemy()
migrate = Migrate()


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    # 2. Инициализируем db и migrate
    db.init_app(app)
    migrate.init_app(app, db)

    # Импортируем модели здесь, чтобы избежать циклического импорта
    from models import User, Menu, Order, OrderItem

    # --- НОВЫЙ ЭНДПОИНТ: Получение роли пользователя ---
    @app.route('/get_user_role')
    def get_user_role():
        """Возвращает роль пользователя по user_id для бота."""
        user_id = request.args.get('user_id')
        if not user_id:
            return jsonify({"error": "user_id is required"}), 400

        user = User.query.filter_by(user_id=user_id).first()
        if user:
            return jsonify({"role": user.role})
        else:
            return jsonify({"role": "client"})

    # --- API Эндпоинты для Бота (Клиенты) ---
    @app.route('/menu')
    def get_menu():
        """Возвращает список товаров для отображения в боте."""
        items = Menu.query.all()
        menu_list = [{"id": item.id, "name": item.name, "price": item.price} for item in items]
        return jsonify(menu_list)

    @app.route('/register_user', methods=['POST'])
    def register_user():
        """Регистрирует пользователя Telegram в базе данных."""
        data = request.get_json()
        if not data or 'user_id' not in data:
            return jsonify({"error": "Invalid data"}), 400

        user = User.query.filter_by(user_id=data['user_id']).first()
        if not user:
            new_user = User(
                user_id=data['user_id'],
                username=data.get('username'),
                role='client'
            )
            db.session.add(new_user)
            db.session.commit()
        return jsonify({"status": "ok"})

    @app.route('/create_order', methods=['POST'])
    def create_order():
        """Создает новый заказ."""
        data = request.get_json()

        if not data or 'user_id' not in data or 'items' not in data:
            return jsonify({"error": "Invalid data"}), 400

        telegram_user_id = data['user_id']
        items_data = data['items']

        user = User.query.filter_by(user_id=telegram_user_id).first()
        if not user:
            return jsonify({"error": "User not found"}), 404

        new_order = Order(user=user, status='Новый')

        for item_info in items_data:
            order_item = OrderItem(
                menu_item_id=item_info['menu_item_id'],
                quantity=item_info.get('quantity', 1)
            )
            new_order.items.append(order_item)

        db.session.add(new_order)
        db.session.commit()

        return jsonify({"status": "ok", "order_id": new_order.id}), 201

    # --- API Эндпоинты для Официанта ---
    @app.route('/orders')
    def get_orders():
        """Возвращает список активных заказов."""
        orders = Order.query.filter(Order.status != 'Выдан').all()

        orders_list = []
        for order in orders:
            items_list = []
            total_sum = 0
            for item in order.items:
                menu_item = Menu.query.get(item.menu_item_id)
                if menu_item:
                    item_total = menu_item.price * item.quantity
                    total_sum += item_total
                    items_list.append({
                        "name": menu_item.name,
                        "quantity": item.quantity,
                        "price": menu_item.price,
                        "sum": item_total
                    })

            orders_list.append({
                "id": order.id,
                "client": order.user.username if order.user else "Unknown",
                "status": order.status,
                "items": items_list,
                "total_sum": total_sum,
                "created_at": order.created_at.strftime("%H:%M %d.%m.%Y")
            })

        return jsonify(orders_list)

    @app.route('/update_order_status/<int:order_id>', methods=['POST'])
    def update_order_status(order_id):
        """Меняет статус заказа на 'Выдан'."""
        order = Order.query.get(order_id)

        if not order:
            return jsonify({"error": "Order not found"}), 404

        if order.status == 'Выдан':
            return jsonify({"error": "Order is already completed"}), 400

        order.status = 'Выдан'
        db.session.commit()

        return jsonify({"status": "ok", "message": f"Заказ #{order_id} выдан!"}), 200

    # --- API Эндпоинты для Директора (Админка) ---
    @app.route('/add_menu_item', methods=['POST'])
    def add_menu_item():
        """Добавляет новый товар в меню."""
        name = request.form.get('name')
        price = request.form.get('price')
        description = request.form.get('description')

        if not name or not price:
            return jsonify({"error": "Name and price are required"}), 400

        try:
            price = float(price)
        except ValueError:
            return jsonify({"error": "Price must be a number"}), 400

        new_item = Menu(name=name, price=price, description=description)

        db.session.add(new_item)
        db.session.commit()  # Фикс: коммит был здесь

        return jsonify({"status": "ok", "message": f"Товар '{name}' добавлен", "id": new_item.id}), 201

    @app.route('/delete_menu_item/<int:item_id>', methods=['POST'])
    def delete_menu_item(item_id):
        """Удаляет товар из меню."""
        item = Menu.query.get(item_id)

        if not item:
            return jsonify({"error": "Item not found"}), 404

        db.session.delete(item)
        db.session.commit()

        return jsonify({"status": "ok", "message": f"Товар {item.name} удален"}), 200

    # --- АДМИНСКАЯ ПАНЕЛЬ: МАРШРУТЫ ДЛЯ ОТОБРАЖЕНИЯ СТРАНИЦ ---

    @app.route('/admin/menu')
    def admin_menu_page():
        """Отображает страницу управления меню для директора."""
        try:
            response = requests.get(f"{request.host_url.rstrip('/')}/menu")
            items = response.json()
        except Exception as e:
            items = []

        return render_template('admin_menu.html', items=items)

    @app.route('/admin/orders')
    def admin_orders_page():
        """Отображает страницу со списком заказов для официанта."""
        try:
            response = requests.get(f"{request.host_url.rstrip('/')}/orders")
            orders = response.json()
        except Exception as e:
            orders = []

        return render_template('admin_orders.html', orders=orders)

    return app


# --- Строка для запуска ---
if __name__ == '__main__':
    app = create_app()
    app.run(debug=True)