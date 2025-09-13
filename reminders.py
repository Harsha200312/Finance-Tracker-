# In utils/reminders.py
from datetime import datetime, timedelta
from flask_mail import Message
from app import mail, db

def check_due_bills():
    upcoming = Bill.query.filter(
        Bill.due_date <= datetime.now() + timedelta(days=3),
        Bill.is_paid == False
    ).all()
    
    for bill in upcoming:
        send_reminder(bill)

def send_reminder(bill):
    msg = Message(
        f"Bill Reminder: {bill.name}",
        recipients=[bill.user.email],
        body=f"Your {bill.name} bill for ${bill.amount} is due on {bill.due_date.strftime('%m/%d/%Y')}"
    )
    mail.send(msg)