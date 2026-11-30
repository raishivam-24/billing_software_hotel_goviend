import os

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'hsg-hotel-secret-key-2026')
    _db_url = os.environ.get('DATABASE_URL', 'sqlite:///snb_hotel.db')
    if _db_url.startswith('postgres://'):
        _db_url = _db_url.replace('postgres://', 'postgresql://', 1)
    SQLALCHEMY_DATABASE_URI = _db_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = os.path.join('static', 'uploads')
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'pdf'}