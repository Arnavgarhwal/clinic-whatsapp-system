# If patient data may have been exposed

Act the same day. DPDP has no minimum size: every personal data breach counts (Rule 7, from 13 May 2027).

1. **Contain.** Change staff passwords, then the Supabase database password, Vercel variables (SESSION_SECRET, CRON_SECRET, WA_TOKEN, BACKUP_KEY) and the WhatsApp token.
2. **Keep evidence.** Do not delete logs. Download a backup and export Vercel and Supabase logs.
3. **CERT-In:** report cyber incidents within 6 hours of noticing (incident@cert-in.org.in).
4. **Data Protection Board:** tell it without delay, and send the detailed report within 72 hours.
5. **Each affected patient:** tell them without delay what happened, when, the likely effect, what you have done, what they can do, and whom to contact.
6. **Record** what happened and what changed afterwards.

Note: after changing BACKUP_KEY, keep the old key to open old backups.
