-- Run after notification_templates exists; the update preserves other channels.
UPDATE notification_templates
SET body = 'Dear Team,

🏢 *Company Name:* {company_name}

📢 *Subject:* This is a reminder that your {item_name} is approaching its expiry date.

📦 *Item:* {item_name}

📅 *Expiry Date:* {expiry_date}

⏰ *Reminder:* {reminder_interval}

Please take the necessary action to renew this item before its expiry date to avoid additional costs, late payment penalties, or service disruptions.

Regards,
Reminder Management System'
WHERE channel = 'slack';
