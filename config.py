import os


class Config:
    # Остальные настройки...

    # Настройки для БД.
    # Формат: postgresql://<имя_пользователя>:<пароль>@<хост>/<имя_базы>
    SQLALCHEMY_DATABASE_URI = 'postgresql://postgres:1@localhost/ice_cream_db'

    SQLALCHEMY_TRACK_MODIFICATIONS = False  # Отключаем лишние уведомления