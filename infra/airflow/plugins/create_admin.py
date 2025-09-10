from flask_appbuilder.security.sqla.models import User
from airflow.www.app import cached_app
from airflow.utils.session import create_session

app = cached_app()
sm = app.appbuilder.sm

with create_session() as session:
    if not session.query(User).filter_by(username='admin').first():
        sm.add_user(
            username='admin',
            first_name='Admin',
            last_name='User',
            email='admin@example.com',
            role=sm.find_role('Admin'),
            password='admin'
        )
        print("✅ User created successfully")
    else:
        print("ℹ️ User already exists")
