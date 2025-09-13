# In extensions.py
from apscheduler.schedulers.background import BackgroundScheduler
from app.utils.reminders import check_due_bills

scheduler = BackgroundScheduler()
scheduler.add_job(check_due_bills, 'cron', hour=9)  # Daily at 9 AM
scheduler.start()