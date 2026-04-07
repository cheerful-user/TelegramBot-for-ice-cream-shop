# models.py

from app import db  # Импортируем глобальный объект db из файла app.py
from datetime import datetime


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(50), unique=True, nullable=False)
    username = db.Column(db.String(80))
    role = db.Column(db.String(20))


class Menu(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    price = db.Column(db.Float, nullable=False)


# --- НОВЫЙ БЛОК: Класс для состава заказа ---
class OrderItem(db.Model):
    """
    Промежуточная таблица для связи 'Заказ' и 'Меню'.
    Хранит информацию о том, какой товар и в каком количестве был в заказе.
    """
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=False)
    menu_item_id = db.Column(db.Integer, db.ForeignKey('menu.id'), nullable=False)
    quantity = db.Column(db.Integer, default=1)

    # Связи с другими таблицами
    order = db.relationship('Order', backref=db.backref('items', cascade="all, delete-orphan"))
    menu_item = db.relationship('Menu')


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    status = db.Column(db.String(20), default='Новый')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('orders', lazy=True))