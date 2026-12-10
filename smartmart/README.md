# SMART MART 360 (Django + SQLite)
    pip install -r requirements.txt
    python manage.py makemigrations store
    python manage.py migrate
    python manage.py seed
    python manage.py runserver
Open http://localhost:8000 and sign in: staff / demo12345 (change before real use).
UPI: set the UPI_ID environment variable (your shop's UPI ID) before runserver.
Local use only: before hosting, set DEBUG=False, SECRET_KEY and ALLOWED_HOSTS.
