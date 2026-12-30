# Clinic WhatsApp system

Patients book, reschedule, cancel and join a waitlist on WhatsApp. Staff use a web dashboard at `/staff`.
FastAPI on Vercel, Postgres and scheduled jobs on Supabase, React dashboard with no build step.

## First-time setup
1. Run the files in `supabase/migrations/` in order on your Supabase project.
2. Import the repository into Vercel and add the variables from `.env.example`.
3. Run `supabase/schedule.sql` with your app URL and CRON_SECRET filled in.
4. Open `/staff`, sign in as `admin` with STAFF_PASSWORD, then change the password.
5. In Settings: clinic details, doctors and fees, weekly schedule, staff logins. Nothing can be booked until a schedule exists.

## WhatsApp
1. At developers.facebook.com create a Business app and add WhatsApp.
2. Put the permanent system-user token, phone number ID, app secret and API version (vNN.0) in Vercel.
3. Set the webhook to `https://YOUR-DOMAIN/webhook` with your VERIFY_TOKEN and subscribe to "messages".
4. Templates: add `WABA_ID`, then use **Messages > Send to Meta** in the dashboard for each language.
   Or create them by hand as Utility templates (buttons are quick replies, in the order shown). English wording:

| Name | Body | Buttons |
|---|---|---|
| appointment_reminder | Hello {{1}}, a reminder of your appointment on {{2}} with {{3}}. | Confirm, Reschedule, Cancel |
| appointment_soon | Hello {{1}}, your appointment on {{2}} with {{3}} is coming up soon. | none |
| appointment_confirmed | Hello {{1}}, your appointment on {{2}} with {{3}} is booked. | Reschedule, Cancel |
| appointment_cancelled | Sorry {{1}}, your appointment on {{2}} with {{3}} was cancelled by the clinic. | Pick a new slot |
| missed_appointment | Hello {{1}}, you missed your appointment on {{2}} with {{3}}. | Book again |
| follow_up | Hello {{1}}, your follow-up with {{2}} is due. | Book |
| waitlist_offer | A slot with {{1}} on {{2}} is free. It is held for you for 15 minutes. | Book it, No thanks |

Meta may classify follow_up, missed_appointment or waitlist_offer as Marketing, which is priced differently.

## Roles
- **Receptionist:** appointments, walk-ins, patients, chats, billing. Cannot see visit notes.
- **Doctor:** own schedule and patients, visit notes, block own time.
- **Admin:** everything, plus settings, logins and reports.

## Languages
Patients choose English, Hindi or Marathi on their first greeting, and can change it from the menu.
Admins edit any message under **Messages**. Doctor names, address, timings and services are shown as typed in Settings.
The dashboard and receipts are English.

## Backups
`/jobs/backup` runs daily, keeps 14 encrypted copies in the database and emails one if SMTP is set up.
**Keep BACKUP_KEY somewhere safe outside Vercel: without it a backup cannot be opened.**
To restore into an empty database with the migrations applied, connect as the owner and run:

    BACKUP_KEY=... DATABASE_URL=postgresql://... python tools/restore.py clinic-backup-....bin

## Privacy
See [docs/DPDP.md](docs/DPDP.md) and [docs/BREACH.md](docs/BREACH.md).

## Tests
    TEST_DATABASE_URL=postgresql://... RESTORE_DATABASE_URL=postgresql://... python tests/test_system.py
Use empty databases with the migrations applied. Never point this at real data.
