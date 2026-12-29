# Clinic WhatsApp system

Patients book, reschedule, cancel and join a waitlist on WhatsApp. Staff use a web dashboard at `/staff`.
FastAPI on Vercel, Postgres and scheduled jobs on Supabase, React dashboard with no build step.

## First-time setup
1. Run `supabase/migrations/002_full_system.sql` on your Supabase project.
2. Import the repository into Vercel and add the variables from `.env.example`.
3. Run `supabase/schedule.sql` with your app URL and CRON_SECRET filled in.
4. Open `/staff`, sign in as `admin` with STAFF_PASSWORD, then change the password.
5. In Settings: clinic details, doctors and fees, weekly schedule, staff logins. Nothing can be booked until a schedule exists.

## WhatsApp
1. At developers.facebook.com create a Business app and add WhatsApp.
2. Put the permanent system-user token, phone number ID, app secret and API version (vNN.0) in Vercel.
3. Set the webhook to `https://YOUR-DOMAIN/webhook` with your VERIFY_TOKEN and subscribe to "messages".
4. Create these Utility templates, language English (en). Buttons are quick replies, in the order shown.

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

## Tests
    TEST_DATABASE_URL=postgresql://... python tests/test_system.py
Use an empty database with `002_full_system.sql` applied. Never point this at real data.

## Not covered yet
Hindi and Marathi, editing templates from the dashboard, automatic backups, and a legal review against the DPDP Act.
