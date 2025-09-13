// Check for notifications every hour
function checkReminders() {
    fetch('/check-reminders')
        .then(response => {
            if (!response.ok) throw new Error('Network response was not ok');
            return response.json();
        })
        .then(data => {
            if (data.reminders?.length > 0) {
                data.reminders.forEach(reminder => {
                    if (Notification.permission === "granted") {
                        new Notification(`Bill Due: ${reminder.description}`, {
                            body: `₹${reminder.amount} due on ${reminder.due_date}`,
                            icon: '/static/images/notification-icon.png'
                        });
                    }
                });
            }
        })
        .catch(error => console.error('Error checking reminders:', error));
}

// Initialize notifications
document.addEventListener('DOMContentLoaded', () => {
    // Only run if Notifications API is available
    if (!("Notification" in window)) {
        console.log("This browser doesn't support notifications");
        return;
    }

    // Request permission on first interaction
    document.body.addEventListener('click', () => {
        if (Notification.permission === "default") {
            Notification.requestPermission().then(permission => {
                if (permission === "granted") {
                    console.log("Notification permission granted");
                    checkReminders();
                }
            });
        }
    }, { once: true }); // Only ask once

    // Check immediately if already permitted
    if (Notification.permission === "granted") {
        checkReminders();
    }

    // Set up periodic checks (every hour)
    setInterval(checkReminders, 3600000);
});
document.addEventListener('DOMContentLoaded', function() {
    // Only proceed if Notifications API is supported
    if (!("Notification" in window)) {
        console.log("This browser doesn't support notifications");
        return;
    }

    function checkReminders() {
        fetch('/check-reminders')
            .then(response => {
                if (!response.ok) throw new Error('Network error');
                return response.json();
            })
            .then(data => {
                if (data.reminders?.length > 0) {
                    data.reminders.forEach(reminder => {
                        if (Notification.permission === "granted") {
                            new Notification(`Bill Due: ${reminder.description}`, {
                                body: `₹${reminder.amount} due on ${reminder.due_date}`,
                                icon: '/static/images/notification-icon.png'
                            });
                        }
                    });
                }
            })
            .catch(error => console.error('Error:', error));
    }

    // Request permission on first click
    document.addEventListener('click', function firstClick() {
        if (Notification.permission === "default") {
            Notification.requestPermission().then(permission => {
                if (permission === "granted") {
                    checkReminders();
                }
            });
        }
        // Remove this listener after first click
        document.removeEventListener('click', firstClick);
    });

    // Check immediately if already permitted
    if (Notification.permission === "granted") {
        checkReminders();
    }

    // Check every hour (3600000ms)
    setInterval(checkReminders, 3600000);
});